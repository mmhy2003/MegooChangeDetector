"""Tells whether a page is seen by someone who is signed in.

When a session is saved, its test page is opened with and without the session. The lines that only one of
them shows tell the two apart later. That works in any language, and for sites that show everyone
something at the same address.
"""

import asyncio
import json
import time
from collections.abc import Collection
from dataclasses import asdict, dataclass
from enum import StrEnum
from typing import Self
from urllib.parse import urlsplit

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Page
from playwright.async_api import TimeoutError as PlaywrightTimeout

from app.pages.loading import LIMIT, PageError, go
from app.pages.reading import normal

LONGEST_LINE = 60  # characters. Longer ones are rarely part of the menu
MOST_MARKS = 50
QUIET_WITHIN = 10  # seconds
WITHIN = 15
STEADY_FOR = 1
STEADY_FOR_WHEN_SIGNED_OUT = 4  # some pages say "Log in" until they've found out who you are


@dataclass(frozen=True)
class Seen:
    status: int
    url: str  # where it ended
    lines: tuple[str, ...]


@dataclass(frozen=True)
class Marks:
    inside: list[str]  # lines that are only there when signed in
    outside: list[str]  # and when not
    outside_url: str | None  # where strangers end, if that's somewhere else
    outside_status: int

    def __repr__(self) -> str:
        return "Marks(…)"  # they can contain names

    def to_json(self) -> str:
        return json.dumps(asdict(self))

    @classmethod
    def from_json(cls, text: str) -> Self:
        return cls(**json.loads(text))


class Verdict(StrEnum):
    SIGNED_IN = "signed_in"
    SIGNED_OUT = "signed_out"
    UNCLEAR = "unclear"


def compare(inside: Seen, outside: Seen, live: Collection[str] | None = None) -> Marks | None:
    """The marks of a test page, or None if strangers see the same.

    `live` are the lines the user sees at this moment. What isn't there as well changes by itself.
    """
    strangers, known = set(outside.lines), set(inside.lines)
    mine = [line for line in _short(inside.lines) if line not in strangers and (live is None or line in live)]
    if not mine:
        return None
    theirs = [line for line in _short(outside.lines) if line not in known]
    elsewhere = None if same_page(inside.url, outside.url) else outside.url
    return Marks(mine[:MOST_MARKS], theirs[:MOST_MARKS], elsewhere, outside.status)


def judge(seen: Seen, test_url: str, sign_in_url: str, marks: Marks) -> Verdict:
    if seen.status == 401 or (seen.status >= 400 and seen.status == marks.outside_status):
        return Verdict.SIGNED_OUT
    for elsewhere in (sign_in_url, marks.outside_url):
        if elsewhere and same_page(seen.url, elsewhere) and not same_page(test_url, elsewhere):
            return Verdict.SIGNED_OUT
    lines = set(seen.lines)
    inside, outside = _share(marks.inside, lines), _share(marks.outside, lines)
    if inside == outside:
        return Verdict.UNCLEAR
    return Verdict.SIGNED_IN if inside > outside else Verdict.SIGNED_OUT


def same_page(a: str, b: str) -> bool:
    """The same address, apart from what comes after "?" or "#"."""

    def page(url: str) -> tuple:
        parts = urlsplit(url)
        return parts.scheme, parts.netloc, parts.path.rstrip("/")

    return page(a) == page(b)


def _short(lines: Collection[str]) -> list[str]:
    return [line for line in dict.fromkeys(lines) if len(line) <= LONGEST_LINE]


def _share(marks: list[str], lines: set[str]) -> float:
    return sum(mark in lines for mark in marks) / len(marks) if marks else 0


# With a browser


async def look(page: Page, url: str) -> Seen:
    """Opens the page, and reads it once it has stopped changing. Errors count as something to see."""
    try:
        await go(page, url, LIMIT)
    except PageError as error:
        if error.detail.isdigit():
            return Seen(int(error.detail), page.url, ())
        raise
    await _quiet(page)
    lines, since, start = await lines_of(page), time.monotonic(), time.monotonic()
    while time.monotonic() - since < STEADY_FOR_WHEN_SIGNED_OUT and time.monotonic() - start < WITHIN:
        await asyncio.sleep(0.25)
        before, lines = lines, await lines_of(page)
        if lines != before:
            since = time.monotonic()
    return Seen(200, page.url, lines)


async def check(page: Page, test_url: str, sign_in_url: str, marks: Marks, within: float = WITHIN) -> Verdict:
    """Opens the test page and judges it. Raises PageError if the site has another problem."""
    try:
        await go(page, test_url, LIMIT)
    except PageError as error:
        if error.detail.isdigit():
            verdict = judge(Seen(int(error.detail), page.url, ()), test_url, sign_in_url, marks)
            if verdict == Verdict.SIGNED_OUT:
                return verdict
        raise
    return await wait_for_verdict(page, test_url, sign_in_url, marks, within)


async def wait_for_verdict(
    page: Page, test_url: str, sign_in_url: str, marks: Marks, within: float = WITHIN
) -> Verdict:
    """Judges the page that's open, once the verdict holds."""
    start = time.monotonic()
    verdict, since = None, start
    while time.monotonic() - start < within:
        seen = Seen(200, page.url, await lines_of(page))
        before, verdict = verdict, judge(seen, test_url, sign_in_url, marks)
        if verdict != before:
            since = time.monotonic()
        steady = time.monotonic() - since
        if verdict == Verdict.SIGNED_IN and steady >= STEADY_FOR:
            return verdict
        if verdict == Verdict.SIGNED_OUT and steady >= STEADY_FOR_WHEN_SIGNED_OUT:
            return verdict
        await asyncio.sleep(0.25)
    return Verdict.UNCLEAR  # it never held still


async def lines_of(page: Page) -> tuple[str, ...]:
    try:
        text = await page.evaluate("document.body?.innerText ?? ''")
    except PlaywrightError:
        return ()  # the page is moving on
    return tuple(normal(text[:200_000]).splitlines())


async def _quiet(page: Page) -> None:
    try:
        await page.wait_for_load_state("networkidle", timeout=QUIET_WITHIN * 1000)
    except PlaywrightTimeout:
        pass  # some pages never stop
