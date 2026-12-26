import asyncio
from dataclasses import asdict

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.clock import Clock
from app.events import tell
from app.jobs import queue
from app.jobs.models import Job
from app.pages.browser import Chrome
from app.pages.elements import pickable
from app.pages.loading import PageError, open_page
from app.pages.models import Preview
from app.pages.reading import read
from app.pictures import store

LIMIT = 75  # seconds. Someone is waiting
MOST_TRIES = 2


class Previews:
    """Does jobs of the kind "preview": opens a page and lists what can be picked on it."""

    def __init__(self, sessions: async_sessionmaker[AsyncSession], chrome: Chrome, clock: Clock):
        self.sessions = sessions
        self.chrome = chrome
        self.clock = clock

    async def run(self, job: Job) -> None:
        async with self.sessions.begin() as db:
            preview = await db.get(Preview, job.subject)
            if preview is None:
                await queue.finish(db, job)
                return
        found, problem = None, None
        try:
            if job.tries > MOST_TRIES:
                raise PageError("browser_stopped")
            async with (
                asyncio.timeout(LIMIT),
                open_page(await self.chrome.browser(), preview.url, quickly=False) as page,
            ):
                snapshot = await read(page, [None], picture=True)
                height = snapshot.readings[0].box[3]
                found = snapshot, height, await pickable(page)
        except TimeoutError:
            problem = PageError("too_slow")
        except PageError as error:
            problem = error

        async with self.sessions.begin() as db:
            if not await queue.finish(db, job):
                return
            preview = await db.get(Preview, preview.id)
            await tell(db, "preview", preview.id)
            if problem:
                preview.state = "failed"
                preview.problem, preview.problem_detail = problem.code, problem.detail
                return
            snapshot, height, elements = found
            picture = await store.save(db, snapshot.picture, snapshot.picture_size, {}, self.clock())
            preview.state, preview.title, preview.picture_id = "ready", snapshot.title, picture.id
            preview.width, preview.height = snapshot.picture_size
            preview.shortened = height > picture.height
            preview.text_shortened = snapshot.shortened
            preview.elements = [asdict(e) for e in elements]
