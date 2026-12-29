import asyncio
import time
from collections.abc import Sequence
from dataclasses import asdict, dataclass, replace
from datetime import datetime

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Page
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.clock import Clock
from app.cloudflare.ways import Doors, make_doors, more_of
from app.events import tell
from app.jobs import queue
from app.jobs.models import Job
from app.logins import service as logins
from app.logins.automatic import Automatic
from app.logins.visits import SignedOut, Visited, access, keep, visit
from app.pages.browser import Chrome
from app.pages.elements import Element, EmptyPlace, Thing, covered, find, tappable
from app.pages.loading import PageError
from app.pages.models import Preview
from app.pages.reading import Box, photograph, read
from app.pages.shots import TALLEST_PAGE
from app.pages.step import Step
from app.pages.steps import Prepared, hide, prepare, steps_from
from app.pictures import store
from app.pictures.compare import Unusable, compare

LIMIT = 75  # seconds. Someone is waiting
LIMIT_WITH_LOGIN = 180  # it may have to sign in first
MORE_WITH_STEPS = 60
MOST_TRIES = 2
# Seconds after which two more pictures are taken, to see what moves by itself. Not the first one, because
# images can still be loading then.
MOVES_AFTER = (2, 6)


@dataclass(frozen=True)
class Look:
    """What the user gets to see of a page."""

    title: str
    text: str  # all of it
    whole: tuple[int, int]  # how much text there was, and how tall it was, before scrolling for the picture
    picture: bytes
    size: tuple[int, int]
    shortened: bool  # the page is longer than its picture
    text_shortened: bool
    elements: list[Element]
    empty_places: list[EmptyPlace]
    needs_login: bool
    is_data: bool
    covered: bool
    tappable: list[Thing]
    step_problem: str | None = None

    async def save(self, db: AsyncSession, preview: Preview, now: datetime) -> None:
        picture = await store.save(db, self.picture, self.size, {}, now)
        preview.title, preview.picture_id = self.title, picture.id
        preview.is_data = self.is_data
        preview.width, preview.height = self.size
        preview.shortened, preview.text_shortened = self.shortened, self.text_shortened
        preview.elements = [asdict(e) for e in self.elements]
        preview.empty_places = [asdict(p) for p in self.empty_places]
        preview.covered, preview.tappable = self.covered, [asdict(t) for t in self.tappable]
        preview.step_problem = self.step_problem
        preview.moving = []  # that isn't known yet


class Moving:
    """Finds out what moves on a page, without holding up what else is done with it."""

    def __init__(self):
        self._since = time.monotonic()
        self._first: bytes | None = None
        self._left = list(MOVES_AFTER)

    @property
    def wait(self) -> float | None:
        """Seconds until the next picture. None: it's known."""
        return max(0, self._since + self._left[0] - time.monotonic()) if self._left else None

    async def look(self, page: Page) -> list[Box]:
        """Where something has changed since the picture before this one."""
        self._left.pop(0)
        try:
            image, _ = await photograph(page, TALLEST_PAGE, scroll=False)
            first, self._first = self._first, image
            return (await asyncio.to_thread(compare, first, image)).places if first else []
        except (PlaywrightError, Unusable):
            self._left = []  # it isn't worth more than one try
            return []


class Previews:
    """Does jobs of the kind "preview": opens a page and lists what can be picked on it."""

    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        chrome: Chrome,
        clock: Clock,
        doors: Doors | None = None,
    ):
        self.sessions = sessions
        self.chrome = chrome
        self.clock = clock
        self.doors = doors or make_doors(sessions, clock)

    async def run(self, job: Job) -> None:
        async with self.sessions.begin() as db:
            preview = await db.get(Preview, job.subject)
            if preview is None or preview.state != "working":
                await queue.finish(db, job)  # it was shown already, when the checker stopped
                return
            login = await access(db, preview.login_id) if preview.login_id else None
        steps = steps_from(preview.steps)

        async def look(page: Page) -> Look:
            return await look_after(page, steps)

        signed_out, visited = False, None
        try:
            if job.tries > MOST_TRIES:
                raise PageError("browser_stopped")
            if preview.login_id and login is None:
                raise SignedOut
            async with asyncio.timeout(
                (LIMIT_WITH_LOGIN if login else LIMIT) + bool(steps) * MORE_WITH_STEPS
            ) as time:
                more = more_of(time)
                if login:
                    browser = await self.chrome.browser()
                    # Always make sure: nobody wants to pick something on a page for strangers.
                    try:
                        visited = await visit(
                            browser, login, preview.url, look, lambda _: True, self.doors, more
                        )
                    except SignedOut:
                        if not await Automatic(self.sessions, self.chrome, self.clock, self.doors).recover(
                            login
                        ):
                            raise
                        async with self.sessions() as db:
                            login = await access(db, preview.login_id)
                        visited = await visit(
                            browser, login, preview.url, look, lambda _: True, self.doors, more
                        )
                else:
                    browser = await self.chrome.browser()
                    async with self.doors.open(browser, preview.url, more_time=more) as page:
                        visited = Visited(await look(page), None)
                        async with self.sessions.begin() as db:
                            if not await self._show(db, job, preview, visited.found):
                                return
                        await self._find_what_moves(job, page)
                    async with self.sessions.begin() as db:
                        await queue.finish(db, job)
                    return
            result = visited.found
        except TimeoutError:
            result = PageError("too_slow")
        except SignedOut:
            result, signed_out = PageError("signed_out"), True
        except PageError as error:
            result = error

        async with self.sessions.begin() as db:
            if not await queue.finish(db, job):
                return
            if login and signed_out:
                # Without an alert: the user is looking at it.
                news = (login.id, login.version, login.renewals, self.clock())
                await logins.signed_out(db, *news, channels={})
            elif login and visited:
                await keep(db, login, visited.session)
            preview = await db.get(Preview, preview.id)
            if preview is None:
                return  # its login was deleted
            if isinstance(result, PageError):
                if preview.state == "ready":
                    return  # it was only watched for what moves
                await tell(db, "preview", preview.id)
                preview.state = "failed"
                preview.problem, preview.problem_detail = result.code, result.detail
                preview.needs_login = login is None and result.detail in ("401", "403")
                return
            await self._show(db, None, preview, result)

    async def _show(self, db: AsyncSession, job: Job | None, preview: Preview, look: Look) -> bool:
        """False if nobody wants it any more. `job`: goes on afterwards."""
        preview = await db.get(Preview, preview.id, populate_existing=True)
        if preview is None or (job and not await queue.is_ours(db, job)):
            return False
        await look.save(db, preview, self.clock())
        preview.state = "ready"
        preview.needs_login = preview.login_id is None and look.needs_login
        await tell(db, "preview", preview.id)
        return True

    async def _find_what_moves(self, job: Job, page: Page) -> None:
        """While the user is choosing already."""
        moving = Moving()
        while (wait := moving.wait) is not None:
            await page.wait_for_timeout(wait * 1000)
            async with self.sessions() as db:
                preview = await db.get(Preview, job.subject)
                if preview is None or preview.live or not await queue.is_ours(db, job):
                    return
            places = await moving.look(page)
            if places:
                async with self.sessions.begin() as db:
                    preview = await db.get(Preview, job.subject, with_for_update=True)
                    if preview and not preview.live:
                        preview.moving = [list(place) for place in places]
                        await tell(db, "preview", preview.id)


async def look_after(page: Page, steps: Sequence[Step], *, scroll: bool = True) -> Look:
    """Gets the page ready and looks at it. If a step fails, the user sees what's there instead."""
    problem = None
    try:
        await prepare(page, steps, Prepared())
    except PageError as error:
        if error.code != "step_failed":
            raise
        problem = error.detail
    return replace(await look_at(page, steps, scroll=scroll), step_problem=problem)


async def look_at(page: Page, steps: Sequence[Step], *, scroll: bool = True, wait: bool = True) -> Look:
    """`scroll`: for a picture with all its images. `wait`: until the page has finished changing."""
    hidden = hide(steps)
    snapshot = await read(page, [None], picture=False, wait=wait, hide=hidden)
    needs_login = await page.locator("input[type=password]:visible").count() > 0
    # Before the picture, for which the page is scrolled. What only appears then isn't there in a check.
    found = await find(page, hidden)
    in_front, things, whole = await covered(page), await tappable(page), await size_of(page)
    picture, size = await photograph(page, TALLEST_PAGE, scroll=scroll)
    return Look(
        title=snapshot.title,
        text=snapshot.readings[0].text or "",
        whole=whole,
        picture=picture,
        size=size,
        shortened=await page.evaluate("document.documentElement.scrollHeight") > size[1],
        text_shortened=snapshot.shortened,
        elements=await found.measured(),
        empty_places=found.empty_places,
        needs_login=needs_login,
        is_data=(await page.evaluate("document.contentType")).endswith("json"),
        covered=in_front,
        tappable=things,
    )


async def size_of(page: Page) -> tuple[int, int]:
    """How much text there is, and how tall the page is."""
    what = "[document.body.innerText.length, document.documentElement.scrollHeight]"
    return tuple(await page.evaluate(what))
