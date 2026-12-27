from pathlib import Path
from typing import Any

from playwright.async_api import ElementHandle, Frame, JSHandle, Page

_SOURCE = (Path(__file__).parent / "js" / "page.js").read_text()


async def call(page: Page | Frame, function: str, argument: Any = None) -> Any:
    """Calls a function from page.js inside the page."""
    return await page.evaluate(f"([name, argument]) => ({_SOURCE})[name](argument)", [function, argument])


async def keep(page: Page | Frame, function: str, argument: Any = None) -> JSHandle:
    """The same, but what it gives back stays in the page, so that it can hold on to elements."""
    return await page.evaluate_handle(
        f"([name, argument]) => ({_SOURCE})[name](argument)", [function, argument]
    )


async def about(element: ElementHandle, function: str) -> Any:
    """Calls it with an element."""
    return await element.evaluate(f"(element, name) => ({_SOURCE})[name](element)", function)
