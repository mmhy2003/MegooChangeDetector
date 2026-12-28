"""How parts of a page look. What that means is decided elsewhere."""

import asyncio
import time
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from playwright.async_api import Page

from app.pages.loading import HEIGHT, WIDTH, runs_scripts
from app.pages.script import call
from app.pictures.compare import ALIKE, Unusable, check, compare, is_another, is_blank

if TYPE_CHECKING:
    from app.pages.reading import Box, Target

TALLEST = 4000  # pixels
TALLEST_PAGE = 10_000  # of which there's a picture to choose from
LOADED_WITHIN = 5  # seconds
LONGEST_SCROLLING = 10
A_LITTLE = 1.5  # seconds, for images that are only a small part of it
# Seconds between looks. Uneven, so that something that comes back regularly is noticed.
WAITS = (4, 5, 4, 5)
# Then a few more in a row, because what flickers can look the same twice by chance. In a simulation of
# flickering every 0.1 to 1.5 seconds, these missed the least.
QUICK_WAITS = (0.3, 0.1, 0.1, 0.45, 0.45)
Kind = Literal["seen", "image"]


@dataclass(frozen=True)
class Shot:
    image: bytes | None  # a JPEG. None if it can't be compared
    size: tuple[int, int]  # of the image
    trouble: Literal["moves", "not_loaded"] | None = None
    covered: tuple[str, ...] = ()  # the names of what lies in front of it, and isn't part of it


def alike(kind: Kind, one: Shot, other: Shot, most: float = ALIKE) -> bool:
    """`most`: how much of it may differ, see calm()."""
    if one.image is None or other.image is None:
        return one.trouble == other.trouble
    if one.covered != other.covered:
        return False
    if kind == "image":
        return not is_another(one.image, other.image)
    return compare(one.image, other.image).share < most


@dataclass
class _Part:
    place: int  # in the list of targets
    target: "Target"
    shot: Shot | None = None
    times: int = 1  # that it has looked the same in a row
    is_known: bool = False  # it looks as it did the last time


async def take(
    page: Page,
    targets: Sequence["Target"],
    same: Callable[[int, Shot], bool],
    tidy: Callable[[], Awaitable[None]],
) -> list[Shot | None]:
    """A picture of each target that wants one, once it holds still. None if there's nothing to see.

    `same` says whether a target looks as it did the last time. `tidy` is called before each look, for popups
    that have come meanwhile.
    """
    parts = [_Part(i, target) for i, target in enumerate(targets) if target.shot]

    async def look(part: _Part, *, is_first: bool = False) -> None:
        before, part.shot = part.shot, await _look(page, part.target, is_first)
        if before and part.shot:
            how = (part.target.shot, before, part.shot, part.target.calm)
            part.times = part.times + 1 if await asyncio.to_thread(alike, *how) else 1

    waiting = parts
    for wait in (0, *WAITS):
        if wait:
            await page.wait_for_timeout(wait * 1000)
        await tidy()
        for part in waiting:
            await look(part, is_first=not wait)
            if part.shot and not part.target.first:
                part.is_known = await asyncio.to_thread(same, part.place, part.shot)
        waiting = [part for part in waiting if part.shot and not part.is_known]
        calm = [part for part in waiting if part.times >= (3 if part.target.first else 2)]
        for quick in QUICK_WAITS if calm else ():
            await page.wait_for_timeout(quick * 1000)
            for part in calm:
                await look(part)
            calm = [part for part in calm if part.shot and part.times > 1]
        waiting = [part for part in waiting if part.shot and part not in calm]
        if not waiting:
            break
    for part in waiting:
        part.shot = Shot(None, part.shot.size, "moves", part.shot.covered)
    shots: list[Shot | None] = [None] * len(targets)
    for part in parts:
        shots[part.place] = part.shot
    return shots


async def scroll_through(page: Page, top: int, bottom: int) -> None:
    """For what is only loaded when it comes into view."""
    start, y = time.monotonic(), top
    while y < min(bottom, await page_height(page)) and time.monotonic() - start < LONGEST_SCROLLING:
        await page.evaluate("y => scrollTo({ top: y, behavior: 'instant' })", y)
        await page.wait_for_timeout(100)
        y += HEIGHT


async def page_height(page: Page) -> int:
    return await page.evaluate("Math.max(document.documentElement.scrollHeight, innerHeight)")


async def _look(page: Page, target: "Target", is_first: bool) -> Shot | None:
    what = {
        "selector": target.selector,
        "exact": target.exact,
        "box": target.box,
        "shot": target.shot,
        "tallest": TALLEST,
        "scripts": runs_scripts(page),
    }
    if is_first and target.box:
        # What's above it has to be complete, or it would be about something else than the user has seen. The
        # page can even be too short for it until then.
        await scroll_through(page, 0, target.box[1] + target.box[3])
    elif is_first:
        if (place := await call(page, "placeOf", what)) is None:
            return None
        if place[1] + place[3] > page.viewport_size["height"]:
            # Many images are only loaded when they come into view.
            await page.evaluate("y => scrollTo({ top: y, behavior: 'instant' })", place[1] - 100)
            await page.wait_for_timeout(200)
    start = time.monotonic()
    while True:
        found = await call(page, "examine", what)
        if found is None or (clip := _clip(found["place"])) is None:
            return None
        size, state, waited = (clip["width"], clip["height"]), found["state"], time.monotonic() - start
        patience = {"ready": 0, "waiting a little": A_LITTLE, "waiting for others": LOADED_WITHIN}
        if waited >= patience.get(state, float("inf")):
            break
        # One that has failed can be tried again by the page itself.
        if waited > (A_LITTLE if state == "failed" else LOADED_WITHIN):
            return Shot(None, size, "not_loaded")
        await page.wait_for_timeout(100)
    try:
        if target.shot == "image":
            alone = await _alone(page, what)
            return Shot(*alone) if alone else Shot(None, size, "not_loaded")
        return Shot(await _photograph(page, clip), size, covered=tuple(found["covered"]))
    except Unusable:
        return Shot(None, size, "not_loaded")


async def _alone(page: Page, what: dict) -> tuple[bytes, tuple[int, int]] | None:
    """The image itself, whatever its size and what lies on it. And how large it is here."""
    shown = await call(page, "showAlone", what)
    try:
        if shown != "loading":
            clip = _clip(shown)
        else:
            start = time.monotonic()
            while (state := await call(page, "aloneState", what)) == "waiting":
                if time.monotonic() - start > LOADED_WITHIN:
                    break
                await page.wait_for_timeout(50)
            clip = None if isinstance(state, str) else _clip((0, 0, *state))
        if clip is None:
            return None
        image = await _photograph(page, clip)
        if await asyncio.to_thread(is_blank, image):
            await call(page, "darken")  # something white can only be seen on something dark
            image = await _photograph(page, clip)
        return image, (clip["width"], clip["height"])
    finally:
        await call(page, "endAlone")


def _clip(box: "Box") -> dict[str, int] | None:
    """What of it can be photographed."""
    left, top = max(0, box[0]), max(0, box[1])
    width, height = min(WIDTH, box[0] + box[2]) - left, min(TALLEST, box[1] + box[3] - top)
    return {"x": left, "y": top, "width": width, "height": height} if width > 0 and height > 0 else None


async def _photograph(page: Page, clip: dict[str, int]) -> bytes:
    how = {"type": "jpeg", "quality": 90, "animations": "disabled", "timeout": 12_000}
    image = await page.screenshot(**how, full_page=True, clip=clip)
    await asyncio.to_thread(check, image, (clip["width"], clip["height"]))
    return image
