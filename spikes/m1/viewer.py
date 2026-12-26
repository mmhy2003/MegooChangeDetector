"""A browser running here, shown and controlled from a web page, for signing in to sites.

python viewer.py --url https://… --text "text only seen when signed in" --save-to state/NAME.json
"""

import argparse
import asyncio
import json
import os
import secrets
import time
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, WebSocket
from fastapi.responses import FileResponse
from playwright.async_api import Browser, ElementHandle, Page, async_playwright
from playwright.async_api import Error as PlaywrightError

from sessions import PageState, SavedSession, capture, check, flaresolverr_identity, open_context

SCALE = 2  # draw twice as many pixels, so text is sharp on a phone
IDLE_SECONDS = 600
TAKEN_OVER = 4001

SELECT_AT = "([x, y]) => document.elementFromPoint(x, y)?.closest('select')"
SELECT_OPTIONS = "s => [...s.options].map(o => ({value: o.value, label: o.label}))"
# An iframe hides what has focus inside it, so assume it may want the keyboard.
FOCUS = """() => {
  const e = document.activeElement;
  if (!e) return {editable: false, secret: false};
  const buttons = ['button', 'submit', 'reset', 'checkbox', 'radio', 'file', 'image', 'range', 'color'];
  const editable = e.isContentEditable || e.matches('textarea, iframe')
    || (e.matches('input') && !buttons.includes(e.type));
  return {editable, secret: e.type === 'password'};
}"""
SHOW_FOCUSED = """() => {
  const e = document.activeElement;
  if (e && e !== document.body) e.scrollIntoView({block: 'center'});
}"""


class LoginBrowser:
    """The remote page. It outlives connections, so a phone can drop out and come back."""

    def __init__(self, browser: Browser, user_agent: str, start_url: str, test_text: str,
                 save_to: Path, idle_seconds: float):
        self.browser = browser
        self.user_agent = user_agent
        self.start_url = start_url
        self.test_text = test_text
        self.save_to = save_to
        self.idle_seconds = idle_seconds
        self.context = None
        self.pages: list[Page] = []
        self.size = (0, 0)
        self.socket: WebSocket | None = None
        self.select: ElementHandle | None = None
        self.last_input = time.monotonic()
        self.frame: bytes | None = None
        self.new_frame = asyncio.Event()
        self.lock = asyncio.Lock()  # one change of page or size at a time
        # A screenshot puts the page back to the size it had when it began, undoing a resize.
        self.drawing = asyncio.Lock()
        self.tasks: set[asyncio.Task] = set()

    @property
    def page(self) -> Page | None:
        return self.pages[-1] if self.pages else None

    # Connections

    async def connect(self, socket: WebSocket):
        previous, self.socket = self.socket, socket
        if previous:
            await previous.close(TAKEN_OVER)
        sender = asyncio.create_task(self._send_frames(socket))
        self.new_frame.set()  # show the current picture straight away
        if self.page:
            await self._send(t="page", url=self.page.url)
        try:
            async for text in socket.iter_text():
                self.last_input = time.monotonic()
                try:
                    await self._handle(json.loads(text))
                except PlaywrightError:
                    pass  # the page moved on or closed while we were using it
        finally:
            sender.cancel()
            if self.socket is socket:
                self.socket = None

    async def _send_frames(self, socket: WebSocket):
        # Only the newest picture matters, so a slow connection skips some.
        while True:
            await self.new_frame.wait()
            self.new_frame.clear()
            if picture := await self._picture():
                await socket.send_bytes(picture)

    async def _picture(self) -> bytes | None:
        """The page as it looks now.

        The live stream ignores the scale and is too blurry for small print, so it only
        tells us when something changed. The picture itself is a screenshot.
        """
        async with self.drawing:
            if not self.page:
                return None
            try:
                return await self.page.screenshot(type="jpeg", quality=70, scale="device", caret="initial", timeout=2000)
            except PlaywrightError:
                return self.frame  # better blurry than nothing

    async def _send(self, **message):
        if self.socket:
            try:
                await self.socket.send_json(message)
            except RuntimeError:
                pass  # the phone has just dropped out

    # What the viewer asks for

    async def _handle(self, message: dict):
        kind = message["t"]
        if kind == "size":
            await self._resize(message["w"], message["h"])
        elif not self.page:
            return
        elif kind == "tap":
            await self._tap(message["x"], message["y"])
        elif kind == "scroll":
            await self.page.mouse.move(message["x"], message["y"])
            await self.page.mouse.wheel(message["dx"], message["dy"])
        elif kind == "text":
            await self.page.keyboard.insert_text(message["s"])
        elif kind == "key":
            await self.page.keyboard.press(message["k"])
        elif kind == "select" and self.select:
            await self.select.select_option(message["value"])
        elif kind == "save":
            await self._save()

    async def _resize(self, width: int, height: int):
        async with self.lock:
            if not self.context:
                await self._open(width, height)
            elif self.size != (width, height):
                self.size = (width, height)
                await self._show()
                await self.page.evaluate(SHOW_FOCUSED)

    async def _tap(self, x: float, y: float):
        # An open dropdown is drawn outside the page, so the viewer shows its own list.
        self.select = (await self.page.evaluate_handle(SELECT_AT, [x, y])).as_element()
        if self.select:
            await self._send(t="options", options=await self.select.evaluate(SELECT_OPTIONS))
            return
        await self.page.mouse.click(x, y)
        try:
            focus = await self.page.evaluate(FOCUS)
        except PlaywrightError:
            focus = {"editable": False, "secret": False}  # the tap led to another page
        await self._send(t="focus", **focus)

    async def _save(self):
        if not await self.page.get_by_text(self.test_text).first.is_visible():
            await self._send(t="saved", ok=False, message="You're not signed in yet")
            return
        saved = await capture(self.context, self.user_agent)
        result = await check(self.browser, saved, self.page.url, self.start_url, self.test_text)
        if result.state != PageState.SIGNED_IN:
            await self._send(t="saved", ok=False, message="This site doesn't let its session be reused")
            return
        write_private(self.save_to, result.session)
        await self._send(t="saved", ok=True, message="Session saved")

    # The remote page

    async def _open(self, width: int, height: int):
        self.size = (width, height)
        self.last_input = time.monotonic()
        self.context = await open_context(self.browser, self.user_agent, width=width, height=height, scale=SCALE)
        self.context.on("page", lambda page: self._start(self._page_opened(page)))
        self._start(self._close_when_idle())
        page = await self.context.new_page()
        self._add(page)
        await self._show()
        try:
            await page.goto(self.start_url, wait_until="domcontentloaded")
        except PlaywrightError:
            await self._send(t="message", message="This page didn't load")

    def _add(self, page: Page):
        if page in self.pages:
            return
        self.pages.append(page)
        page.on("close", lambda _: self._start(self._page_closed(page)))
        page.on("framenavigated", lambda frame: self._start(self._moved(page, frame)))

    async def _page_opened(self, page: Page):
        async with self.lock:
            if page in self.pages:
                return
            await self.page.screencast.stop()
            self._add(page)
            await self._show()

    async def _page_closed(self, page: Page):
        async with self.lock:
            if page in self.pages:
                self.pages.remove(page)
                if self.page:
                    await self._show()

    async def _moved(self, page: Page, frame):
        if page is self.page and frame is page.main_frame:
            await self._send(t="page", url=page.url)

    async def _show(self):
        """Watch the current page, at the current size."""
        page, (width, height) = self.page, self.size
        await self._send(t="page", url=page.url)
        await page.screencast.stop()
        async with self.drawing:
            await page.set_viewport_size({"width": width, "height": height})
        await page.screencast.start(
            on_frame=lambda frame: self._got_frame(page, frame["data"]),
            size={"width": width, "height": height},
        )

    def _got_frame(self, page: Page, data: bytes):
        # Taking a screenshot can produce another, identical frame. Ignoring it prevents a loop.
        if page is self.page and data != self.frame:
            self.frame = data
            self.new_frame.set()

    async def _close_when_idle(self):
        while (left := self.last_input + self.idle_seconds - time.monotonic()) > 0:
            await asyncio.sleep(left)
        await self.close()
        await self._send(t="closed",
                         message="Closed because nothing happened for a while. Reload to start again.")

    async def close(self):
        async with self.lock:
            context, self.context = self.context, None
            self.pages.clear()
            self.frame = None
            if context:
                await context.close()

    def _start(self, coroutine):
        async def quietly():
            try:
                await coroutine
            except PlaywrightError:
                pass  # the page closed while we were reacting to it

        task = asyncio.create_task(quietly())
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)


def write_private(path: Path, session: SavedSession):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)  # an existing file would keep its old permissions
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as file:
        file.write(session.to_json())


def create_viewer(browser: Browser, user_agent: str, start_url: str, test_text: str,
                  save_to: Path, token: str, idle_seconds: float = IDLE_SECONDS) -> FastAPI:
    login_browser = LoginBrowser(browser, user_agent, start_url, test_text, save_to, idle_seconds)

    @asynccontextmanager
    async def lifespan(_):
        yield
        for task in list(login_browser.tasks):
            task.cancel()
        await login_browser.close()

    app = FastAPI(lifespan=lifespan)
    app.state.login_browser = login_browser

    def allowed(given: str) -> bool:
        return secrets.compare_digest(given, token)

    @app.get("/")
    def viewer_page(token: str = ""):
        if not allowed(token):
            raise HTTPException(403)
        return FileResponse(Path(__file__).with_name("viewer.html"), headers={"Referrer-Policy": "no-referrer"})

    @app.websocket("/ws")
    async def connection(socket: WebSocket, token: str = ""):
        if not allowed(token):
            await socket.close()
            return
        await socket.accept()
        await login_browser.connect(socket)

    return app


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True, help="the site's sign-in page")
    parser.add_argument("--text", required=True, help="text that only shows when signed in")
    parser.add_argument("--save-to", required=True, type=Path)
    args = parser.parse_args()
    token = secrets.token_urlsafe(16)
    async with async_playwright() as p:
        browser = await p.chromium.connect("ws://browser:3000/")
        app = create_viewer(browser, await flaresolverr_identity(), args.url, args.text, args.save_to, token)
        print(f"Open http://THIS-COMPUTER:8020/?token={token}", flush=True)
        # No access log: it would contain the token.
        await uvicorn.Server(uvicorn.Config(app, "0.0.0.0", 8020, log_level="warning", access_log=False)).serve()


if __name__ == "__main__":
    asyncio.run(main())
