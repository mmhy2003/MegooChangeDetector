from dataclasses import dataclass, replace
from typing import Literal

from playwright.async_api import JSHandle, Page

from app.checks.numbers import numbers_in
from app.pages.reading import Box, normal
from app.pages.script import keep

MOST = 5000
MOST_EMPTY = 50
LONGEST = 200  # characters of the text
LONGEST_NUMBER = 40  # characters around a number that can be watched as one


@dataclass(frozen=True)
class Element:
    """Something on a page that can be picked."""

    selector: str
    box: Box
    parent: int | None  # the element around it, as its place in the list
    text: str
    tag: str
    kind: Literal["text", "list", "picture", "empty"] = "text"
    label: str = ""  # what a picture or an empty place says about itself
    number: dict[str, str | None] | None = None  # if there's exactly one in a short text


@dataclass(frozen=True)
class EmptyPlace:
    """Something without a text, in which one could appear. Only AI chooses these."""

    selector: str
    parent: int | None  # the element around it
    hint: str  # its id or class
    at: int  # how many elements are in front of it


@dataclass(frozen=True)
class Found:
    elements: list[Element]
    empty_places: list[EmptyPlace]
    kept: JSHandle

    async def measured(self) -> list[Element]:
        """The same elements, where they are now. New ones aren't looked for."""
        boxes = await self.kept.evaluate("kept => kept.measure()")
        return [
            replace(element, box=tuple(box)) if box and box[3] else element
            for element, box in zip(self.elements, boxes, strict=True)
        ]


async def find(page: Page) -> Found:
    kept = await keep(page, "pickable", {"most": MOST, "longest": LONGEST, "mostEmpty": MOST_EMPTY})
    found = await kept.evaluate("kept => kept.found")
    elements = []
    for e in found["elements"]:
        text = normal(e["text"])[:LONGEST]
        element = Element(e["selector"], tuple(e["box"]), e["parent"], text, e["tag"], e["kind"], e["label"])
        elements.append(replace(element, number=_number(text)))
    return Found(elements, [EmptyPlace(**place) for place in found["empty"]], kept)


def _number(text: str) -> dict[str, str | None] | None:
    if len(text) > LONGEST_NUMBER or len(numbers := numbers_in(text)) != 1:
        return None
    (number,) = numbers
    other = None if number.other is None else str(number.other)
    return {"value": str(number.value), "other": other, "point": number.point}


async def look_around(page: Page) -> tuple[list[Element], list[EmptyPlace]]:
    found = await find(page)
    return found.elements, found.empty_places


async def pickable(page: Page) -> list[Element]:
    return (await find(page)).elements
