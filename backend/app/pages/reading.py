import re
import time
import unicodedata
from dataclasses import dataclass

from playwright.async_api import Page
from playwright.async_api import TimeoutError as PlaywrightTimeout

from app.pages.loading import WIDTH
from app.pages.script import call

LONGEST_TEXT = 200_000  # characters
READY_WITHIN = 15  # seconds
QUIET_WITHIN = 10
STEADY_FOR = 1
STEADY_FOR_WHEN_INCOMPLETE = 4  # something is missing or empty, so give it more time to appear
AROUND = 200  # pixels above and below the areas in a picture
TALLEST_PICTURE = 4000

Box = tuple[int, int, int, int]  # x, y, width, height on the whole page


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
    shortened: bool


# Characters that only steer how text is shown.
_INVISIBLE = dict.fromkeys(map(ord, "\u200b\u200e\u200f\u2060\ufeff\u00ad\u202a\u202b\u202c\u202d\u202e"))


def normal(text: str) -> str:
    """The text without differences that nobody can see."""
    text = unicodedata.normalize("NFC", text).translate(_INVISIBLE)
    lines = (re.sub(r"\s+", " ", line).strip() for line in text.splitlines())
    return "\n".join(line for line in lines if line)


async def read(page: Page, selectors: list[str | None], *, picture: bool, wait: bool = True) -> Snapshot:
    """Reads parts of the page, once it has finished changing. None is the whole page."""
    found = await (_when_ready(page, selectors) if wait else _look(page, selectors))
    readings, shortened = [], False
    for part in found:
        if part is None:
            readings.append(Reading(None, None))
            continue
        text = normal(part["text"])
        shortened |= part["long"] or len(text) > LONGEST_TEXT
        readings.append(Reading(text[:LONGEST_TEXT], tuple(part["box"])))
    image, size, top = await _take_picture(page, readings) if picture else (None, None, 0)
    return Snapshot(readings, await page.title(), image, size, top, shortened)


async def _look(page: Page, selectors: list[str | None]) -> list[dict | None]:
    return await call(page, "read", {"selectors": selectors, "longest": LONGEST_TEXT})


async def _when_ready(page: Page, selectors: list[str | None]) -> list[dict | None]:
    start = time.monotonic()
    try:
        # A text such as "Loading…" holds still as well, so first wait until nothing is on its way.
        await page.wait_for_load_state("networkidle", timeout=QUIET_WITHIN * 1000)
    except PlaywrightTimeout:
        pass  # some pages never stop
    found, steady_since = await _look(page, selectors), time.monotonic()
    while time.monotonic() - start < READY_WITHIN:
        complete = all(part is not None and part["text"].strip() for part in found)
        if time.monotonic() - steady_since >= (STEADY_FOR if complete else STEADY_FOR_WHEN_INCOMPLETE):
            break
        await page.wait_for_timeout(250)
        before, found = found, await _look(page, selectors)
        if [p and p["text"] for p in found] != [p and p["text"] for p in before]:
            steady_since = time.monotonic()
    return found


async def _take_picture(page: Page, readings: list[Reading]) -> tuple[bytes, tuple[int, int], int]:
    """A picture of the areas and what's around them. Of the whole page if none was found."""
    height = await page.evaluate("Math.max(document.documentElement.scrollHeight, innerHeight)")
    boxes = [r.box for r in readings if r.box and r.box[3] > 0]
    top = max(0, min((y for _, y, _, _ in boxes), default=0) - AROUND)
    bottom = min(height, max((y + h for _, y, _, h in boxes), default=height) + AROUND)
    size = (WIDTH, max(1, min(bottom - top, TALLEST_PICTURE)))
    clip = {"x": 0, "y": top, "width": size[0], "height": size[1]}
    image = await page.screenshot(type="jpeg", quality=75, full_page=True, clip=clip, animations="disabled")
    return image, size, top
