"""Asks FlareSolverr to open a page. It runs a browser of its own that is made to pass Cloudflare's check."""

import asyncio
import json
import time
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
# Now and then its browser doesn't start, or it looks at a page while that is loading again. Neither says
# anything about the site.
STUMBLED = ("session not created", "no such element")
REST = 300  # seconds that it isn't asked after it has hung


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
        self._rests_until = 0.0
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
        if time.monotonic() < self._rests_until:
            raise NotSolved("failed")
        try:
            async with asyncio.timeout(WAIT):
                await self._line.acquire()
        except TimeoutError:
            raise NotSolved("busy") from None
        try:
            answer = await self._ask(url, cookies)
            if any(words in str(answer.get("message")) for words in STUMBLED):
                answer = await self._ask(url, cookies)
        finally:
            self._line.release()
        message = str(answer.get("message"))  # not for a log: it can contain the address
        if answer.get("status") != "ok":
            # "invalid cookie domain": it has landed on another site, which mustn't get the cookies.
            no = ("Timeout after", "Cloudflare has blocked", "invalid cookie domain")
            said_no = any(words in message for words in no)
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
            answer = json.loads(await self._post(request))
        except TimeoutError:
            # Without a rest, every check of a challenged site would keep others waiting.
            self._rests_until = time.monotonic() + REST
            raise NotSolved("failed") from None
        except (aiohttp.ClientError, OSError, ValueError):
            raise NotSolved("failed") from None
        return answer if isinstance(answer, dict) else {}

    async def _post(self, request: dict) -> bytes:
        async with (
            self._http(LONGEST + 30) as http,
            http.post(f"{self._address}/v1", json=request) as response,
        ):
            return await response.read()

    def _http(self, seconds: float) -> aiohttp.ClientSession:
        limit = aiohttp.ClientTimeout(total=seconds, sock_connect=CONNECT_WITHIN)
        return aiohttp.ClientSession(timeout=limit)


def cookies_for(cookies: Iterable[dict], url: str) -> list[dict]:
    """Of a session's cookies, those that a browser would send to this address. The others stay here."""
    host = urlsplit(url).hostname or ""
    # Always with their domain. FlareSolverr sets them on whatever page it has landed on, and that can be
    # the sign-in page of another site.
    names = ("name", "value", "domain", "path", "httpOnly", "secure")
    return [
        {name: cookie[name] for name in names if name in cookie}
        for cookie in cookies
        if _belongs(cookie["domain"], host)
    ]


def cookies_from(cookies: Iterable[dict], url: str, before: Iterable[dict]) -> list[dict]:
    """Of FlareSolverr's cookies, those of this site. `before` are the ones that it was given."""
    host = urlsplit(url).hostname or ""
    # Its browser makes a cookie for one host into one for all hosts below it.
    ours = {(cookie["name"], cookie["domain"].lstrip(".")): cookie["domain"] for cookie in before}
    return [
        cookie | {"domain": ours.get((cookie["name"], cookie["domain"].lstrip(".")), cookie["domain"])}
        for cookie in cookies
        if _belongs(cookie["domain"], host)
    ]


def _belongs(domain: str, host: str) -> bool:
    everywhere = domain.startswith(".")
    return host == domain.lstrip(".") or (everywhere and host.endswith(domain))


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
