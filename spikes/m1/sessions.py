"""Capture a signed-in browser session, reuse it later, and tell when it has expired."""

import asyncio
import json
import time
from dataclasses import asdict, dataclass
from enum import StrEnum

import httpx2
from playwright.async_api import Browser, BrowserContext
from playwright.async_api import Error as PlaywrightError

# Runs on every page load, so it must write only once per tab. Otherwise it would
# put an old token back after the site had renewed it.
RESTORE_SESSION_STORAGE = """(saved => {
  const items = saved[location.origin];
  if (!items || sessionStorage.getItem('__restored')) return;
  for (const [key, value] of Object.entries(items)) sessionStorage.setItem(key, value);
  sessionStorage.setItem('__restored', '1');
})(%s)"""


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
    context = await browser.new_context(
        user_agent=user_agent,
        viewport={"width": width, "height": height},
        device_scale_factor=scale,
        storage_state=saved.storage_state if saved else None,
    )
    if saved and saved.session_storage:
        await context.add_init_script(RESTORE_SESSION_STORAGE % json.dumps(saved.session_storage))
    return context


async def capture(
    context: BrowserContext, user_agent: str, previous: SavedSession | None = None
) -> SavedSession:
    session_storage = dict(previous.session_storage) if previous else {}
    for page in context.pages:
        try:
            origin, items = await page.evaluate("[location.origin, {...sessionStorage}]")
        except PlaywrightError:
            continue  # blank and error pages have no storage
        items.pop("__restored", None)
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
        state = await _visit(await context.new_page(), url, login_url, signed_in_text, timeout_ms)
        if state == PageState.SIGNED_IN:
            saved = await capture(context, saved.user_agent, saved)
        return CheckResult(state, saved)
    finally:
        await context.close()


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

    # Some sites only show who you are, or send you to sign in, after their scripts run.
    while time.monotonic() < deadline:
        try:
            if await page.get_by_text(signed_in_text).first.is_visible():
                return PageState.SIGNED_IN
            if (
                status in (401, 403)
                or (login_url and page.url.startswith(login_url))
                or await page.locator("input[type=password]").first.is_visible()
            ):
                return PageState.SIGNED_OUT
        except PlaywrightError:
            pass  # the page moved on while we were looking
        await asyncio.sleep(0.1)
    return PageState.ERROR
