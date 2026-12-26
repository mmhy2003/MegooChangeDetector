"""More kinds of sign-in, and what tests can do to one user. The usual kinds are in app.py."""

from typing import Annotated

from fastapi import Cookie, FastAPI, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel

from testsite import pages

CODE = "123456"


class UserChange(BaseModel):
    """Only what was sent is changed."""

    username: str
    expire: bool = False
    refuse: int | None = None  # the status that this user gets from now on
    forget_times: int = 0  # how many visits look signed out, although the session is still good


def signed_in_response(address: str, token: str) -> RedirectResponse:
    response = RedirectResponse(address, 302)
    response.set_cookie("sid", token, httponly=True)
    return response


def add_logins(app: FastAPI) -> None:
    def store():
        return app.state.store

    @app.middleware("http")
    async def firewall(request: Request, call_next):
        """Like a site's firewall: it doesn't care whether someone is signed in."""
        if request.url.path.startswith("/control/"):
            return await call_next(request)
        token = request.cookies.get("sid") or request.headers.get("authorization", "").removeprefix("Bearer ")
        user = store().user(token.split(".")[0])
        if token and request.method == "GET":
            user.visits[request.url.path] = user.visits.get(request.url.path, 0) + 1
        if token and user.refuse:
            return JSONResponse({"detail": "refused"}, user.refuse)
        return await call_next(request)

    @app.get("/same", response_class=HTMLResponse)
    def same_address(sid: Annotated[str | None, Cookie()] = None):
        return pages.same(store().order if store().knows(sid) else None)

    @app.get("/two-step/login", response_class=HTMLResponse)
    def first_step():
        return pages.first_step()

    @app.post("/two-step/user", response_class=HTMLResponse)
    def second_step(username: Annotated[str, Form()]):
        return pages.second_step(username)

    @app.post("/codes/login", response_class=HTMLResponse)
    def ask_for_code(username: Annotated[str, Form()], password: Annotated[str, Form()]):
        if not store().check(username, password):
            return HTMLResponse(pages.login("codes", wrong=True), 401)
        return pages.code_boxes(username)

    @app.post("/codes/code")
    def check_code(username: Annotated[str, Form()], code: Annotated[str, Form()]):
        if code != CODE:
            return HTMLResponse(pages.code_boxes(username), 401)
        return signed_in_response("/codes/orders", store().start(username))

    @app.get("/framed/login", response_class=HTMLResponse)
    def frame():
        return pages.framed()

    @app.get("/framed/form", response_class=HTMLResponse)
    def form_in_frame():
        return pages.frame_form()

    @app.post("/control/user", status_code=204)
    def change_user(change: UserChange):
        user = store().user(change.username)
        if change.expire:
            store().end(change.username)
        if "refuse" in change.model_fields_set:
            user.refuse = change.refuse
        if "forget_times" in change.model_fields_set:
            user.forget_times = change.forget_times

    @app.get("/control/user/{username}")
    def read_user(username: str):
        user = store().user(username)
        sessions = sum(token.startswith(f"{username}.") for token in store().sessions)
        return {"login_attempts": user.login_attempts, "sessions": sessions, "visits": user.visits}
