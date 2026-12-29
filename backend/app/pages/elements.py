from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Literal

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import JSHandle, Page

from app.checks.numbers import numbers_in
from app.pages.reading import Box, normal
from app.pages.script import about, call, keep
from app.pages.step import Hide

MOST = 5000
MOST_EMPTY = 50
LONGEST = 200  # characters of the text
SMALLEST_FRAME = 24  # pixels each way
LONGEST_NUMBER = 40  # characters around a number that can be watched as one


@dataclass(frozen=True)
class Element:
    """Something on a page that can be picked."""

    selector: str
    box: Box
    parent: int | None  # the element around it, as its place in the list
    text: str
    tag: str
    kind: Literal["text", "list", "picture", "empty", "frame"] = "text"
    label: str = ""  # what a picture, a frame or an empty place says about itself
    front: bool = False  # it lies in front of the page, like a popup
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


COVERED = 10  # of 40 places in the window


async def covered(page: Page) -> bool:
    """Whether something lies in front of a large part of the page."""
    return await call(page, "cover") >= COVERED


@dataclass(frozen=True)
class Thing:
    """Something to tap on, and where it is on the whole page."""

    words: str
    x: int
    y: int
    front: bool


MOST_THINGS = 60


async def tappable(page: Page) -> list[Thing]:
    """What lies in front comes first, or else in the order of the page."""
    await page.evaluate("scrollTo({ top: 0, behavior: 'instant' })")
    found = []
    for frame in page.frames:
        try:
            left_edge, top_edge, front = 0, 0, False
            if frame.parent_frame:
                around = await frame.frame_element()
                box = await around.bounding_box()
                if box is None or box["width"] < SMALLEST_FRAME or box["height"] < SMALLEST_FRAME:
                    continue
                if not await about(around, "isReachable"):
                    continue
                left_edge, top_edge = box["x"], box["y"]
                front = (await about(around, "tapOn")).get("front", False)
            for thing in await call(frame, "tappables", {"most": MOST_THINGS}):
                x, y = round(thing["x"] + left_edge), round(thing["y"] + top_edge)
                found.append(Thing(thing["words"], x, y, front or thing["front"]))
        except PlaywrightError:
            continue  # a frame that is still loading, or has just gone
    return sorted(found, key=lambda thing: not thing.front)[:MOST_THINGS]


async def find(page: Page, hide: Sequence[Hide] = ()) -> Found:
    if hide:
        await call(page, "hide", {"parts": [part.model_dump() for part in hide], "keep": []})
    kept = await keep(page, "pickable", {"most": MOST, "longest": LONGEST, "mostEmpty": MOST_EMPTY})
    found = await kept.evaluate("kept => kept.found")
    elements = []
    for e in found["elements"]:
        text = normal(e["text"])[:LONGEST]
        how = {name: e[name] for name in ("selector", "parent", "tag", "kind", "label", "front")}
        elements.append(Element(**how, box=tuple(e["box"]), text=text, number=number_in(text)))
    return Found(elements, [EmptyPlace(**place) for place in found["empty"]], kept)


def number_in(text: str) -> dict[str, str | None] | None:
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
