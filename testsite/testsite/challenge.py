"""A pretend Cloudflare in front of any page: /gate/{name}/… is that page, behind a challenge.

Each test has a name of its own. The clearance is tied to what the browser says about itself.
"""

import secrets
from dataclasses import dataclass, field
from typing import Literal

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel

from testsite import pages

Mode = Literal["off", "passes", "same_browser_only", "by_hand", "never"]
INSIDE = ("page", "cookie", "renewing", "local", "session", "two-step", "api", "whoami")


@dataclass
class Gate:
    mode: Mode = "off"
    clearances: dict[str, tuple] = field(default_factory=dict)  # token -> whose it is
    challenged: int = 0
    solved: int = 0
    visits: int = 0


class GateChange(BaseModel):
    name: str
    mode: Mode


def _who(request: Request, mode: Mode) -> tuple:
    said = [request.headers.get(name, "") for name in ("user-agent", "sec-ch-ua")]
    if mode == "same_browser_only":
        said.append(request.headers.get("accept-language", ""))  # ours and FlareSolverr's differ in it
    return tuple(said)


def add_challenge(app: FastAPI) -> None:
    def gate(name: str) -> Gate:
        return app.state.store.gates.setdefault(name, Gate())

    @app.middleware("http")
    async def stand_in_front(request: Request, call_next):
        _, first, *rest = request.url.path.split("/", 3)
        if first != "gate" or len(rest) < 2:
            return await call_next(request)
        name, path = rest
        here = gate(name)
        if path == "solve":
            here.solved += 1
            response = Response(status_code=204)
            by_hand = "by_hand" in request.query_params
            if here.mode != "never" and (here.mode != "by_hand" or by_hand):
                token = secrets.token_urlsafe(16)
                here.clearances[token] = _who(request, here.mode)
                response.set_cookie("cf_clearance", token, httponly=True)
            return response
        is_page = request.method == "GET" and not path.startswith("api/")
        here.visits += is_page
        clearance = here.clearances.get(request.cookies.get("cf_clearance", ""))
        if here.mode != "off" and (clearance is None or clearance != _who(request, here.mode)):
            here.challenged += is_page
            return HTMLResponse(pages.gate(name), 403, {"cf-mitigated": "challenge"})

        request.scope["path"] = f"/{path}"
        inner = await call_next(request)
        body = b"".join([part async for part in inner.body_iterator])
        headers = dict(inner.headers)
        if "text/html" in headers.get("content-type", ""):
            text = body.decode()
            for kind in INSIDE:
                text = text.replace(f'"/{kind}/', f'"/gate/{name}/{kind}/')
                text = text.replace(f"'/{kind}/", f"'/gate/{name}/{kind}/")
            body = text.encode()
        if headers.get("location", "").startswith("/"):
            headers["location"] = f"/gate/{name}{headers['location']}"
        headers.pop("content-length", None)
        cookies = inner.headers.getlist("set-cookie")
        headers.pop("set-cookie", None)
        response = Response(body, inner.status_code, headers)
        for cookie in cookies:
            response.headers.append("set-cookie", cookie)
        response.set_cookie("__cf_bm", secrets.token_urlsafe(8), httponly=True)
        return response

    @app.post("/control/challenge", status_code=204)
    def change_gate(change: GateChange):
        """Also makes everyone prove it again."""
        here = gate(change.name)
        here.mode = change.mode
        here.clearances.clear()

    @app.get("/control/challenge/{name}")
    def read_gate(name: str):
        here = gate(name)
        return {"challenged": here.challenged, "solved": here.solved, "visits": here.visits}
