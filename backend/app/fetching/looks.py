import asyncio
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.clock import Clock
from app.events import tell
from app.fetching.answer import excerpt_of, for_screen, parse, shape_of
from app.fetching.client import ApiError, Fetcher, Raw
from app.fetching.models import ApiLook
from app.fetching.request import ApiRequest, Saved, open_saved
from app.jobs import queue
from app.jobs.models import Job
from app.pages.loading import PageError

MOST_TRIES = 2


class Looks:
    """Does jobs of the kind "look": fetches an answer, so that the user can choose values in it."""

    def __init__(self, sessions: async_sessionmaker[AsyncSession], fetcher: Fetcher, clock: Clock):
        self.sessions = sessions
        self.fetcher = fetcher
        self.clock = clock

    async def run(self, job: Job) -> None:
        async with self.sessions.begin() as db:
            look = await db.get(ApiLook, job.subject)
            if look is None or look.state != "working":
                await queue.finish(db, job)
                return
        answer, shape, problem = None, None, None
        try:
            if job.tries > MOST_TRIES:
                raise ApiError("fetcher_down")  # nobody ever got to the end of it
            request = open_saved(look.url, Saved(look.request, look.request_values))
            answer, shape = await self._fetch(request)
        except PageError as error:
            problem = error
        async with self.sessions.begin() as db:
            if not await queue.finish(db, job):
                return
            look = await db.get(ApiLook, look.id)
            if look is None:
                return
            look.state = "failed" if problem else "ready"
            look.answer, look.shape = answer, shape
            if problem:
                look.problem, look.problem_detail = problem.code, problem.detail
            if isinstance(problem, ApiError):
                look.excerpt, look.is_page = problem.said, problem.is_page
            await tell(db, "preview", look.id)

    async def _fetch(self, request: ApiRequest) -> tuple[Any, dict[str, Any]]:
        """The answer for the screen, and its shape."""

        try:
            raw = await self.fetcher.fetch(request)
        except ApiError as error:
            error.said = excerpt_of(error.said, request.secrets)
            raise

        def read(raw: Raw) -> tuple[Any, dict[str, Any]]:
            value = parse(raw, request.secrets)
            return for_screen(value), shape_of(value)

        return await asyncio.to_thread(read, raw)
