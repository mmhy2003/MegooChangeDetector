"""Visits to pages behind a login. Nothing they find counts until it's sure that they were signed in."""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable, Coroutine
from contextlib import suppress
from dataclasses import dataclass, replace
from uuid import UUID

from playwright.async_api import Browser, Page
from playwright.async_api import Error as PlaywrightError
from sqlalchemy.ext.asyncio import AsyncSession

from app.cloudflare.solver import cookies_for
from app.cloudflare.ways import Doors, MoreTime
from app.logins import service
from app.logins.sessions import Session, SessionTooLarge, capture, new_page, open_context, with_cookies
from app.logins.signed_in import Marks, Seen, Verdict, check, judge, lines_of, same_page, wait_for_verdict
from app.pages.loading import LIMIT, PageError, Pass, explain_error, go, open_page
from app.vault import VaultError

log = logging.getLogger("checker")

# Sites answer strangers with these, but firewalls also use them for people who are signed in.
MAYBE_SIGNED_OUT = ("401", "403", "404", "410")
SENT_AWAY_FOR = 1  # seconds. Some sites pass by their sign-in page on the way


class SignedOut(Exception):
    """The site doesn't know the session any more."""


class _SentAway(Exception):
    """The page led to the sign-in form, but the test page says that they're signed in."""

    def __init__(self, session: Session):
        super().__init__()
        self.session = session


@dataclass(frozen=True)
class Access:
    """A login as it was when the visit began."""

    id: UUID
    version: int
    renewals: int
    sign_in_url: str
    test_url: str
    session: Session | None  # None: it can't be read any more
    marks: Marks | None


@dataclass(frozen=True)
class Visited[Found]:
    found: Found | PageError
    session: Session | None  # to keep, because the site has renewed it


async def access(db: AsyncSession, id: UUID, any_state: bool = False) -> Access | None:
    """None if the user has to sign in first."""
    login = await service.get(db, id, session=True)
    if login.state != "ready" and not any_state:
        return None
    try:
        session, marks = service.read_session(login), service.read_marks(login)
    except VaultError:
        session = marks = None  # ENCRYPTION_KEY has changed
    return Access(
        login.id, login.session_version, login.renewals, login.sign_in_url, login.test_url, session, marks
    )


async def visit[Found](
    browser: Browser,
    login: Access,
    url: str,
    read: Callable[[Page], Awaitable[Found]],
    matters: Callable[[Found], bool],
    doors: Doors,
    more_time: MoreTime = lambda _: None,
) -> Visited[Found]:
    """Opens the page with the login's session and reads it.

    If `matters` says so, or the site has changed the session, it makes sure that it was signed in.
    Raises SignedOut, or PageError for problems that have nothing to do with the login.
    """
    if login.session is None or login.marks is None:
        raise SignedOut

    async def once(login: Access) -> Visited[Found]:
        async def enter(with_: Pass | None) -> Visited[Found]:
            return await _with_pass(browser, login, url, read, matters, doors, with_)

        cookies = login.session.storage_state["cookies"]
        return await doors.through(url, enter, more_time=more_time, cookies=lambda: cookies_for(cookies, url))

    # Sites have hiccups. Signing in is a lot to ask for, so look once more as a new visitor.
    try:
        return await once(login)
    except SignedOut:
        pass
    except _SentAway as away:
        login = replace(login, session=away.session)
    try:
        return await once(login)
    except _SentAway as away:
        return Visited(PageError("refused"), away.session)  # just this page isn't for them


async def _with_pass(
    browser: Browser, login: Access, url: str, read, matters, doors: Doors, with_: Pass | None
) -> Visited:
    """One visit, with what gets us through Cloudflare's check if the site wants one."""
    if with_ is None:
        return await _visit_once(browser, login, url, read, matters, None)
    session = with_cookies(login.session, with_.fresh)
    if with_.html is not None:
        found, session = await _read_solved(browser, login, url, read, doors, with_, session)
        return Visited(found, session if session != login.session else None)
    changed = session != login.session
    now = replace(login, session=session)
    visited = await _visit_once(browser, now, url, read, (lambda _: True) if changed else matters, with_)
    return replace(visited, session=visited.session or (session if changed else None))


async def _read_solved(
    browser: Browser, login: Access, url: str, read, doors: Doors, with_: Pass, session: Session
) -> tuple:
    """Reads what only FlareSolverr's browser gets to see. It has the login's cookies, and nothing else."""

    async def look(page: Page) -> Seen:
        return Seen(200, page.url, await lines_of(page))

    async with open_page(browser, url, False, LIMIT, with_) as page:
        found, seen = await read(page), await look(page)
    if not same_page(url, login.test_url):
        test = await doors.ask(login.test_url, cookies_for(session.storage_state["cookies"], login.test_url))
        session = with_cookies(session, test.fresh)
        async with open_page(browser, login.test_url, False, LIMIT, test) as page:
            seen = await look(page)
    if judge(seen, login.test_url, login.sign_in_url, login.marks) != Verdict.SIGNED_IN:
        # It may be signed out. Or the site needs more than the cookies, which that browser doesn't have.
        raise PageError("cloudflare_blocked")
    return found, session


async def _visit_once(browser, login: Access, url: str, read, matters, with_: Pass | None) -> Visited:
    context = None
    try:
        context = await open_context(browser, login.session, with_=with_)
        page = await new_page(context, login.session)
        sent_away = False
        try:
            await go(page, url, LIMIT)
            found = await _unless_sent_away(page, login, url, read(page))
        except PageError as error:
            if error.code == "cloudflare":
                raise  # says nothing about the login
            found, sent_away = error, _sent_away(page, login, url)
            session = await capture(context, login.session)
            # A step that fails, or a doubt, can mean that a sign-in form is there instead.
            says_nothing = error.detail not in MAYBE_SIGNED_OUT and error.code not in ("step_failed", "doubt")
            if says_nothing and not sent_away:
                # The site has a problem. But if it has renewed the session, the old one may be used up.
                if session != login.session:
                    with suppress(PageError, SignedOut):
                        await _confirm(page, login, already_there=False)
                        return Visited(error, await capture(context, session))
                raise
        session = await capture(context, login.session)
        is_error = isinstance(found, PageError)
        if not is_error and session == login.session and not matters(found):
            return Visited(found, None)
        # Steps can have led somewhere else.
        there = same_page(url, login.test_url) and same_page(page.url, login.test_url)
        await _confirm(page, login, already_there=not is_error and there)
        session = await capture(context, session)
        if sent_away:
            raise _SentAway(session)
        return Visited(found, session if session != login.session else None)
    except PlaywrightError as error:
        raise explain_error(error, browser) from None
    finally:
        if context is not None and browser.is_connected():
            with suppress(PlaywrightError):
                await context.close()


def _sent_away(page: Page, login: Access, url: str) -> bool:
    """Whether the page has ended where strangers are sent."""
    places = [place for place in (login.sign_in_url, login.marks.outside_url) if place]
    return any(same_page(page.url, place) and not same_page(url, place) for place in places)


async def _unless_sent_away[Found](
    page: Page, login: Access, url: str, reading: Coroutine[None, None, Found]
) -> Found:
    """Reading waits for texts to appear, which is of no use on a sign-in form."""
    task, since = asyncio.ensure_future(reading), None
    try:
        while not (await asyncio.wait({task}, timeout=0.25))[0]:
            since = (since or time.monotonic()) if _sent_away(page, login, url) else None
            if since and time.monotonic() - since > SENT_AWAY_FOR:
                raise PageError("refused")
        return task.result()
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


async def _confirm(page: Page, login: Access, already_there: bool) -> None:
    look = wait_for_verdict if already_there else check
    verdict = await look(page, login.test_url, login.sign_in_url, login.marks)
    if verdict == Verdict.SIGNED_OUT:
        raise SignedOut
    if verdict == Verdict.UNCLEAR:
        raise PageError("login_unclear")


async def keep(db: AsyncSession, login: Access, session: Session | None) -> None:
    """Saves what the site has renewed, unless the user has signed in again meanwhile."""
    if session is None:
        return
    try:
        await service.save_session(db, login.id, login.version, session)
    except SessionTooLarge:
        log.warning("A site keeps too much in the browser to save it")
