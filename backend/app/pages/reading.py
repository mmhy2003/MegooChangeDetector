import re
import time
import unicodedata
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import asdict, dataclass, replace
from typing import Literal

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Page
from playwright.async_api import TimeoutError as PlaywrightTimeout

from app.pages.loading import HEIGHT, WIDTH
from app.pages.script import call
from app.pages.shots import Shot, page_height, scroll_through, take
from app.pages.step import Hide
from app.pictures.compare import Level

LONGEST_TEXT = 200_000  # characters
READY_WITHIN = 15  # seconds
QUIET_WITHIN = 10
STEADY_FOR = 1
STEADY_FOR_WHEN_INCOMPLETE = 4  # something is missing or empty, so give it more time to appear
CONFIRM_AFTER = 4  # seconds until a new text is read once more
MOST_CONFIRMATIONS = 3
AROUND = 200  # pixels above and below the areas in a picture
TALLEST_PICTURE = 4000

Box = tuple[int, int, int, int]  # x, y, width, height on the whole page


@dataclass(frozen=True)
class Lost:
    """What was there. If it can't be found any more, this tells whether it's gone or only somewhere else."""

    tag: str
    text: str
    pictures: tuple[str, ...]
    around: tuple[str, ...]  # selectors of what was around it
    label: str = ""  # what a picture or an icon says about itself
    item: dict | None = None  # the entry of a list that it's in, see page.js


@dataclass(frozen=True)
class Target:
    """What to read. None is the whole page."""

    selector: str | None
    # Something that was picked. If the selector fits a second element, the page has changed, and
    # it's better to say so than to read the wrong one. Without it, the first visible match counts.
    exact: bool = False
    # Pictures count too, and whether there's anything to see. Not for all, because a banner that keeps
    # changing its picture would hold up reading.
    look: bool = False
    track: bool = False  # someone wants to know when it's gone
    lost: Lost | None = None  # what it was the last time
    box: Box | None = None  # drawn on the page, instead of a selector
    # Only how it looks matters: what can be seen there, or its image by itself.
    shot: Literal["seen", "image"] | None = None
    first: bool = False  # there's nothing to compare that with yet
    level: Level | None = None  # how different it has to look to be news
    patient: bool = False  # it did look different a moment ago, so wait for whatever may still come


@dataclass(frozen=True)
class Entry:
    """One of a list in an API's answer."""

    mark: str  # what it's known by
    text: str


@dataclass(frozen=True)
class Reading:
    text: str | None  # None: it isn't on the page. "": it is, but there's nothing to see
    box: Box | None
    # Only with Target.look:
    seen: bool = True  # there's something to see, such as a text or a picture
    pictures: tuple[str, ...] = ()  # what they're known by, see page.js
    # Only with Target.track:
    unsure: bool = False  # it isn't where it was, but it could be somewhere else
    lost: Lost | None = None
    # Only with Target.shot:
    shot: Shot | None = None
    # Only from an API:
    entries: tuple[Entry, ...] | None = None  # of a list
    file: str | None = None  # what stays the same of its address, see fetching/media.py
    missing_as: str = "area_missing"  # which problem it is if it isn't there


@dataclass(frozen=True)
class Snapshot:
    readings: list[Reading]
    title: str
    picture: bytes | None
    picture_size: tuple[int, int] | None
    picture_top: int  # where on the page the picture starts
    shortened: bool  # a text was longer than LONGEST_TEXT


# Characters that only steer how text is shown.
# Characters that can't be saved.
_UNUSABLE = re.compile("[\x00\ud800-\udfff]")
_INVISIBLE = dict.fromkeys(map(ord, "\u200b\u200e\u200f\u2060\ufeff\u00ad\u202a\u202b\u202c\u202d\u202e"))


def normal(text: str) -> str:
    """The text without differences that nobody can see."""
    text = unicodedata.normalize("NFC", _UNUSABLE.sub("", text)).translate(_INVISIBLE)
    lines = (re.sub(r"\s+", " ", line).strip() for line in text.splitlines())
    return "\n".join(line for line in lines if line)


async def read(
    page: Page,
    targets: Sequence[Target | str | None],
    *,
    picture: bool,
    wait: bool = True,
    same: Callable[[Sequence[Reading]], bool] | None = None,
    hide: Sequence[Hide] = (),
    late: Callable[[], Awaitable[bool]] | None = None,
    same_shot: Callable[[int, Shot], bool] = lambda i, shot: False,
) -> Snapshot:
    """Reads parts of the page, once it has finished changing.

    `same` says whether that's what was there the last time. Anything else is only believed when it hasn't
    changed a few seconds later: some pages show "Loading…" for a while, with nothing to tell that more
    will come. `late` closes popups that have come meanwhile, and says whether there was one.
    `same_shot` is like `same`, for how the target at that place looks.
    """
    targets = [t if isinstance(t, Target) else Target(t) for t in targets]
    found = await (_when_ready(page, targets, hide) if wait else _look(page, targets, hide))
    if late and await late():
        found = await (_when_ready(page, targets, hide) if wait else _look(page, targets, hide))
    readings, shortened = _understand(found)
    if wait and same is not None and not same(readings):
        for _ in range(MOST_CONFIRMATIONS):
            await page.wait_for_timeout(CONFIRM_AFTER * 1000)
            before = readings
            readings, shortened = _understand(await _look(page, targets, hide))
            if [_what(r) for r in readings] == [_what(r) for r in before]:
                break
    if any(target.shot for target in targets):
        # After the texts, because it scrolls, and that can load more of the page.
        async def tidy() -> None:
            if late:
                await late()
            elif hide:
                await _look(page, targets, hide)

        # Whether a box fits is only certain once the whole page has been loaded.
        wanted = [
            t if r.box or t.box else replace(t, shot=None) for t, r in zip(targets, readings, strict=True)
        ]
        shots = await take(page, wanted, same_shot, tidy)
        for i, (target, shot) in enumerate(zip(targets, shots, strict=True)):
            if target.box:
                there = ("", target.box) if shot else (None, None)
                readings[i] = replace(readings[i], text=there[0], box=there[1])
            readings[i] = replace(readings[i], shot=shot)
    image, size, top = None, None, 0
    if picture:
        image, size, top, readings = await _take_picture(page, targets, readings, hide)
    return Snapshot(readings, normal(await page.title()), image, size, top, shortened)


def _what(reading: Reading) -> tuple:
    return reading.text, reading.seen, reading.pictures, reading.unsure


def _understand(found: list[dict]) -> tuple[list[Reading], bool]:
    readings, shortened = [], False
    for part in found:
        if part["box"] is None:
            readings.append(Reading(None, None, seen=False, unsure=part["unsure"]))
            continue
        text = normal(part["text"])
        shortened |= part["long"] or len(text) > LONGEST_TEXT
        lost = part["lost"]
        if lost:
            lost = Lost(**lost | {name: tuple(lost[name]) for name in ("pictures", "around")})
        pictures = tuple(normal(name) for name in part["pictures"])
        readings.append(
            Reading(text[:LONGEST_TEXT], tuple(part["box"]), part["seen"], pictures, lost=lost or None)
        )
    return readings, shortened


async def _look(page: Page, targets: list[Target], hide: Sequence[Hide]) -> list[dict]:
    hidden = [part.model_dump() for part in hide]  # each time, because some come late
    what = {"targets": [asdict(t) for t in targets], "longest": LONGEST_TEXT, "hidden": hidden}
    return await call(page, "read", what)


async def _when_ready(page: Page, targets: list[Target], hide: Sequence[Hide]) -> list[dict]:
    start = time.monotonic()
    try:
        # A text such as "Loading…" holds still as well, so first wait until nothing is on its way.
        await page.wait_for_load_state("networkidle", timeout=QUIET_WITHIN * 1000)
    except PlaywrightTimeout:
        pass  # some pages never stop
    found, steady_since = await _look(page, targets, hide), time.monotonic()
    while time.monotonic() - start < READY_WITHIN:
        complete = all(
            part["box"] and (target.shot or part["text"].strip() or part["pictures"])
            for target, part in zip(targets, found, strict=True)
        )
        if time.monotonic() - steady_since >= (STEADY_FOR if complete else STEADY_FOR_WHEN_INCOMPLETE):
            break
        await page.wait_for_timeout(250)
        before, found = found, await _look(page, targets, hide)
        if [_seen(p) for p in found] != [_seen(p) for p in before]:
            steady_since = time.monotonic()
    return found


def _seen(part: dict) -> tuple | None:
    return part["box"] and (part["text"], part["seen"], part["pictures"])


async def photograph(page: Page, tallest: int, *, scroll: bool = True) -> tuple[bytes, tuple[int, int]]:
    """A picture of the page from its top, in the layout that it has in a window of the usual size.

    `scroll`: goes through the page first, because many images are only loaded when they come into view.
    """
    if scroll:
        await scroll_through(page, 0, tallest)
    await _to_the_top(page)
    height = min(tallest, await page_height(page))
    how = {"type": "jpeg", "quality": 75, "animations": "disabled"}
    clip = {"x": 0, "y": 0, "width": WIDTH, "height": height}
    try:
        image = await page.screenshot(**how, full_page=True, clip=clip, timeout=12_000)
        return image, (WIDTH, height)
    except PlaywrightError:
        if page.is_closed():
            raise
    # The other way: a taller window. The page can look different in it.
    clip["height"] = height = min(height, TALLEST_PICTURE)
    await page.set_viewport_size({"width": WIDTH, "height": max(height, HEIGHT)})
    await page.wait_for_timeout(300)
    return await page.screenshot(**how, clip=clip, timeout=15_000), (WIDTH, height)


async def _to_the_top(page: Page) -> None:
    await page.evaluate("scrollTo({ top: 0, behavior: 'instant' })")
    await page.wait_for_timeout(300)


async def _take_picture(
    page: Page, targets: list[Target], readings: list[Reading], hide: Sequence[Hide]
) -> tuple[bytes, tuple[int, int], int, list[Reading]]:
    """A picture of the areas and what's around them. Of the whole page if none was found."""
    top, bottom = _part_to_show(readings, await page_height(page))
    if bottom > HEIGHT:
        await scroll_through(page, top, bottom)  # for images that load when they come into view
        await _to_the_top(page)
        readings = await _measured(page, targets, readings, hide)
        top, bottom = _part_to_show(readings, await page_height(page))
    how = {"type": "jpeg", "quality": 75, "animations": "disabled"}
    clip = {"x": 0, "y": top, "width": WIDTH, "height": bottom - top}
    try:
        image = await page.screenshot(**how, full_page=True, clip=clip, timeout=12_000)
        return image, (WIDTH, bottom - top), top, readings
    except PlaywrightError:
        if page.is_closed():
            raise
    # The other way: a window as tall as the picture. The page can look different in it.
    await page.set_viewport_size({"width": WIDTH, "height": max(HEIGHT, bottom - top)})
    await page.wait_for_timeout(300)
    readings = await _measured(page, targets, readings, hide)
    top, bottom = _part_to_show(readings, await page_height(page))
    # The end of the page can't be scrolled to the top of the window.
    scrolled = await page.evaluate("y => { scrollTo({ top: y, behavior: 'instant' }); return scrollY }", top)
    window = page.viewport_size["height"]
    height = max(1, min(bottom - top, window - round(top - scrolled)))
    await page.wait_for_timeout(300)
    clip = {"x": 0, "y": top - scrolled, "width": WIDTH, "height": height}
    return await page.screenshot(**how, clip=clip, timeout=15_000), (WIDTH, height), top, readings


async def _measured(
    page: Page, targets: list[Target], readings: list[Reading], hide: Sequence[Hide]
) -> list[Reading]:
    """The same readings, with where everything is now."""
    found = await _look(page, targets, hide)
    return [replace(r, box=f["box"] and tuple(f["box"])) for r, f in zip(readings, found, strict=True)]


def _part_to_show(readings: list[Reading], page_height: int) -> tuple[int, int]:
    boxes = [r.box for r in readings if r.box and r.box[3] > 0]
    top = max(0, min((y for _, y, _, _ in boxes), default=0) - AROUND)
    bottom = min(page_height, max((y + h for _, y, _, h in boxes), default=page_height) + AROUND)
    return top, max(top + 1, min(bottom, top + TALLEST_PICTURE))
