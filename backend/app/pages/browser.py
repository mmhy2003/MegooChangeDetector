import asyncio
from typing import Self

from playwright.async_api import Browser, Playwright, async_playwright
from playwright.async_api import Error as PlaywrightError

from app.pages.loading import PageError


class Chrome:
    """The connection to the browser container. It connects again when the browser was restarted."""

    def __init__(self, url: str):
        self._url = url  # contains the key: never log it
        self._playwright: Playwright | None = None
        self._browser: Browser | None = None
        self._connecting = asyncio.Lock()

    async def __aenter__(self) -> Self:
        self._playwright = await async_playwright().start()
        return self

    async def __aexit__(self, *_) -> None:
        if self._browser:
            await self._browser.close()
        await self._playwright.stop()

    async def browser(self) -> Browser:
        async with self._connecting:
            if self._browser is None or not self._browser.is_connected():
                try:
                    self._browser = await self._playwright.chromium.connect(self._url, timeout=10_000)
                except PlaywrightError:
                    raise PageError("browser_stopped") from None  # the message would contain the key
            return self._browser


def identity(browser: Browser) -> str:
    """What the browser calls itself, without mentioning that nobody is looking at it."""
    major = browser.version.split(".")[0]
    engine = "AppleWebKit/537.36 (KHTML, like Gecko)"
    return f"Mozilla/5.0 (X11; Linux x86_64) {engine} Chrome/{major}.0.0.0 Safari/537.36"
