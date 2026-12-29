import asyncio
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.clock import Clock
from app.events import tell
from app.fetching.answer import for_screen, hidden, parse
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
        answer, problem = None, None
        try:
            if job.tries > MOST_TRIES:
                raise ApiError("fetcher_down")  # nobody ever got to the end of it
            answer = await self._fetch(open_saved(look.url, Saved(look.request, look.request_values)))
        except PageError as error:
            problem = error
        async with self.sessions.begin() as db:
            if not await queue.finish(db, job):
                return
            look = await db.get(ApiLook, look.id)
            if look is None:
                return
            look.state = "failed" if problem else "ready"
            look.answer = answer
            if problem:
                look.problem, look.problem_detail = problem.code, problem.detail
            if isinstance(problem, ApiError):
                look.excerpt, look.is_page = problem.excerpt, problem.is_page
            await tell(db, "preview", look.id)

    async def _fetch(self, request: ApiRequest) -> Any:
        try:
            raw = await self.fetcher.fetch(request)
        except ApiError as error:
            error.excerpt = hidden(error.excerpt, request.secrets)
            raise

        def read(raw: Raw) -> Any:
            return for_screen(parse(raw, request.secrets))

        return await asyncio.to_thread(read, raw)
