import asyncio
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from weakref import WeakSet

from playwright.async_api import Browser, BrowserContext, Frame, Page, Response, Route
from playwright.async_api import Error as PlaywrightError
from playwright.async_api import TimeoutError as PlaywrightTimeout

from app.pages.identity import Identity, new_context, new_tab

LIMIT = 45  # seconds
WIDTH, HEIGHT = 1280, 800
SECOND_CHANCE = 5  # seconds in which a page that refused us can still let us in


class PageError(Exception):
    """The page couldn't be used. The codes and what to tell the user are in app/checks/problems.py."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code} {detail}".strip())
        self.code = code
        self.detail = detail


@dataclass(frozen=True)
class Pass:
    """What gets us through Cloudflare's check, see cloudflare/ways.py."""

    identity: Identity | None  # the clearance only works together with it. None: our own
    cookies: list[dict]
    html: str | None = None  # the page itself, if the site only gives it to FlareSolverr's browser
    address: str | None = None  # where that ended
    # Of the site itself. It may have renewed the session while FlareSolverr was there.
    fresh: list[dict] = field(default_factory=list)

    def __repr__(self) -> str:
        return "Pass(…)"

    async def use(self, page: Page, url: str) -> str:
        """Prepares the page, and gives back which address to open."""
        await page.context.add_cookies(self.cookies)
        if self.html is None:
            return url
        # Our browser has scripts switched off, and would show what is meant for browsers without them.
        html = re.sub(r"<noscript\b.*?</noscript>", "", self.html, flags=re.DOTALL | re.IGNORECASE)

        async def give(route: Route) -> None:
            request = route.request
            if request.is_navigation_request() and request.frame.parent_frame is None:
                # Every time: a check that misses something loads the page once more.
                await route.fulfill(content_type="text/html; charset=utf-8", body=html)
            else:
                await route.fallback()  # styles, pictures and frames

        await page.route("**/*", give)
        return self.address or url


# Windows in which pages can't run any.
_WITHOUT_SCRIPTS: WeakSet[BrowserContext] = WeakSet()


def runs_scripts(page: Page) -> bool:
    return page.context not in _WITHOUT_SCRIPTS


@asynccontextmanager
async def open_page(
    browser: Browser, url: str, quickly: bool, limit: float = LIMIT, with_: Pass | None = None
) -> AsyncIterator[Page]:
    """Opens a page as a new visitor. `quickly` loads only its HTML, and runs no scripts."""
    context = None
    try:
        context = await new_context(
            browser,
            with_.identity if with_ else None,
            viewport={"width": WIDTH, "height": HEIGHT},
            # FlareSolverr's page has been through its scripts already.
            java_script_enabled=not quickly and not (with_ and with_.html),
            accept_downloads=False,
            service_workers="block",
        )
        page = await new_tab(context)
        if quickly or (with_ and with_.html):
            _WITHOUT_SCRIPTS.add(context)
        if quickly:
            await context.route("**/*", _only_the_page)
        if with_:
            url = await with_.use(page, url)
        await go(page, url, limit, quickly)
        yield page
    except PlaywrightError as error:
        raise explain_error(error, browser) from error
    finally:
        if context is not None and browser.is_connected():
            try:
                await context.close()
            except PlaywrightError:
                pass  # the browser stopped just now


async def _only_the_page(route: Route) -> None:
    if route.request.is_navigation_request() and route.request.frame.parent_frame is None:
        await route.continue_()
    else:
        await route.abort()


async def go(page: Page, url: str, limit: float, quickly: bool = False) -> None:
    """Raises PageError if the site answers with a problem."""
    answers: list[Response] = []

    def keep(response: Response) -> None:
        request = response.request
        if (
            request.is_navigation_request()
            and request.frame == page.main_frame
            and not 300 <= response.status < 400
        ):
            answers.append(response)

    page.on("response", keep)
    try:
        response = await _goto(page, url, limit)
    except PlaywrightError as error:
        # An error without a page, for which the browser shows one of its own.
        if "ERR_HTTP_RESPONSE_CODE_FAILURE" not in error.message or not answers:
            raise
        response = answers[-1]
    if response is None:
        raise PageError("no_answer")
    problem = _problem(response)
    if problem and problem.code in ("refused", "cloudflare") and not quickly:
        # Some sites refuse the first visit, run a script and then load the page again.
        for _ in range(SECOND_CHANCE * 10):
            await asyncio.sleep(0.1)
            if answers and _problem(answers[-1]) is None:
                await page.wait_for_load_state("domcontentloaded")
                return
    if problem:
        raise problem


async def _goto(page: Page, url: str, limit: float) -> Response | None:
    error_page = asyncio.Event()

    def look(frame: Frame) -> None:
        if frame == page.main_frame and frame.url.startswith("chrome-error:"):
            error_page.set()

    page.on("framenavigated", look)
    try:
        return await page.goto(url, wait_until="domcontentloaded", timeout=limit * 1000)
    except PlaywrightError as error:
        if "net::ERR_" in error.message and "ERR_ABORTED" not in error.message:
            # The browser shows an error page of its own, but only a moment later. By then, it would get in
            # the way of the next page.
            try:
                await asyncio.wait_for(error_page.wait(), 1)
            except TimeoutError:
                pass
        raise
    finally:
        page.remove_listener("framenavigated", look)


def _problem(response: Response) -> PageError | None:
    status, headers = response.status, response.headers
    if headers.get("cf-mitigated") == "challenge":
        return PageError("cloudflare")
    if status in (401, 403, 429):
        return PageError("refused", str(status))
    if status in (404, 410):
        return PageError("not_there", str(status))
    if status >= 400:
        return PageError("site_error", str(status))
    kind = headers.get("content-type", "text/html").split(";")[0].strip().lower()
    if not (kind.startswith("text/") or kind.endswith(("+xml", "/xml", "/json", "+json"))):
        return PageError("not_a_page", kind)
    return None


def explain_error(error: PlaywrightError, browser: Browser) -> PageError:
    message = error.message
    if not browser.is_connected() or "has been closed" in message or "Target crashed" in message:
        return PageError("browser_stopped")
    if isinstance(error, PlaywrightTimeout):
        return PageError("too_slow")
    if "Download is starting" in message or "ERR_ABORTED" in message:
        return PageError("not_a_page")
    if "ERR_TIMED_OUT" in message:
        return PageError("too_slow")
    if reason := re.search(r"net::(ERR_\w+)", message):
        return PageError("no_answer", reason[1])
    raise error  # a mistake in our own code
