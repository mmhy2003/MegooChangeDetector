"""A page that runs here, is shown on the user's screen and does what they do there."""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from contextlib import suppress
from dataclasses import dataclass

from playwright.async_api import Browser, BrowserContext, Dialog, ElementHandle, Frame, Page
from playwright.async_api import Error as PlaywrightError

from app.checks.problems import explain
from app.cloudflare.solver import cookies_for
from app.cloudflare.ways import Doors
from app.logins.sessions import EMPTY, Session, SessionTooLarge, capture, new_page, open_context, with_cookies
from app.logins.signed_in import Marks, Seen, compare, lines_of, look
from app.pages.identity import has_taken_over, new_tab
from app.pages.loading import LIMIT, PageError, Pass, explain_error, open_page

log = logging.getLogger("checker")

IDLE = 600  # seconds without input
SCALE = 2  # twice the pixels, so that small print is sharp on a phone
SMALLEST, LARGEST = 200, 1600  # pixels each way
LONGEST_TYPED = 50  # characters that are typed key by key
CONFIRMED_WITHIN = 3  # seconds until a picture counts as seen
KEYS = {
    "Backspace", "Delete", "Enter", "Tab", "Shift+Tab", "Escape", "Home", "End",
    "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight",
}  # fmt: skip
OWN_LINES = 0.2  # share of what the user sees that strangers don't, from which on it's a private page

NOT_SAVED = {
    "not_signed_in": "This page looks the same without signing in. Go to one that only you can see, such as "
    "your orders.",
    "not_reusable": "This site doesn't let its session be used again, so it can't be watched. You can try "
    "once more.",
    "too_large": "This site keeps too much in the browser to save it.",
    "unexpected": "Something went wrong while saving. Try again.",
}
IDLE_MESSAGE = "Closed, because nothing happened for 10 minutes. Start again when you're ready."

# Goes into frames as well, see _under.
AT = "([x, y]) => document.elementFromPoint(x, y)"
CORNER = "e => { const r = e.getBoundingClientRect(); return [r.x + e.clientLeft, r.y + e.clientTop] }"
OPTIONS = """s => [...s.options].map(o =>
  ({value: o.value, label: o.label, chosen: o.selected, disabled: o.disabled}))"""
FOCUS = """() => {
  const e = document.activeElement;
  if (e?.matches('iframe, frame')) return null;
  const buttons = ['button', 'submit', 'reset', 'checkbox', 'radio', 'file', 'image', 'range', 'color'];
  const editable = !!e && (e.isContentEditable || e.matches('textarea')
    || (e.matches('input') && !buttons.includes(e.type)));
  return {editable, secret: editable && e.type === 'password'};
}"""
SHOW_FOCUSED = """() => {
  const e = document.activeElement;
  if (e && e !== document.body) e.scrollIntoView({block: 'center'});
}"""


@dataclass(frozen=True)
class Result:
    session: Session
    marks: Marks
    test_url: str


class NotSaved(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(code)
        self.code, self.message = code, message


class LoginBrowser:
    """It outlives connections, so a phone can drop out and come back. `over` is set when it's done."""

    def __init__(
        self,
        browser: Browser,
        sign_in_url: str,
        test_url: str | None,
        session: Session | None,
        send: Callable[[dict | bytes], Awaitable[None]],
        save: Callable[[Result], Awaitable[int]],
        doors: Doors,
        idle: float = IDLE,
    ):
        self._browser = browser
        self._sign_in_url = sign_in_url
        self._test_url = test_url
        self._session = session
        self._send = send
        self._store = save
        self._doors = doors
        self._idle = idle
        self.over = asyncio.Event()
        self._context: BrowserContext | None = None
        self._pages: list[Page] = []
        self._size = (0, 0)
        self._select: ElementHandle | None = None
        self._question: Dialog | None = None
        self._last_input = time.monotonic()
        self._stream: bytes | None = None
        self._focus: dict | None = None  # what the screen was told
        self._focusing = asyncio.Lock()  # or an older answer could be sent last
        self._changed = asyncio.Event()
        self._seen = asyncio.Event()
        self._lock = asyncio.Lock()  # one change of page or size at a time
        # A screenshot puts the page back to the size it had when it began, which would undo a resize.
        self._drawing = asyncio.Lock()
        self._inbox: asyncio.Queue[dict] = asyncio.Queue()
        self._tasks: set[asyncio.Task] = set()
        for work in (self._work(), self._show_pictures(), self._watch_the_clock()):
            self._start(work)

    @property
    def page(self) -> Page | None:
        return self._pages[-1] if self._pages else None

    # What the user does

    def receive(self, message: dict) -> None:
        self._last_input = time.monotonic() if message.get("t") != "seen" else self._last_input
        if message.get("t") == "seen":
            self._seen.set()
        elif message.get("t") == "answer":
            # Not in line with the others: the tap that led to the question waits for it.
            self._start(self._answer(bool(message.get("ok"))))
        else:
            self._inbox.put_nowait(message)

    async def _work(self) -> None:
        while True:
            message = await self._inbox.get()
            try:
                await self._handle(message)
            except PlaywrightError:
                pass  # the page moved on or closed while we were using it
            except (KeyError, TypeError, ValueError) as error:
                log.warning("The login browser got a message it can't use (%s)", type(error).__name__)

    async def _handle(self, message: dict) -> None:
        kind, page = message["t"], self.page
        if kind == "size":
            await self._resize(int(message["w"]), int(message["h"]))
        elif page is None:
            return
        elif kind == "tap":
            await self._tap(page, float(message["x"]), float(message["y"]))
        elif kind == "scroll":
            await page.mouse.move(float(message["x"]), float(message["y"]))
            await page.mouse.wheel(float(message["dx"]), float(message["dy"]))
        elif kind == "text":
            await self._type(page, str(message["s"]))
        elif kind == "key" and message["k"] in KEYS:
            await page.keyboard.press(message["k"])
            if message["k"] in ("Enter", "Tab", "Shift+Tab"):
                self._focus = None  # the screen wants to know what's next, even if it's the same
                self._changed.set()
        elif kind == "select" and self._select:
            await self._select.select_option(str(message["value"]))
        elif kind == "save":
            await self._save(page)

    async def _type(self, page: Page, text: str) -> None:
        # Boxes for a code often react to keys, and ignore text that just appears.
        if len(text) <= LONGEST_TYPED:
            await page.keyboard.type(text)
        else:
            await page.keyboard.insert_text(text)

    async def _tap(self, page: Page, x: float, y: float) -> None:
        # The browser draws an open dropdown outside of the page, so the user gets a list of our own.
        element = await _under(page, x, y)
        self._select = None
        if element and await element.evaluate("e => !!e.closest('select')"):
            self._select = (await element.evaluate_handle("e => e.closest('select')")).as_element()
            await self._send({"t": "options", "options": await self._select.evaluate(OPTIONS)})
            return
        await page.mouse.click(x, y)
        async with self._focusing:
            self._focus = await _focus_of(page)
            await self._send({"t": "focus", **self._focus, "tapped": True})

    async def _tell_focus(self, page: Page) -> None:
        """Sites move it as well, such as to the password after Enter. The screen has to know that before
        the user goes on typing, so that the phone's keyboard doesn't learn the password."""
        async with self._focusing:
            focus = await _focus_of(page)
            if focus != self._focus and page is self.page:
                self._focus = focus
                await self._send({"t": "focus", **focus, "tapped": False})

    async def _answer(self, ok: bool) -> None:
        question, self._question = self._question, None
        if question:
            await (question.accept(question.default_value or None) if ok else question.dismiss())

    # Saving

    async def _save(self, page: Page) -> None:
        await self._send({"t": "saving"})
        try:
            watches = await self._store(await self._find_test_page(page))
        except NotSaved as reason:
            await self._send({"t": "not_saved", "code": reason.code, "message": reason.message})
        except SessionTooLarge:
            await self._send({"t": "not_saved", "code": "too_large", "message": NOT_SAVED["too_large"]})
        except Exception as error:  # anything else would leave the user waiting
            log.warning("Saving a session failed (%s)", type(error).__name__)
            await self._send({"t": "not_saved", "code": "unexpected", "message": NOT_SAVED["unexpected"]})
        else:
            await self._send({"t": "saved", "watches": watches})
            self.over.set()
        self._last_input = time.monotonic()

    async def _find_test_page(self, page: Page) -> Result:
        """Makes sure that the session works in a new browser, and learns what its test page looks like."""
        session, live = await capture(self._context, self._session), await lines_of(page)
        if not has_taken_over(self._context):
            await self._doors.passed_by_hand(page.url, await self._context.cookies(page.url))
        reason = None
        for url in dict.fromkeys(filter(None, (self._test_url, page.url))):
            is_live = url == page.url
            try:
                inside, session = await self._visit(url, session)
                outside, _ = await self._visit(url, None)
            except PageError as error:
                reason = NotSaved("page_problem", explain(error.code, error.detail).title + ".")
                continue
            if inside.status >= 400:
                reason = NotSaved("page_problem", explain("refused", str(inside.status)).title + ".")
                continue
            marks = compare(inside, outside, live if is_live else None)
            if marks:
                return Result(session, marks, url)
            if is_live:
                code = "not_reusable" if _is_private(live, outside) else "not_signed_in"
                reason = NotSaved(code, NOT_SAVED[code])
        raise reason

    async def _visit(self, url: str, session: Session | None) -> tuple[Seen, Session]:
        cookies = session.storage_state["cookies"] if session else []

        async def enter(with_: Pass | None) -> tuple[Seen, Session]:
            return await self._look(url, session, with_)

        return await self._doors.through(url, enter, cookies=lambda: cookies_for(cookies, url))

    async def _look(self, url: str, session: Session | None, with_: Pass | None) -> tuple[Seen, Session]:
        if with_ and with_.html is not None:
            async with open_page(self._browser, url, False, LIMIT, with_) as page:
                seen = Seen(200, page.url, await lines_of(page))
            return seen, with_cookies(session or EMPTY, with_.fresh)
        if session and with_:
            session = with_cookies(session, with_.fresh)
        context = await open_context(self._browser, session, with_=with_)
        try:
            page = await new_page(context, session)
            seen = await look(page, url)
            return seen, await capture(context, session)
        except PlaywrightError as error:
            raise explain_error(error, self._browser) from None
        finally:
            with suppress(PlaywrightError):
                await context.close()

    # The remote page

    async def _resize(self, width: int, height: int) -> None:
        width, height = (min(max(length, SMALLEST), LARGEST) for length in (width, height))
        async with self._lock:
            if self._context is None:
                await self._open(width, height)
                return
            changed = self._size != (width, height)
            self._size = (width, height)
            if self.page:
                await self._show()  # also for a new screen of the same size: it hasn't seen anything yet
                if changed:
                    await self.page.evaluate(SHOW_FOCUSED)
            self._seen.set()
            self._changed.set()

    async def _open(self, width: int, height: int) -> None:
        self._size = (width, height)
        self._context = await open_context(
            self._browser, self._session, width=width, height=height, scale=SCALE, popups=True
        )
        self._context.set_default_timeout(10_000)
        page = await new_page(self._context, self._session)
        self._add(page)
        self._context.on("page", lambda page: self._start(self._page_opened(page)))
        await self._show()
        self._start(self._go(page))

    async def _go(self, page: Page) -> None:
        passing = False

        def asks_cloudflare(_: float) -> None:
            nonlocal passing
            passing = True
            self._start(self._send({"t": "passing", "busy": True}))

        cookies = self._session.storage_state["cookies"] if self._session else []
        try:
            await self._doors.open_in(
                page,
                self._sign_in_url,
                more_time=asks_cloudflare,
                cookies=cookies_for(cookies, self._sign_in_url),
            )
        except (PageError, PlaywrightError) as error:
            problem = error if isinstance(error, PageError) else explain_error(error, self._browser)
            # Otherwise there's something to see: a page of the site, or Cloudflare's, which the user can try.
            if problem.code in ("no_answer", "too_slow", "not_a_page"):
                title, advice = explain(problem.code, problem.detail)
                await self._send({"t": "problem", "title": title, "advice": advice})
        finally:
            if passing:
                await self._send({"t": "passing", "busy": False})

    def _add(self, page: Page) -> None:
        self._pages.append(page)
        page.on("close", lambda _: self._start(self._page_closed(page)))
        page.on("framenavigated", lambda frame: self._start(self._moved(page, frame)))
        page.on("dialog", lambda dialog: self._start(self._asked(dialog)))

    async def _page_opened(self, page: Page) -> None:
        async with self._lock:
            if page in self._pages:
                return
            if self.page:
                await self.page.screencast.stop()
            self._add(page)
            await self._show()

    async def _page_closed(self, page: Page) -> None:
        async with self._lock:
            if page not in self._pages:
                return
            self._pages.remove(page)
            if self.page:
                await self._show()
            elif self._context and not self.over.is_set():
                await new_tab(self._context)  # comes back through _page_opened

    async def _moved(self, page: Page, frame: Frame) -> None:
        if page is self.page and frame is page.main_frame:
            await self._send({"t": "page", "url": page.url})

    async def _asked(self, dialog: Dialog) -> None:
        if dialog.type == "beforeunload":
            await dialog.accept()
            return
        self._question = dialog
        text = {"text": dialog.message, "can_cancel": dialog.type != "alert"}
        await self._send({"t": "question", **text})

    async def _show(self) -> None:
        """Watches the current page, at the current size."""
        page, (width, height) = self.page, self._size
        await self._send({"t": "page", "url": page.url})
        await page.screencast.stop()
        async with self._drawing:
            await page.set_viewport_size({"width": width, "height": height})
        await page.screencast.start(
            on_frame=lambda frame: self._got_frame(page, frame["data"]),
            size={"width": width, "height": height},
        )

    def _got_frame(self, page: Page, data: bytes) -> None:
        # Taking a screenshot can produce another frame that looks the same. Ignoring it prevents a loop.
        if page is self.page and data != self._stream:
            self._stream = data
            self._changed.set()

    async def _show_pictures(self) -> None:
        """Only the newest one matters, so a slow phone skips some."""
        while True:
            await self._changed.wait()
            self._changed.clear()
            if self.page:
                await self._tell_focus(self.page)
            if picture := await self._picture():
                self._seen.clear()
                await self._send(picture)
                with suppress(TimeoutError):
                    await asyncio.wait_for(self._seen.wait(), CONFIRMED_WITHIN)

    async def _picture(self) -> bytes | None:
        """The live stream ignores the scale and is too blurry for small print. It only tells when to look."""
        async with self._drawing:
            if not self.page:
                return None
            try:
                return await self.page.screenshot(
                    type="jpeg", quality=70, scale="device", caret="initial", timeout=2000
                )
            except PlaywrightError:
                return self._stream  # better blurry than nothing

    # The end

    async def _watch_the_clock(self) -> None:
        while (left := self._last_input + self._idle - time.monotonic()) > 0:
            await asyncio.sleep(left)
        await self._send({"t": "closed", "code": "idle", "message": IDLE_MESSAGE})
        self.over.set()

    async def close(self) -> None:
        self.over.set()
        for task in list(self._tasks):
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        context, self._context = self._context, None
        self._pages.clear()
        if context:
            with suppress(PlaywrightError):
                await context.close()

    def _start(self, work: Awaitable) -> None:
        async def quietly() -> None:
            try:
                await work
            except PlaywrightError:
                pass  # the page closed while we were reacting to it

        task = asyncio.create_task(quietly())
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)


async def _focus_of(page: Page) -> dict:
    """Whether something can be typed at the moment, and whether it's a password."""
    nothing = {"editable": False, "secret": False}
    try:
        frame = page.main_frame
        while (focus := await frame.evaluate(FOCUS)) is None:  # it's in a frame
            element = (await frame.evaluate_handle("document.activeElement")).as_element()
            inner = await element.content_frame() if element else None
            if inner is None:
                return nothing
            frame = inner
        return focus
    except PlaywrightError:
        return nothing  # the page is moving on


async def _under(page: Page, x: float, y: float) -> ElementHandle | None:
    """What's at this place, also inside of frames."""
    frame = page.main_frame
    while True:
        element = (await frame.evaluate_handle(AT, [x, y])).as_element()
        inner = await element.content_frame() if element else None
        if inner is None:
            return element
        left, top = await element.evaluate(CORNER)
        x, y, frame = x - left, y - top, inner


def _is_private(live: tuple[str, ...], outside: Seen) -> bool:
    own = [line for line in live if line not in outside.lines]
    return len(own) > OWN_LINES * len(live)
