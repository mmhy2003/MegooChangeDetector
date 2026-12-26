"""Gets through Cloudflare's check where the site lets us, and remembers how.

Every page is first loaded as always. FlareSolverr is only asked when the site wants a check.
"""

import asyncio
import json
from collections.abc import AsyncIterator, Callable
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from urllib.parse import urlsplit

from playwright.async_api import Browser, Page
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.clock import Clock
from app.cloudflare.models import Clearance
from app.cloudflare.solver import IDENTITY, LONGEST, TITLE, WAIT, NotSolved, Solved, Solver
from app.pages.loading import LIMIT, PageError, Pass, open_page
from app.vault import VaultError, seal, unseal

CLEARANCE_COOKIES = ("cf_clearance", "__cf_bm")
TRY_COOKIES_AGAIN_AFTER = timedelta(days=7)
LONGEST_PAUSE = 24  # hours
EXTRA_TIME = WAIT + LONGEST  # seconds that a visit gets when it needs FlareSolverr

MoreTime = Callable[[float], None]


@dataclass(frozen=True)
class _Known:
    way: str | None = None
    cookies: list[dict] | None = None
    solved_at: datetime | None = None
    only_page_until: datetime | None = None
    leave_alone_until: datetime | None = None


class Doors:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], solver: Solver, clock: Clock):
        self._sessions = sessions
        self._solver = solver
        self._clock = clock
        self._asking: dict[str, asyncio.Lock] = {}  # for each host, so that ten visits ask once

    @asynccontextmanager
    async def open(
        self,
        browser: Browser,
        url: str,
        *,
        quickly: bool = False,
        limit: float = LIMIT,
        more_time: MoreTime = lambda _: None,
    ) -> AsyncIterator[Page]:
        """Like open_page. `more_time` is called with the seconds that FlareSolverr can need."""
        async with AsyncExitStack() as stack:

            async def enter(with_: Pass | None) -> Page:
                return await stack.enter_async_context(open_page(browser, url, quickly, limit, with_))

            yield await self.through(url, enter, quickly=quickly, more_time=more_time)

    async def through[Entered](
        self,
        url: str,
        enter: Callable[[Pass | None], "asyncio.Future[Entered]"],
        *,
        quickly: bool = False,
        more_time: MoreTime = lambda _: None,
        cookies: Callable[[], list[dict]] = list,
    ) -> Entered:
        """Calls `enter` with one pass after the other, until the site lets it in.

        `enter` raises PageError("cloudflare") if it doesn't. `cookies` are those that FlareSolverr needs.
        """
        host = urlsplit(url).netloc
        known = await self._known(host)
        try:
            entered = await enter(_pass(known))
        except PageError as error:
            if error.code != "cloudflare" or quickly:
                raise
        else:
            if known and not known.cookies:
                await self._forget(host)  # it has stopped asking
            return entered

        more_time(EXTRA_TIME)
        async with self._asking.setdefault(host, asyncio.Lock()):
            newer = await self._known(host)
            if newer and newer.cookies and (known is None or newer.solved_at != known.solved_at):
                # Another visit has asked while this one was waiting.
                try:
                    return await enter(_pass(newer))
                except PageError as error:
                    if error.code != "cloudflare":
                        raise
            if newer and newer.leave_alone_until and self._clock() < newer.leave_alone_until:
                raise PageError("cloudflare_blocked")
            solved = await self._ask(host, url, cookies())
            if not (newer and newer.only_page_until and self._clock() < newer.only_page_until):
                try:
                    entered = await enter(Pass(IDENTITY, _clearance_of(solved)))
                except PageError as error:
                    if error.code != "cloudflare":
                        raise
                else:
                    await self._remember(host, "cookies", _clearance_of(solved))
                    return entered
            entered = await enter(Pass(IDENTITY, _clearance_of(solved), solved.html, solved.url))
            await self._remember(host, "page", None)
            return entered

    async def _ask(self, host: str, url: str, cookies: list[dict]) -> Solved:
        try:
            solved = await self._solver.solve(url, cookies)
        except NotSolved as error:
            if error.reason == "off":
                raise PageError("cloudflare") from None
            if error.reason != "blocked":
                raise PageError("cloudflare_helper") from None
            solved = None
        if solved is None or f"<title>{TITLE}</title>" in solved.html:
            await self._blocked(host)
            raise PageError("cloudflare_blocked")
        return solved

    # What is known about a site

    async def _known(self, host: str) -> _Known | None:
        async with self._sessions() as db:
            row = await db.get(Clearance, host)
        if row is None:
            return None
        cookies = None
        if row.way == "cookies" and row.cookies:
            try:
                cookies = json.loads(unseal(row.cookies))
            except VaultError:
                pass  # ENCRYPTION_KEY has changed. Then it's asked again
        return _Known(row.way, cookies, row.solved_at, row.only_page_until, row.leave_alone_until)

    async def _remember(self, host: str, way: str, cookies: list[dict] | None) -> None:
        async with self._sessions.begin() as db:
            row = await _row(db, host)
            row.way, row.solved_at, row.failures, row.leave_alone_until = way, self._clock(), 0, None
            row.cookies = seal(json.dumps(cookies)) if cookies else None
            if way == "page" and not (row.only_page_until and self._clock() < row.only_page_until):
                row.only_page_until = self._clock() + TRY_COOKIES_AGAIN_AFTER

    async def _blocked(self, host: str) -> None:
        async with self._sessions.begin() as db:
            row = await _row(db, host)
            row.failures += 1
            pause = min(2 ** (row.failures - 1), LONGEST_PAUSE)
            row.leave_alone_until = self._clock() + timedelta(hours=pause)

    async def _forget(self, host: str) -> None:
        async with self._sessions.begin() as db:
            await db.execute(delete(Clearance).where(Clearance.host == host))


async def _row(db: AsyncSession, host: str) -> Clearance:
    row = await db.get(Clearance, host, with_for_update=True)
    if row is None:
        row = Clearance(host=host, failures=0)
        db.add(row)
    return row


def _pass(known: _Known | None) -> Pass | None:
    return Pass(IDENTITY, known.cookies) if known and known.cookies else None


def _clearance_of(solved: Solved) -> list[dict]:
    return [cookie for cookie in solved.cookies if cookie["name"] in CLEARANCE_COOKIES]
