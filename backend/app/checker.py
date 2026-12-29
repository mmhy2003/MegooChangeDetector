"""The checker: python -m app.checker. It does what's in the table of jobs, as long as it runs."""

import asyncio
import logging
import signal
import traceback
from collections.abc import Awaitable, Callable, Collection, Mapping
from pathlib import Path
from uuid import uuid4

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app import clock as real_clock
from app.ai.asking import make_asker
from app.ai.jobs import Finding, Judging, Trials
from app.alerts.bot import Bot
from app.alerts.sending import Deliveries
from app.alerts.setup import make_channels
from app.checks.clean_up import CleanUp
from app.checks.run import Checks
from app.clock import Clock
from app.cloudflare.solver import make_solver
from app.cloudflare.state import watch_helper
from app.cloudflare.ways import make_doors
from app.config import get_settings
from app.fetching.checks import ApiChecks
from app.fetching.client import Fetcher
from app.fetching.looks import Looks
from app.jobs import queue
from app.jobs.lane import Lane, Place
from app.jobs.models import Job
from app.logins.job import SignIns, Tries
from app.pages.browser import Chrome
from app.pages.preview import Previews
from app.pages.ready import Ready

log = logging.getLogger("checker")

# How many at once, and how many more while they wait for something else: checks for FlareSolverr, which does
# one page at a time, and questions for the AI model they're for, which has a line of its own.
LANES = {
    queue.PAGES: (2, 2),
    queue.FETCHES: (4, 0),
    queue.ALERTS: (4, 0),
    queue.QUESTIONS: (4, 60),
    queue.SIGN_INS: (1, 0),
    queue.READY: (1, 0),
}
ALIVE = Path("/tmp/alive")  # noqa: S108  (the health check looks at its age)

Work = Callable[[Job], Awaitable[None]]


class Checker:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        clock: Clock,
        work: Mapping[str, Work],
        alive: Path = ALIVE,
        pause: float = 1,
        patience: float = 20,
        keep_every: float = 30,
    ):
        self._sessions = sessions
        self._clock = clock
        self._work = work
        self._alive = alive
        self._pause = pause
        self._patience = patience
        self._keep_every = keep_every
        self._stopping = asyncio.Event()

    def stop(self) -> None:
        """Takes no new jobs, and ends soon."""
        self._stopping.set()

    async def run(self) -> None:
        tasks: set[asyncio.Task] = set()
        async with asyncio.TaskGroup() as lanes:
            for kinds, sizes in LANES.items():
                lanes.create_task(self._run_lane(kinds, Lane(*sizes), tasks))
        if tasks:
            _, late = await asyncio.wait(tasks, timeout=self._patience)
            for task in late:
                task.cancel()
            await asyncio.gather(*late, return_exceptions=True)

    async def _run_lane(self, kinds: Collection[str], lane: Lane, tasks: set[asyncio.Task]) -> None:
        """Does jobs of these kinds until it's time to stop. Leaves what's still running in `tasks`."""
        while not self._stopping.is_set():
            self._alive.touch()
            place = await self._wait(lane.enter())
            if place is None:
                continue
            job = await self._take(kinds)
            if job is None:
                place.leave()
                await self._wait(asyncio.sleep(self._pause))
                continue
            task = asyncio.create_task(self._do(job, place))
            tasks.add(task)
            task.add_done_callback(tasks.discard)
            task.add_done_callback(lambda _, place=place: place.leave())

    async def _wait[T](self, waiting: Awaitable[T]) -> T | None:
        """Waits for something, but not when it's time to stop, and never for long. None: it didn't come."""
        task, stop = asyncio.ensure_future(waiting), asyncio.create_task(self._stopping.wait())
        done, _ = await asyncio.wait({task, stop}, timeout=10, return_when=asyncio.FIRST_COMPLETED)
        stop.cancel()
        if task in done:
            return task.result()
        task.cancel()
        return None

    async def _take(self, kinds: Collection[str]) -> Job | None:
        try:
            async with self._sessions.begin() as db:
                return await queue.take(db, self._clock(), kinds)
        except (SQLAlchemyError, OSError) as error:
            log.warning("The database isn't answering (%s)", type(error).__name__)
            return None

    async def _do(self, job: Job, place: Place) -> None:
        place.take()
        work = asyncio.create_task(self._work[job.kind](job))
        keep = asyncio.create_task(self._keep(job, work))
        try:
            await work
        except asyncio.CancelledError:
            work.cancel()
            await asyncio.gather(work, return_exceptions=True)
            async with self._sessions.begin() as db:
                await queue.put_back(db, job, job.run_at)  # where it was in the line
        except Exception as error:
            # Not its message: that can contain addresses and texts of private pages.
            where = "".join(traceback.format_tb(error.__traceback__))
            log.error("A job of kind %s failed (%s)\n%s", job.kind, type(error).__name__, where)
            await self._retry(job)
        finally:
            keep.cancel()

    async def _retry(self, job: Job) -> None:
        try:
            async with self._sessions.begin() as db:
                await queue.retry(db, job, self._clock())
        except (SQLAlchemyError, OSError):
            pass  # then it's taken again when nobody holds it any more

    async def _keep(self, job: Job, work: asyncio.Task) -> None:
        while True:
            await asyncio.sleep(self._keep_every)
            try:
                async with self._sessions.begin() as db:
                    if not await queue.keep(db, job, self._clock()):
                        return  # it notices by itself when it wants to save
            except (SQLAlchemyError, OSError):
                pass  # try again next time


async def plan_clean_up(sessions: async_sessionmaker[AsyncSession], clock: Clock) -> None:
    async with sessions.begin() as db:
        first = insert(Job).values(id=uuid4(), kind="clean_up", subject=None, run_at=clock(), tries=0)
        await db.execute(first.on_conflict_do_nothing())


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    settings, clock = get_settings(), real_clock.now
    engine = create_async_engine(settings.database_url, pool_pre_ping=True)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    channels = make_channels(sessions, clock)
    doors = make_doors(sessions, clock)
    asker = make_asker(sessions, clock)
    fetcher = Fetcher(settings.fetcher_address)
    async with Chrome(settings.browser_url) as chrome:
        checker = Checker(
            sessions,
            clock,
            {
                "check": Checks(sessions, chrome, clock, channels, doors).run,
                "preview": Previews(sessions, chrome, clock, doors).run,
                "fetch": ApiChecks(sessions, fetcher, clock, channels).run,
                "look": Looks(sessions, fetcher, clock).run,
                "ready": Ready(sessions, chrome, clock, doors).run,
                "clean_up": CleanUp(sessions, clock).run,
                "try_model": Trials(sessions, asker, clock).run,
                "judge": Judging(sessions, asker, clock, channels).run,
                "suggest": Finding(sessions, asker, clock).run,
                "deliver": Deliveries(sessions, channels, clock).run,
                "try_sign_in": Tries(sessions, chrome, clock, doors).run,
                "sign_in": SignIns(sessions, chrome, clock, settings.api_address, doors=doors).run,
            },
        )
        for name in (signal.SIGTERM, signal.SIGINT):
            asyncio.get_running_loop().add_signal_handler(name, checker.stop)
        await plan_clean_up(sessions, clock)
        looking = asyncio.create_task(watch_helper(sessions, make_solver()))
        listening = asyncio.create_task(Bot(sessions, clock, channels["telegram"], engine).run())
        log.info("Checking pages")
        await checker.run()
        for task in (listening, looking):
            task.cancel()
        await asyncio.gather(listening, looking, return_exceptions=True)
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
