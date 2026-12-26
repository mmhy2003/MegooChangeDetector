"""Asks FlareSolverr to open a page. It runs a browser of its own that is made to pass Cloudflare's check."""

import asyncio
import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlsplit

import aiohttp

from app.config import get_settings
from app.pages.identity import Identity

# What the browser of the version in compose.yaml says about itself. tests/solver asks it.
IDENTITY = Identity(
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/152.0.0.0 Safari/537.36",
    (("Not?A_Brand", "24"), ("Chromium", "152")),
)
TITLE = "Just a moment..."  # of Cloudflare's page

LONGEST = 60  # seconds for one page
WAIT = 60  # seconds in line
CONNECT_WITHIN = 3


State = Literal["off", "ready", "not_answering"]


@dataclass(frozen=True)
class Solved:
    url: str
    html: str
    cookies: list[dict]  # the way Playwright takes them

    def __repr__(self) -> str:
        return "Solved(…)"


class NotSolved(Exception):
    """off: it isn't running. busy: it's helping others. blocked: the site said no. failed: anything else."""

    def __init__(self, reason: Literal["off", "busy", "blocked", "failed"]):
        super().__init__(reason)
        self.reason = reason


class Solver:
    def __init__(self, address: str, on: bool = True):
        self._address = address
        self.on = on
        self._line = asyncio.Lock()  # each request starts a browser, which takes a lot of memory

    async def state(self) -> State:
        if not self.on:
            return "off"
        try:
            async with self._http(CONNECT_WITHIN) as http, http.get(f"{self._address}/health") as answer:
                return "ready" if answer.status == 200 else "not_answering"
        except (aiohttp.ClientError, TimeoutError, OSError):
            return "not_answering"

    async def solve(self, url: str, cookies: Sequence[dict] = ()) -> Solved:
        """`cookies` the way `cookies_for` gives them. Raises NotSolved."""
        if not self.on:
            raise NotSolved("off")
        try:
            async with asyncio.timeout(WAIT):
                await self._line.acquire()
        except TimeoutError:
            raise NotSolved("busy") from None
        try:
            answer = await self._ask(url, cookies)
            # Now and then its browser doesn't start, which says nothing about the site.
            if "session not created" in str(answer.get("message")):
                answer = await self._ask(url, cookies)
        finally:
            self._line.release()
        message = str(answer.get("message"))  # not for a log: it can contain the address
        if answer.get("status") != "ok":
            said_no = "Timeout after" in message or "Cloudflare has blocked" in message
            raise NotSolved("blocked" if said_no else "failed")
        try:
            found = answer["solution"]
            if "chrome-error:" in found["url"] or 'id="main-frame-error"' in found["response"]:
                raise NotSolved("failed")  # its browser has an error page of its own
            return Solved(found["url"], found["response"], [_for_playwright(c) for c in found["cookies"]])
        except (KeyError, TypeError):
            raise NotSolved("failed") from None

    async def _ask(self, url: str, cookies: Sequence[dict]) -> dict:
        request = {"cmd": "request.get", "url": url, "maxTimeout": LONGEST * 1000}
        if cookies:
            request["cookies"] = list(cookies)
        try:
            async with (
                self._http(LONGEST + 30) as http,
                http.post(f"{self._address}/v1", json=request) as response,
            ):
                answer = json.loads(await response.read())
        except (aiohttp.ClientError, TimeoutError, OSError, ValueError):
            raise NotSolved("failed") from None
        return answer if isinstance(answer, dict) else {}

    def _http(self, seconds: float) -> aiohttp.ClientSession:
        limit = aiohttp.ClientTimeout(total=seconds, sock_connect=CONNECT_WITHIN)
        return aiohttp.ClientSession(timeout=limit)


def cookies_for(cookies: Iterable[dict], url: str) -> list[dict]:
    """Of a session's cookies, those that a browser would send to this address. The others stay here."""
    host = urlsplit(url).hostname or ""
    found = []
    for cookie in cookies:
        everywhere = cookie["domain"].startswith(".")
        if host != cookie["domain"].lstrip(".") and not (everywhere and host.endswith(cookie["domain"])):
            continue
        sent = {"name": cookie["name"], "value": cookie["value"], "path": cookie.get("path", "/")}
        sent |= {name: cookie[name] for name in ("httpOnly", "secure") if name in cookie}
        if everywhere:
            sent["domain"] = cookie["domain"]  # without it, it's for this host only
        found.append(sent)
    return found


def _for_playwright(cookie: dict) -> dict:
    return {
        "name": cookie["name"],
        "value": cookie["value"],
        "domain": cookie["domain"],
        "path": cookie.get("path", "/"),
        "expires": cookie.get("expiry", -1),
        "httpOnly": cookie.get("httpOnly", False),
        "secure": cookie.get("secure", False),
        "sameSite": cookie.get("sameSite", "Lax"),
    }


def make_solver() -> Solver:
    """The setting decides whether it's on, and not whether something answers to its name."""
    settings = get_settings()
    return Solver(settings.solver_address, on="cloudflare" in settings.compose_profiles.split(","))
