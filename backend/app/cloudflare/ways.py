"""Gets through Cloudflare's check where the site lets us, and remembers how.

Every page is first loaded as always. FlareSolverr is only asked when the site wants a check.
"""

import asyncio
import json
from collections.abc import AsyncIterator, Callable
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from urllib.parse import urlsplit

from playwright.async_api import Browser, Page
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.clock import Clock
from app.cloudflare.models import Clearance
from app.cloudflare.solver import IDENTITY, LONGEST, TITLE, WAIT, NotSolved, Solver
from app.config import get_settings
from app.pages.identity import take_over
from app.pages.loading import LIMIT, PageError, Pass, go, open_page
from app.vault import VaultError, seal, unseal

TRY_COOKIES_AGAIN_AFTER = timedelta(days=7)
LONGEST_PAUSE = 24  # hours
EXTRA_TIME = WAIT + LONGEST  # seconds that a visit gets when it needs FlareSolverr

MoreTime = Callable[[float], None]


def is_cloudflares(cookie: str) -> bool:
    """These belong to the clearance and not to a session, and they change all the time."""
    return cookie in ("cf_clearance", "__cf_bm", "_cfuvid") or cookie.startswith("cf_chl_")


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
            solved = await self.ask(url, cookies())
            if not (newer and newer.only_page_until and self._clock() < newer.only_page_until):
                clearance = replace(solved, html=None)
                try:
                    entered = await enter(clearance)
                except PageError as error:
                    if error.code != "cloudflare":
                        await self._remember(host, "cookies", clearance.cookies)  # it did let us in
                        raise
                except Exception:
                    await self._remember(host, "cookies", clearance.cookies)
                    raise
                else:
                    await self._remember(host, "cookies", clearance.cookies)
                    return entered
            try:
                entered = await enter(solved)
            except PageError as error:
                if error.code == "cloudflare_blocked":
                    await self._blocked(host)  # its page is of no use here
                raise
            await self._remember(host, "page", None)
            return entered

    async def open_in(
        self, page: Page, url: str, *, more_time: MoreTime = lambda _: None, cookies: list[dict] | None = None
    ) -> None:
        """For a page that is open already, and stays: someone is signing in there."""

        async def enter(with_: Pass | None) -> None:
            if with_:
                if with_.html is not None:
                    raise PageError("cloudflare_blocked")  # nobody can sign in on a page without scripts
                await page.context.add_cookies([*with_.cookies, *with_.fresh])
                await take_over(page.context, with_.identity, secure=url.startswith("https:"))
            await go(page, url, LIMIT)

        await self.through(url, enter, more_time=more_time, cookies=lambda: cookies or [])

    async def ask(self, url: str, cookies: list[dict]) -> Pass:
        """What FlareSolverr gets there. Raises PageError if it's of no use."""
        host = urlsplit(url).netloc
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
        ours, others = [], []
        for cookie in solved.cookies:
            (ours if cookie["name"] in ("cf_clearance", "__cf_bm") else others).append(cookie)
        fresh = [cookie for cookie in others if not is_cloudflares(cookie["name"])]
        return Pass(IDENTITY, ours, solved.html, solved.url, fresh)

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


def make_doors(sessions: async_sessionmaker[AsyncSession], clock: Clock) -> Doors:
    return Doors(sessions, Solver(get_settings().solver_address), clock)


def more_of(time: asyncio.Timeout) -> MoreTime:
    """Makes a limit longer."""

    def more(seconds: float) -> None:
        time.reschedule(time.when() + seconds)

    return more
