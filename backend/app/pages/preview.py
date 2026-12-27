import asyncio
from dataclasses import asdict, dataclass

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
from app.pages.elements import Element, EmptyPlace, look_around
from app.pages.loading import PageError
from app.pages.models import Preview
from app.pages.reading import Snapshot, read
from app.pictures import store

LIMIT = 75  # seconds. Someone is waiting
LIMIT_WITH_LOGIN = 180  # it may have to sign in first
MOST_TRIES = 2


@dataclass(frozen=True)
class _Found:
    snapshot: Snapshot
    height: int
    elements: list[Element]
    empty_places: list[EmptyPlace]
    needs_login: bool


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
            if preview is None:
                await queue.finish(db, job)
                return
            login = await access(db, preview.login_id) if preview.login_id else None
        signed_out, visited = False, None
        try:
            if job.tries > MOST_TRIES:
                raise PageError("browser_stopped")
            if preview.login_id and login is None:
                raise SignedOut
            async with asyncio.timeout(LIMIT_WITH_LOGIN if login else LIMIT) as time:
                more = more_of(time)
                if login:
                    browser = await self.chrome.browser()
                    # Always make sure: nobody wants to pick something on a page for strangers.
                    try:
                        visited = await visit(
                            browser, login, preview.url, _look, lambda _: True, self.doors, more
                        )
                    except SignedOut:
                        if not await Automatic(self.sessions, self.chrome, self.clock, self.doors).recover(
                            login
                        ):
                            raise
                        async with self.sessions() as db:
                            login = await access(db, preview.login_id)
                        visited = await visit(
                            browser, login, preview.url, _look, lambda _: True, self.doors, more
                        )
                else:
                    browser = await self.chrome.browser()
                    async with self.doors.open(browser, preview.url, more_time=more) as page:
                        visited = Visited(await _look(page), None)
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
            await tell(db, "preview", preview.id)
            if isinstance(result, PageError):
                preview.state = "failed"
                preview.problem, preview.problem_detail = result.code, result.detail
                preview.needs_login = login is None and result.detail in ("401", "403")
                return
            snapshot = result.snapshot
            picture = await store.save(db, snapshot.picture, snapshot.picture_size, {}, self.clock())
            preview.state, preview.title, preview.picture_id = "ready", snapshot.title, picture.id
            preview.width, preview.height = snapshot.picture_size
            preview.shortened = result.height > picture.height
            preview.text_shortened = snapshot.shortened
            preview.elements = [asdict(e) for e in result.elements]
            preview.empty_places = [asdict(p) for p in result.empty_places]
            preview.needs_login = login is None and result.needs_login


async def _look(page: Page) -> _Found:
    snapshot = await read(page, [None], picture=True)
    needs_login = await page.locator("input[type=password]:visible").count() > 0
    return _Found(snapshot, snapshot.readings[0].box[3], *await look_around(page), needs_login)
