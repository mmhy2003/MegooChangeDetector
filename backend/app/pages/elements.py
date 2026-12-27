from dataclasses import dataclass

from playwright.async_api import Page

from app.pages.reading import Box, normal
from app.pages.script import call

MOST = 5000
MOST_EMPTY = 50
LONGEST = 200  # characters of the text


@dataclass(frozen=True)
class Element:
    """Something on a page that can be picked."""

    selector: str
    box: Box
    parent: int | None  # the element around it, as its place in the list
    text: str
    tag: str


@dataclass(frozen=True)
class EmptyPlace:
    """Something without a text, in which one could appear. Only AI chooses these."""

    selector: str
    parent: int | None  # the element around it
    hint: str  # its id or class
    at: int  # how many elements are in front of it


async def look_around(page: Page) -> tuple[list[Element], list[EmptyPlace]]:
    found = await call(page, "pickable", {"most": MOST, "longest": LONGEST, "mostEmpty": MOST_EMPTY})
    elements = [
        Element(e["selector"], tuple(e["box"]), e["parent"], normal(e["text"])[:LONGEST], e["tag"])
        for e in found["elements"]
    ]
    return elements, [EmptyPlace(**place) for place in found["empty"]]


async def pickable(page: Page) -> list[Element]:
    return (await look_around(page))[0]
