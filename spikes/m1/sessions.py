"""Capture a signed-in browser session, reuse it later, and tell when it has expired."""

import asyncio
import json
import time
from dataclasses import asdict, dataclass
from enum import StrEnum
from urllib.parse import urlsplit

import httpx2
from playwright.async_api import Browser, BrowserContext, Page
from playwright.async_api import Error as PlaywrightError

SIGNED_OUT_SECONDS = 1  # a slow page can look signed out for a moment


@dataclass(frozen=True)
class SavedSession:
    storage_state: dict
    session_storage: dict[str, dict[str, str]]  # origin -> items
    user_agent: str

    def to_json(self) -> str:
        return json.dumps(asdict(self))

    @classmethod
    def from_json(cls, text: str) -> "SavedSession":
        return cls(**json.loads(text))


class PageState(StrEnum):
    SIGNED_IN = "signed_in"
    SIGNED_OUT = "signed_out"
    CHALLENGED = "challenged"
    ERROR = "error"


@dataclass(frozen=True)
class CheckResult:
    state: PageState
    session: SavedSession  # updated only when state is SIGNED_IN


async def flaresolverr_identity() -> str:
    """The user agent FlareSolverr's browser uses, which ours has to copy."""
    async with httpx2.AsyncClient(timeout=30) as client:
        return (await client.get("http://flaresolverr:8191/")).json()["userAgent"]


async def open_context(
    browser: Browser,
    user_agent: str,
    saved: SavedSession | None = None,
    width: int = 1280,
    height: int = 800,
    scale: float = 1,
) -> BrowserContext:
    """Holds everything in the session except session storage, which open_page restores."""
    return await browser.new_context(
        user_agent=user_agent,
        viewport={"width": width, "height": height},
        device_scale_factor=scale,
        storage_state=saved.storage_state if saved else None,
    )


async def open_page(context: BrowserContext, saved: SavedSession | None = None) -> Page:
    """A new tab with the saved session storage already in it.

    Session storage belongs to one tab, so it's filled in through an empty page at the
    site's address, before the site itself runs. That happens once. Doing it on every page
    load would undo any change the site makes, such as renewing a token or signing out.
    """
    page = await context.new_page()
    for origin, items in (saved.session_storage if saved else {}).items():
        empty_page = f"{origin}/__restore_session"
        await page.route(empty_page, lambda route: route.fulfill(content_type="text/html", body=""))
        await page.goto(empty_page)
        await page.evaluate("items => Object.entries(items).forEach(([k, v]) => sessionStorage.setItem(k, v))", items)
        await page.unroute(empty_page)
    return page


async def capture(
    context: BrowserContext, user_agent: str, previous: SavedSession | None = None
) -> SavedSession:
    session_storage = dict(previous.session_storage) if previous else {}
    for page in context.pages:
        try:
            origin, items = await page.evaluate("[location.origin, {...sessionStorage}]")
        except PlaywrightError:
            continue  # blank and error pages have no storage
        if items:
            session_storage[origin] = items
        else:
            session_storage.pop(origin, None)
    return SavedSession(await context.storage_state(indexed_db=True), session_storage, user_agent)


async def check(
    browser: Browser,
    saved: SavedSession,
    url: str,
    login_url: str | None,
    signed_in_text: str,
    timeout_ms: int = 15_000,
) -> CheckResult:
    context = await open_context(browser, saved.user_agent, saved)
    try:
        state = await _visit(await open_page(context, saved), url, login_url, signed_in_text, timeout_ms)
        if state == PageState.SIGNED_IN:
            saved = await capture(context, saved.user_agent, saved)
        return CheckResult(state, saved)
    finally:
        await context.close()


def _same_page(a: str, b: str) -> bool:
    a, b = urlsplit(a), urlsplit(b)
    return (a.scheme, a.netloc, a.path.rstrip("/")) == (b.scheme, b.netloc, b.path.rstrip("/"))


async def _visit(page, url: str, login_url: str | None, signed_in_text: str, timeout_ms: int) -> PageState:
    deadline = time.monotonic() + timeout_ms / 1000
    try:
        response = await page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
    except PlaywrightError:
        return PageState.ERROR
    status = response.status if response else 200
    if status >= 500:
        return PageState.ERROR
    if response and response.headers.get("cf-mitigated") == "challenge":
        return PageState.CHALLENGED

    # When the app and its sign-in page share an address, the address says nothing.
    watch_address = login_url is not None and not _same_page(url, login_url)
    looks_signed_out_since = None

    # Some sites only show who you are, or send you to sign in, after their scripts run.
    while time.monotonic() < deadline:
        try:
            if await page.get_by_text(signed_in_text).first.is_visible():
                return PageState.SIGNED_IN
            if status in (401, 403):
                return PageState.SIGNED_OUT
            looks_signed_out = (
                watch_address and _same_page(page.url, login_url)
            ) or await page.locator("input[type=password]").first.is_visible()
            if not looks_signed_out:
                looks_signed_out_since = None
            elif looks_signed_out_since is None:
                looks_signed_out_since = time.monotonic()
            elif time.monotonic() - looks_signed_out_since >= SIGNED_OUT_SECONDS:
                return PageState.SIGNED_OUT
        except PlaywrightError:
            pass  # the page moved on while we were looking
        await asyncio.sleep(0.1)
    return PageState.ERROR

