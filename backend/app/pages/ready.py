"""A page that stays open while the user gets it ready. Part of the checker.

The screen and the checker only meet in the database: the screen leaves an action in the row of the preview,
and gets a new picture and list of the page in the same row. So a phone that is locked loses nothing.
"""

import asyncio
import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass, replace
from urllib.parse import urldefrag

from playwright.async_api import Browser, Page
from playwright.async_api import Error as PlaywrightError
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.checks.problems import explain
from app.clock import Clock
from app.cloudflare.solver import cookies_for
from app.cloudflare.ways import Doors, make_doors
from app.events import tell
from app.jobs import queue
from app.jobs.models import Job
from app.logins import service as logins
from app.logins.sessions import Session, capture, new_page, open_context
from app.logins.signed_in import Verdict, check, same_page
from app.logins.visits import Access, SignedOut, access, keep
from app.pages.browser import Chrome
from app.pages.loading import LIMIT, PageError, explain_error, go, runs_scripts
from app.pages.models import Preview
from app.pages.preview import Look, Moving, look_after, look_at, size_of
from app.pages.reading import Box
from app.pages.script import call
from app.pages.step import Hide, Scroll, Step, Tap
from app.pages.steps import Hit, NoTap, at, is_risky, is_there, scroll_to_the_end, steps_from, tap

log = logging.getLogger("checker")

IDLE = 300  # seconds without an action
LOOK_EVERY = 0.3
OPENED_WITHIN = 180  # with everything that Cloudflare and a login may need
DONE_WITHIN = 90
LATE = (2, 5)  # seconds after an action, when the page is looked at once more if it has changed
GROWN = 200  # characters or pixels that scrolling has added
MOST_STEPS = 20

NO_TAP = {
    "typing": "Typing isn't possible here yet.",
    "unreachable": "This can't be repeated. Hide it instead.",
    "nothing": "There's nothing to tap.",
}
NO_SCRIPTS = "Taps and scrolling don't work on this site. Hiding does."
NOTHING_HAPPENED = "Nothing happened, so this isn't a step."
TOO_MANY = f"That's as many steps as a page can have: {MOST_STEPS}."
NOT_THERE = "That isn't there any more."
NO_ADDRESS = "That address can't be watched."
TOO_SLOW = "That took too long. Try again."
WENT_WRONG = "That didn't work. Try again."
CLOSED_IDLE = "The page was closed after 5 minutes."
CLOSED_STOPPED = "The page was closed, because the app was restarted."


@dataclass(frozen=True)
class _Done:
    """What an action has led to."""

    steps: list[Step]
    url: str
    look: Look | None = None  # None: the page is as it was
    note: str | None = None
    question: dict | None = None


class Ready:
    """Does jobs of the kind "ready"."""

    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        chrome: Chrome,
        clock: Clock,
        doors: Doors | None = None,
        idle: float = IDLE,
        look_every: float = LOOK_EVERY,
    ):
        self._sessions = sessions
        self._chrome = chrome
        self._clock = clock
        self._doors = doors or make_doors(sessions, clock)
        self._idle = idle
        self._look_every = look_every
        self.page: Page | None = None

    async def run(self, job: Job) -> None:
        async with self._sessions() as db:
            preview = await db.get(Preview, job.subject)
            login = await access(db, preview.login_id) if preview and preview.login_id else None
        note = CLOSED_STOPPED
        try:
            if (
                preview is not None and job.tries == 1
            ):  # or else it was cut off, and nobody is looking any more
                if preview.login_id and login is None:
                    raise SignedOut
                note = await self._serve(job, preview, login)
        except SignedOut:
            note = f"{explain('signed_out').title}. {explain('signed_out').advice}"
            async with self._sessions.begin() as db:
                if login:
                    news = (login.id, login.version, login.renewals, self._clock())
                    await logins.signed_out(db, *news, channels={})
        except PageError as error:
            note = f"{explain(error.code, error.detail).title}."
        finally:
            self.page = None
        async with self._sessions.begin() as db:
            if not await queue.finish(db, job):
                return  # it was opened again
            row = await db.get(Preview, job.subject, with_for_update=True, populate_existing=True)
            if row and row.live:  # or else the user has closed it, or opened another one
                row.live, row.note, row.question, row.answered = None, note, None, row.number
                await tell(db, "preview", row.id)

    async def _serve(self, job: Job, preview: Preview, login: Access | None) -> str | None:
        """Until nobody needs it any more. Gives back why."""
        visit = _Visit(preview.url, steps_from(preview.steps), login)
        browser = await self._chrome.browser()
        try:
            async with asyncio.timeout(OPENED_WITHIN) as opening, self._open(browser, visit) as page:
                self.page = page
                look = await self._look_first(page, visit)
                note = None if runs_scripts(page) else NO_SCRIPTS
                if not await self._save(job, visit, _Done(visit.steps, visit.url, look, note), page):
                    return None
                opening.reschedule(None)
                return await self._answer(job, visit, page, look)
        except TimeoutError:
            raise PageError("too_slow") from None

    async def _look_first(self, page: Page, visit: "_Visit") -> Look:
        """A picture with all images needs scrolling. But if that loads more of the page, the user would see
        what a check doesn't. Then the page is opened once more, and never scrolled without being asked."""
        look = await look_after(page, visit.steps)
        before, now = look.whole, await size_of(page)
        if now[0] - before[0] <= GROWN and now[1] - before[1] <= GROWN:
            return look
        visit.scrolls = False
        await self._go(page, visit)
        return await look_after(page, visit.steps, scroll=False)

    @asynccontextmanager
    async def _open(self, browser: Browser, visit: "_Visit") -> AsyncIterator[Page]:
        if visit.login is None:
            async with self._doors.open(browser, visit.url, more_time=lambda _: None) as page:
                yield page
            return
        login = visit.login
        if login.session is None or login.marks is None:
            raise SignedOut
        context = await open_context(browser, login.session)
        try:
            page = await new_page(context, login.session)
            await self._make_sure(page, visit)
            if page.url != visit.url:
                await self._go(page, visit)
            yield page
        except PlaywrightError as error:
            raise explain_error(error, browser) from None
        finally:
            if browser.is_connected():
                with suppress(PlaywrightError):
                    await context.close()

    async def _go(self, page: Page, visit: "_Visit") -> None:
        if visit.login is None:
            await go(page, visit.url, LIMIT)
            return
        cookies = cookies_for(visit.login.session.storage_state["cookies"], visit.url)
        await self._doors.open_in(page, visit.url, cookies=cookies)

    async def _make_sure(self, page: Page, visit: "_Visit") -> None:
        """That they're signed in. In the same tab, because some sites renew what's in it on every page."""
        login = visit.login
        verdict = await check(page, login.test_url, login.sign_in_url, login.marks)
        if verdict == Verdict.SIGNED_OUT:
            raise SignedOut
        if verdict == Verdict.UNCLEAR:
            raise PageError("login_unclear")

    async def _answer(self, job: Job, visit: "_Visit", page: Page, look: Look) -> str | None:
        since, late, size, moving = time.monotonic(), list(LATE), await size_of(page), Moving()
        while True:
            await asyncio.sleep(self._look_every)
            async with self._sessions() as db:
                row = await db.get(Preview, job.subject)
                if row is None or row.live is None or not await queue.is_ours(db, job):
                    return None  # nobody wants it any more
            if page.is_closed():
                raise PageError("browser_stopped")
            if row.number == row.answered:
                if time.monotonic() - since > self._idle:
                    return CLOSED_IDLE
                if late and time.monotonic() - since > late[0]:
                    late.pop(0)
                    with suppress(PlaywrightError):
                        if (now := await size_of(page)) != size:
                            steps = steps_from(row.steps)
                            look, size = await look_at(page, steps, scroll=False, wait=False), now
                            await self._show(job, look, row.number)
                            moving = Moving()
                elif moving.wait == 0:
                    with suppress(PlaywrightError):
                        if places := await moving.look(page):
                            await self._show_moving(job, places, row.number)
                continue
            visit.steps, visit.url = steps_from(row.steps), row.url  # what has to be there can have changed
            try:
                async with asyncio.timeout(DONE_WITHIN):
                    done = await self._do(visit, page, look, row.asked, row.question)
                    if visit.login and same_page(page.url, visit.login.sign_in_url):
                        await self._make_sure(page, visit)
                        await self._go(page, visit)
                        done = replace(done, look=await look_after(page, done.steps, scroll=visit.scrolls))
            except TimeoutError:
                done = _Done(visit.steps, visit.url, note=TOO_SLOW)
            except PageError as error:
                if error.code in ("browser_stopped", "login_unclear"):
                    raise
                done = _Done(visit.steps, visit.url, note=f"{explain(error.code, error.detail).title}.")
            except ValidationError:
                done = _Done(visit.steps, visit.url, note=WENT_WRONG)  # odd names, that can't be written down
            except PlaywrightError:
                if page.is_closed() or not page.context.browser.is_connected():
                    raise PageError("browser_stopped") from None
                done = _Done(visit.steps, visit.url, note=WENT_WRONG)
            look = done.look or look
            if not await self._save(job, visit, done, page):
                return None
            since, late, size, moving = time.monotonic(), list(LATE), await size_of(page), Moving()

    # Actions

    async def _do(self, visit: "_Visit", page: Page, look: Look, asked: dict, question: dict | None) -> _Done:
        steps, same = visit.steps, _Done(visit.steps, visit.url)
        kind = asked["do"]
        if kind == "answer":
            return await self._decide(visit, page, look, question, asked["yes"]) if question else same
        if kind == "remove":
            left = [step for i, step in enumerate(steps) if i != asked["index"]]
            await self._go(page, visit)
            return _Done(left, visit.url, await look_after(page, left, scroll=visit.scrolls))
        if len(steps) >= MOST_STEPS:
            return replace(same, note=TOO_MANY)
        if kind == "hide":
            found = await call(page, "partAt", {"selector": asked["selector"]})
            if found is None:
                return replace(same, note=NOT_THERE)
            return await self._after([*steps, Hide(**found)], visit, page)
        if not runs_scripts(page):
            return replace(same, note=NO_SCRIPTS)
        if kind == "scroll":
            await scroll_to_the_end(page)
            return await self._after([*steps, Scroll()], visit, page)
        hit = await at(page, asked["x"], asked["y"])
        if isinstance(hit, NoTap):
            return replace(same, note=NO_TAP[hit.reason])
        if is_risky(hit):
            return replace(same, question=_question("risky", hit, words=hit.step.words or hit.step.label))
        return await self._tap(visit, page, look, hit)

    async def _after(self, steps: list[Step], visit: "_Visit", page: Page) -> _Done:
        return _Done(steps, visit.url, await self._look(page, visit, steps))

    async def _look(self, page: Page, visit: "_Visit", steps: list[Step]) -> Look:
        """After an action, which has waited for the page already."""
        return await look_at(page, steps, scroll=visit.scrolls, wait=False)

    async def _tap(self, visit: "_Visit", page: Page, look: Look, hit: Hit) -> _Done:
        before, windows = page.url, []
        same = _Done(visit.steps, visit.url)
        if not await tap(page, hit.step, 1, windows):
            return replace(same, note=NO_TAP["unreachable"])
        address = windows[0] if windows else page.url
        if not address.startswith(("http://", "https://")):
            return replace(same, note=NO_ADDRESS)
        if windows:
            return replace(same, question=_question("other_page", hit, url=windows[0], window=True))
        after = await self._look(page, visit, visit.steps)
        if urldefrag(page.url)[0] != urldefrag(before)[0]:
            question = _question("other_page", hit, url=page.url, window=False)
            return replace(same, look=after, question=question)
        if _seen(after) == _seen(look) and await is_there(page, hit.step):
            return replace(same, look=after, note=NOTHING_HAPPENED)
        return replace(same, steps=[*visit.steps, _as_step(hit, look, after)], look=after)

    async def _decide(self, visit: "_Visit", page: Page, look: Look, question: dict, yes: bool) -> _Done:
        same = _Done(visit.steps, visit.url)
        hit = Hit(Tap(**question["step"]), question["front"], False)
        if question["about"] == "risky":
            if not yes:
                return same
            careful = hit.step.model_copy(update={"careful": True})
            return await self._tap(visit, page, look, replace(hit, step=careful))
        if yes:
            await go(page, question["url"], LIMIT)
            return _Done([], question["url"], await look_after(page, []))
        if question["window"]:
            return same
        return replace(same, steps=[*visit.steps, hit.step])

    # Saving

    async def _show(self, job: Job, look: Look, number: int) -> None:
        """The same page a little later. Everything else in the row can have changed meanwhile."""
        async with self._sessions.begin() as db:
            row = await db.get(Preview, job.subject, with_for_update=True, populate_existing=True)
            if row and row.number == number and await queue.is_ours(db, job):
                await look.save(db, row, self._clock())
                await tell(db, "preview", row.id)

    async def _show_moving(self, job: Job, places: list[Box], number: int) -> None:
        async with self._sessions.begin() as db:
            row = await db.get(Preview, job.subject, with_for_update=True, populate_existing=True)
            if row and row.number == number and await queue.is_ours(db, job):
                row.moving = [list(place) for place in places]
                await tell(db, "preview", row.id)

    async def _save(self, job: Job, visit: "_Visit", done: _Done, page: Page) -> bool:
        """False if nobody needs it any more."""
        session = await capture(page.context, visit.session) if visit.login else None
        async with self._sessions.begin() as db:
            if session and session != visit.session:
                await keep(db, visit.login, session)  # also if the user has closed it meanwhile
                visit.session = session
            row = await db.get(Preview, job.subject, with_for_update=True, populate_existing=True)
            if row is None or row.live is None or not await queue.is_ours(db, job):
                return False
            if done.look:
                await done.look.save(db, row, self._clock())
            row.steps = [step.model_dump(mode="json") for step in done.steps]
            row.url, row.note, row.question = done.url, done.note, done.question
            row.live, row.answered = "open", row.number
            await tell(db, "preview", row.id)
        return True


class _Visit:
    """What the open page is about at the moment."""

    def __init__(self, url: str, steps: list[Step], login: Access | None):
        self.url, self.steps, self.login = url, steps, login
        self.session: Session | None = login and login.session
        self.scrolls = True  # for pictures


def _question(about: str, hit: Hit, **more) -> dict:
    return {"about": about, "step": hit.step.model_dump(mode="json"), "front": hit.front, **more}


def _seen(look: Look) -> list:
    """What's inside of web components and frames is only among the things to tap."""
    elements = [(e.text, e.box, e.kind, e.label) for e in look.elements]
    return [look.title, look.text, elements, look.tappable, look.covered]


def _as_step(hit: Hit, before: Look, after: Look) -> Tap:
    """Something that was in the way and is gone doesn't have to be there the next time."""
    closed = before.covered and not after.covered
    return hit.step.model_copy(update={"needed": not (hit.front or closed)})
