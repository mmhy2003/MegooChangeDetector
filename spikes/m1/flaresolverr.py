"""Ask FlareSolverr to open a page, and move its cookies to and from our browser."""

from collections.abc import Iterable
from dataclasses import dataclass, replace
from urllib.parse import urlsplit

import httpx2

from sessions import SavedSession

ADDRESS = "http://flaresolverr:8191/v1"
CHALLENGE_TITLE = "Just a moment..."
CLEARANCE_COOKIES = {"cf_clearance", "__cf_bm"}


@dataclass(frozen=True)
class Solved:
    url: str
    html: str
    cookies: list[dict]  # as FlareSolverr gives them
    user_agent: str


class SolveFailed(Exception):
    """FlareSolverr couldn't return the page. `blocked` means Cloudflare was the reason."""

    def __init__(self, message: str, blocked: bool):
        super().__init__(message)
        self.blocked = blocked


async def solve(url: str, cookies: Iterable[dict] = (), timeout_ms: int = 60_000) -> Solved:
    request = {"cmd": "request.get", "url": url, "cookies": list(cookies), "maxTimeout": timeout_ms}
    async with httpx2.AsyncClient(timeout=timeout_ms / 1000 + 30) as client:
        for _ in range(2):
            try:
                answer = (await client.post(ADDRESS, json=request)).json()
            except httpx2.TransportError as error:
                raise SolveFailed("FlareSolverr didn't answer", blocked=False) from error
            # Now and then its own Chrome doesn't start, which says nothing about the site.
            if "session not created" not in answer.get("message", ""):
                break
    if answer["status"] != "ok":
        message = answer["message"]
        raise SolveFailed(message, blocked="Timeout after" in message or "Cloudflare has blocked" in message)
    solution = answer["solution"]
    return Solved(solution["url"], solution["response"], solution["cookies"], solution["userAgent"])


def to_playwright_cookies(cookies: Iterable[dict]) -> list[dict]:
    return [
        {
            "name": c["name"],
            "value": c["value"],
            "domain": c["domain"],
            "path": c.get("path", "/"),
            "expires": c.get("expiry", -1),
            "httpOnly": c.get("httpOnly", False),
            "secure": c.get("secure", False),
            "sameSite": c.get("sameSite", "Lax"),
        }
        for c in cookies
    ]


def to_flaresolverr_cookies(saved: SavedSession, url: str) -> list[dict]:
    """Only the cookies a browser would send to this address. Others stay here."""
    host = urlsplit(url).hostname
    result = []
    for c in saved.storage_state["cookies"]:
        whole_domain = c["domain"].startswith(".")
        if host != c["domain"].lstrip(".") and not (whole_domain and host.endswith(c["domain"])):
            continue
        cookie = {"name": c["name"], "value": c["value"], "path": c["path"]}
        if whole_domain:
            cookie["domain"] = c["domain"]  # without this, it's for this host only
        result.append(cookie)
    return result


def add_cookies(saved: SavedSession, cookies: Iterable[dict]) -> SavedSession:
    """Add FlareSolverr's cookies to a session. A newer cookie replaces the old one."""
    new = to_playwright_cookies(cookies)
    replaced = {(c["name"], c["domain"], c["path"]) for c in new}
    kept = [c for c in saved.storage_state["cookies"] if (c["name"], c["domain"], c["path"]) not in replaced]
    return replace(saved, storage_state={**saved.storage_state, "cookies": kept + new})


def add_clearance(saved: SavedSession, cookies: Iterable[dict]) -> SavedSession:
    return add_cookies(saved, (c for c in cookies if c["name"] in CLEARANCE_COOKIES))
