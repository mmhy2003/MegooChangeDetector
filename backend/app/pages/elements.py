from dataclasses import dataclass

from playwright.async_api import Page

from app.pages.reading import Box, normal
from app.pages.script import call

MOST = 5000
LONGEST = 200  # characters of the text


@dataclass(frozen=True)
class Element:
    """Something on a page that can be picked."""

    selector: str
    box: Box
    parent: int | None  # the element around it, as its place in the list
    text: str


async def pickable(page: Page) -> list[Element]:
    found = await call(page, "pickable", {"most": MOST, "longest": LONGEST})
    return [Element(e["selector"], tuple(e["box"]), e["parent"], normal(e["text"])[:LONGEST]) for e in found]
