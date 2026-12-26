import re
import time
import unicodedata
from collections.abc import Sequence
from dataclasses import asdict, dataclass, replace

from playwright.async_api import Page
from playwright.async_api import TimeoutError as PlaywrightTimeout

from app.pages.loading import HEIGHT, WIDTH
from app.pages.script import call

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
class Target:
    """What to read. None is the whole page."""

    selector: str | None
    # Something that was picked. If the selector fits a second element, the page has changed, and
    # it's better to say so than to read the wrong one. Without it, the first visible match counts.
    exact: bool = False


@dataclass(frozen=True)
class Reading:
    text: str | None  # None: it isn't on the page. "": it is, but there's nothing to see
    box: Box | None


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
    known: Sequence[str | None] | None = None,
) -> Snapshot:
    """Reads parts of the page, once it has finished changing.

    `known` are the texts from last time. Anything else is only believed when it's still the same a
    few seconds later: some pages show "Loading…" for a while, with nothing to tell that more will come.
    """
    targets = [t if isinstance(t, Target) else Target(t) for t in targets]
    found = await (_when_ready(page, targets) if wait else _look(page, targets))
    readings, shortened = _understand(found)
    if wait and known is not None and [r.text for r in readings] != list(known):
        for _ in range(MOST_CONFIRMATIONS):
            await page.wait_for_timeout(CONFIRM_AFTER * 1000)
            before = readings
            readings, shortened = _understand(await _look(page, targets))
            if [r.text for r in readings] == [r.text for r in before]:
                break
    image, size, top = None, None, 0
    if picture:
        image, size, top, readings = await _take_picture(page, targets, readings)
    return Snapshot(readings, normal(await page.title()), image, size, top, shortened)


def _understand(found: list[dict | None]) -> tuple[list[Reading], bool]:
    readings, shortened = [], False
    for part in found:
        if part is None:
            readings.append(Reading(None, None))
            continue
        text = normal(part["text"])
        shortened |= part["long"] or len(text) > LONGEST_TEXT
        readings.append(Reading(text[:LONGEST_TEXT], tuple(part["box"])))
    return readings, shortened


async def _look(page: Page, targets: list[Target]) -> list[dict | None]:
    return await call(page, "read", {"targets": [asdict(t) for t in targets], "longest": LONGEST_TEXT})


async def _when_ready(page: Page, targets: list[Target]) -> list[dict | None]:
    start = time.monotonic()
    try:
        # A text such as "Loading…" holds still as well, so first wait until nothing is on its way.
        await page.wait_for_load_state("networkidle", timeout=QUIET_WITHIN * 1000)
    except PlaywrightTimeout:
        pass  # some pages never stop
    found, steady_since = await _look(page, targets), time.monotonic()
    while time.monotonic() - start < READY_WITHIN:
        complete = all(part is not None and part["text"].strip() for part in found)
        if time.monotonic() - steady_since >= (STEADY_FOR if complete else STEADY_FOR_WHEN_INCOMPLETE):
            break
        await page.wait_for_timeout(250)
        before, found = found, await _look(page, targets)
        if [p and p["text"] for p in found] != [p and p["text"] for p in before]:
            steady_since = time.monotonic()
    return found


async def _take_picture(
    page: Page, targets: list[Target], readings: list[Reading]
) -> tuple[bytes, tuple[int, int], int, list[Reading]]:
    """A picture of the areas and what's around them. Of the whole page if none was found.

    The window is made as tall as the picture. Asking the browser for what's outside of its window
    is easier, but hangs on long pages with many images. The page can look different in a taller
    window, so where everything is has to be measured again.
    """
    top, bottom = _part_to_show(readings, await _height(page))
    if bottom - top > HEIGHT:
        await page.set_viewport_size({"width": WIDTH, "height": bottom - top})
        await page.wait_for_timeout(300)
        found = await _look(page, targets)
        readings = [
            replace(r, box=tuple(f["box"]) if f else None) for r, f in zip(readings, found, strict=True)
        ]
        top, bottom = _part_to_show(readings, await _height(page))
    # The end of the page can't be scrolled to the top of the window.
    scrolled = await page.evaluate("y => { scrollTo({ top: y, behavior: 'instant' }); return scrollY }", top)
    window = page.viewport_size["height"]
    height = max(1, min(bottom - top, window - round(top - scrolled)))
    await page.wait_for_timeout(300)  # for images that load when they come into view
    clip = {"x": 0, "y": top - scrolled, "width": WIDTH, "height": height}
    image = await page.screenshot(type="jpeg", quality=75, clip=clip, animations="disabled", timeout=15_000)
    return image, (WIDTH, height), top, readings


async def _height(page: Page) -> int:
    return await page.evaluate("Math.max(document.documentElement.scrollHeight, innerHeight)")


def _part_to_show(readings: list[Reading], page_height: int) -> tuple[int, int]:
    boxes = [r.box for r in readings if r.box and r.box[3] > 0]
    top = max(0, min((y for _, y, _, _ in boxes), default=0) - AROUND)
    bottom = min(page_height, max((y + h for _, y, _, h in boxes), default=page_height) + AROUND)
    return top, max(top + 1, min(bottom, top + TALLEST_PICTURE))
