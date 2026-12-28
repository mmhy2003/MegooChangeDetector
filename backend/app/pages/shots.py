"""How parts of a page look. What that means is decided elsewhere."""

import asyncio
import time
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from playwright.async_api import Page

from app.pages.loading import HEIGHT, WIDTH, runs_scripts
from app.pages.script import call
from app.pictures.compare import ALIKE, LEVELS, Unusable, calm, check, compare, is_another, is_blank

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
    # What lies in front of it and isn't part of it: its name, and at how many of 25 places
    covered: tuple[tuple[str, int], ...] = ()
    missing: tuple[str, ...] = ()  # images in it that aren't there, if they could make a difference


COVERS_MORE = 5  # places. Less can be a matter of a pixel


def has_more_covers(now: Mapping[str, int], before: Mapping[str, int]) -> bool:
    """Whether there's a new one, or one that covers a lot more. Many popups have no name to know them by."""
    return any(name not in before or places > before[name] + COVERS_MORE for name, places in now.items())


def alike(kind: Kind, one: Shot, other: Shot, most: float = ALIKE) -> bool:
    """`most`: how much of it may differ, see calm()."""
    if one.image is None or other.image is None:
        return one.trouble == other.trouble
    if one.missing != other.missing or dict(one.covered).keys() != dict(other.covered).keys():
        return False
    if kind == "image":
        return not is_another(one.image, other.image)
    return compare(one.image, other.image).share < most


@dataclass(eq=False)
class _Part:
    place: int  # in the list of targets
    target: "Target"
    shot: Shot | None = None
    times: int = 1  # that it has looked the same in a row
    is_known: bool = False  # it looks as it did the last time

    @property
    def has_look(self) -> bool:
        return self.shot is not None and self.shot.trouble is None

    def is_calm(self, is_last: bool) -> bool:
        if self.target.patient:
            return is_last and self.times >= 2
        return self.times >= (3 if self.target.first else 2)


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

    async def look(part: _Part, since: float) -> None:
        before, part.shot = part.shot, await _look(page, part.target, since)
        if before and part.has_look:
            how = (part.target.shot, before, part.shot, calm(part.target.level))
            part.times = part.times + 1 if await asyncio.to_thread(alike, *how) else 1

    await _bring_into_view(page, [part.target for part in parts])
    waiting = parts
    for i, wait in enumerate((0, *WAITS)):
        await page.wait_for_timeout(wait * 1000)
        await tidy()
        since = time.monotonic()  # all of them wait for their images together
        for part in waiting:
            await look(part, since)
            if part.has_look:
                part.is_known = await asyncio.to_thread(same, part.place, part.shot)
        waiting = [part for part in waiting if part.has_look and not part.is_known]
        settled = [part for part in waiting if part.is_calm(is_last=i == len(WAITS))]
        for quick in QUICK_WAITS if settled else ():
            await page.wait_for_timeout(quick * 1000)
            for part in settled:
                await look(part, time.monotonic())
            settled = [part for part in settled if part.has_look and part.times > 1]
        waiting = [part for part in waiting if part.has_look and part not in settled]
        if not waiting:
            break
    for part in waiting:
        part.shot = Shot(None, part.shot.size, "moves")
    shots: list[Shot | None] = [None] * len(targets)
    for part in parts:
        shots[part.place] = part.shot
    return shots


async def _bring_into_view(page: Page, targets: Sequence["Target"]) -> None:
    """Many images are only loaded when someone scrolls to them."""
    # What's above a box has to be complete, or the box would be about something else than the user has seen.
    # The page can even be too short for it until then.
    if boxes := [target.box for target in targets if target.box]:
        await scroll_through(page, 0, max(box[1] + box[3] for box in boxes))
    for target in targets:
        if target.box or (place := await call(page, "placeOf", _asked(page, target))) is None:
            continue
        if place[1] + place[3] > page.viewport_size["height"]:
            await page.evaluate("y => scrollTo({ top: y, behavior: 'instant' })", place[1] - 100)
            await page.wait_for_timeout(200)


async def scroll_through(page: Page, top: int, bottom: int) -> None:
    """For what is only loaded when it comes into view."""
    start, y = time.monotonic(), top
    while y < min(bottom, await page_height(page)) and time.monotonic() - start < LONGEST_SCROLLING:
        await page.evaluate("y => scrollTo({ top: y, behavior: 'instant' })", y)
        await page.wait_for_timeout(100)
        y += HEIGHT


async def page_height(page: Page) -> int:
    return await page.evaluate("Math.max(document.documentElement.scrollHeight, innerHeight)")


def _asked(page: Page, target: "Target") -> dict:
    """What page.js needs to know about it."""
    return {
        "selector": target.selector,
        "exact": target.exact,
        "box": target.box,
        "shot": target.shot,
        "least": LEVELS[target.level or "clearly"],
        "tallest": TALLEST,
        "scripts": runs_scripts(page),
    }


# How long to wait for images, by what page.js says about them. Then it goes on without them, or gives up.
_GOES_ON = {"ready": 0, "waiting a little": A_LITTLE, "waiting for some": LOADED_WITHIN}
_GIVES_UP = {"failed": A_LITTLE, "waiting": LOADED_WITHIN, "no picture": LOADED_WITHIN}


async def _look(page: Page, target: "Target", since: float) -> Shot | None:
    """`since`: when it has begun to wait for images."""
    asked = _asked(page, target)
    while True:
        found = await call(page, "examine", asked)
        if found is None or (clip := _clip(found["place"])) is None:
            return None
        size, state, waited = (clip["width"], clip["height"]), found["state"], time.monotonic() - since
        if state in _GOES_ON and waited >= _GOES_ON[state]:
            break
        if state in _GIVES_UP and waited >= _GIVES_UP[state]:
            return None if state == "no picture" else Shot(None, size, "not_loaded")
        await page.wait_for_timeout(100)
    try:
        if target.shot == "image":
            alone = await _alone(page, asked)
            return Shot(*alone) if alone else Shot(None, size, "not_loaded")
        covered = tuple((name, places) for name, places in found["covered"])
        return Shot(await _photograph(page, clip), size, covered=covered, missing=tuple(found["missing"]))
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
