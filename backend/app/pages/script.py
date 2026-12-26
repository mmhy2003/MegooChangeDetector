from pathlib import Path
from typing import Any

from playwright.async_api import Page

_SOURCE = (Path(__file__).parent / "js" / "page.js").read_text()


async def call(page: Page, function: str, argument: dict[str, Any]) -> Any:
    """Calls a function from page.js inside the page."""
    return await page.evaluate(f"([name, argument]) => ({_SOURCE})[name](argument)", [function, argument])
