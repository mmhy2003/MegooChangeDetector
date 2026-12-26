"""A site that behaves like the ones MegooChangeDetector has to cope with."""

import time
from dataclasses import asdict
from typing import Annotated, Literal

from fastapi import Cookie, FastAPI, Form, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from pydantic import BaseModel

from testsite import pages
from testsite.challenge import add_challenge
from testsite.logins import add_logins
from testsite.push import add_push
from testsite.store import Order, Page, Store
from testsite.telegram import add_telegram

CookieKind = Literal["cookie", "renewing", "tricky", "guarded", "same", "two-step", "codes", "framed"]
TokenKind = Literal["local", "indexeddb", "session", "session-renewing"]


class Credentials(BaseModel):
    username: str
    password: str


class OrderChange(BaseModel):
    delivery_date: str
    status: str


class PageChange(BaseModel):
    name: str
    html: str
    status: int = 200
    delay: float = 0
    headers: dict[str, str] = {}
    wall: bool = False


class Slowness(BaseModel):
    seconds: float


def create_app() -> FastAPI:
    app = FastAPI()
    app.state.store = Store()

    def store() -> Store:
        return app.state.store

    @app.middleware("http")
    async def challenge(request: Request, call_next):
        path = request.url.path
        behind_challenge = path == "/challenge/orders" or path.startswith("/guarded/")
        user_agent = request.headers.get("user-agent", "")
        if behind_challenge and not store().has_clearance(request.cookies.get("cf_clearance"), user_agent):
            return HTMLResponse(pages.challenge(), 403, {"cf-mitigated": "challenge"})
        return await call_next(request)

    @app.post("/challenge/solve", status_code=204)
    def solve_challenge(user_agent: Annotated[str, Header()] = ""):
        response = Response(status_code=204)
        response.set_cookie("cf_clearance", store().clear_challenge(user_agent), httponly=True)
        return response

    @app.get("/challenge/orders", response_class=HTMLResponse)
    def public_orders():
        return pages.orders(store().order)

    add_logins(app)
    add_challenge(app)  # last, so that it stands in front of everything
    add_push(app)
    add_telegram(app)

    # Signing in and seeing orders. Fixed paths come before "/{kind}/…".

    @app.post("/api/{kind}/login")
    def token_log_in(kind: TokenKind, credentials: Credentials):
        token = store().sign_in(credentials.username, credentials.password)
        if token is None:
            raise HTTPException(401)
        return {"token": token}

    @app.post("/api/renew")
    def renew_token(authorization: Annotated[str, Header()] = ""):
        token = authorization.removeprefix("Bearer ")
        if token not in store().sessions:
            raise HTTPException(401)
        return {"token": store().renew(token)}

    @app.get("/api/orders")
    def order_data(authorization: Annotated[str, Header()] = ""):
        time.sleep(store().delay)
        if not store().knows(authorization.removeprefix("Bearer ")):
            raise HTTPException(401)
        return asdict(store().order)

    @app.get("/tricky/login", response_class=HTMLResponse)
    def tricky_login_page():
        return pages.tricky_login()

    @app.get("/tricky/popup", response_class=HTMLResponse)
    def tricky_popup():
        return pages.login("tricky")

    @app.get("/{kind}/login", response_class=HTMLResponse)
    def login_page(kind: CookieKind | TokenKind):
        if kind in pages.TOKEN_SCRIPTS:
            return pages.token_login(kind)
        return pages.login(kind)

    @app.post("/{kind}/login")
    def log_in(kind: CookieKind, username: Annotated[str, Form()], password: Annotated[str, Form()]):
        token = store().sign_in(username, password)
        if token is None:
            return HTMLResponse(pages.login(kind, wrong=True), 401)
        if kind == "tricky":
            response = HTMLResponse(pages.tricky_signed_in())
        else:
            response = RedirectResponse("/same" if kind == "same" else f"/{kind}/orders", 302)
        response.set_cookie("sid", token, httponly=True)
        return response

    @app.get("/{kind}/orders")
    def orders_page(kind: CookieKind | TokenKind, sid: Annotated[str | None, Cookie()] = None):
        if kind in pages.TOKEN_SCRIPTS:
            return HTMLResponse(pages.token_orders(kind))
        if not store().knows(sid):
            return RedirectResponse(f"/{kind}/login", 302)
        response = HTMLResponse(pages.orders(store().order))
        if kind == "renewing":
            response.set_cookie("sid", store().renew(sid), httponly=True)
        return response

    # Pages that tests write themselves

    @app.get("/page/{name}")
    def scripted_page(name: str, passed: Annotated[str | None, Cookie()] = None):
        page = store().pages.get(name)
        if page is None:
            raise HTTPException(404)
        page.visits += 1
        time.sleep(page.delay)
        if page.wall and not passed:
            return HTMLResponse(pages.wall(), 403)
        return HTMLResponse(page.html, page.status, page.headers)

    @app.post("/control/page", status_code=204)
    def change_page(change: PageChange):
        settings = change.model_dump(exclude={"name"})
        visits = store().pages[change.name].visits if change.name in store().pages else 0
        store().pages[change.name] = Page(**settings, visits=visits)

    @app.get("/control/visits/{name}")
    def visits(name: str) -> int:
        return store().pages[name].visits if name in store().pages else 0

    # For tests

    @app.get("/whoami", response_class=HTMLResponse)
    def whoami(request: Request, inside: str = ""):
        """What the visitor says about itself: in its headers, in scripts, in a frame and in a worker."""
        said = {name: request.headers.get(name) for name in ("user-agent", "sec-ch-ua", "sec-ch-ua-platform")}
        return pages.whoami(said, with_frame=not inside)

    @app.get("/control/state")
    def state():
        return {"sessions": len(store().sessions), "login_attempts": store().login_attempts}

    @app.post("/control/reset", status_code=204)
    def reset():
        app.state.store = Store()

    @app.post("/control/expire", status_code=204)
    def expire():
        store().sessions.clear()

    @app.post("/control/slow", status_code=204)
    def slow_down(slowness: Slowness):
        store().delay = slowness.seconds

    @app.post("/control/orders", status_code=204)
    def change_order(change: OrderChange):
        store().order = Order(**change.model_dump())

    return app
