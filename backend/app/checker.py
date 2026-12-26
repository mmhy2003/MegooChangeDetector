"""The checker: python -m app.checker. It does what's in the table of jobs, as long as it runs."""

import asyncio
import logging
import signal
import traceback
from collections.abc import Awaitable, Callable, Mapping
from pathlib import Path
from uuid import uuid4

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app import clock as real_clock
from app.checks.clean_up import CleanUp
from app.checks.run import Checks
from app.clock import Clock
from app.config import get_settings
from app.jobs import queue
from app.jobs.models import Job
from app.pages.browser import Chrome
from app.pages.preview import Previews

log = logging.getLogger("checker")

AT_ONCE = 2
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
        self._free = asyncio.Semaphore(AT_ONCE)

    def stop(self) -> None:
        """Takes no new jobs, and ends soon."""
        self._stopping.set()

    async def run(self) -> None:
        tasks: set[asyncio.Task] = set()
        while not self._stopping.is_set():
            self._alive.touch()
            if not await self._wait(self._free.acquire()):
                continue
            job = await self._take()
            if job is None:
                self._free.release()
                await self._wait(asyncio.sleep(self._pause))
                continue
            task = asyncio.create_task(self._do(job))
            tasks.add(task)
            task.add_done_callback(tasks.discard)
            task.add_done_callback(lambda _: self._free.release())
        if tasks:
            _, late = await asyncio.wait(tasks, timeout=self._patience)
            for task in late:
                task.cancel()
            await asyncio.gather(*late, return_exceptions=True)

    async def _wait(self, waiting: Awaitable) -> bool:
        """Waits for something, but not when it's time to stop, and never for long."""
        task, stop = asyncio.ensure_future(waiting), asyncio.create_task(self._stopping.wait())
        done, _ = await asyncio.wait({task, stop}, timeout=10, return_when=asyncio.FIRST_COMPLETED)
        stop.cancel()
        if task in done:
            return True
        task.cancel()
        return False

    async def _take(self) -> Job | None:
        try:
            async with self._sessions.begin() as db:
                return await queue.take(db, self._clock())
        except (SQLAlchemyError, OSError) as error:
            log.warning("The database isn't answering (%s)", type(error).__name__)
            return None

    async def _do(self, job: Job) -> None:
        work = asyncio.create_task(self._work[job.kind](job))
        keep = asyncio.create_task(self._keep(job, work))
        try:
            await work
        except asyncio.CancelledError:
            work.cancel()
            await asyncio.gather(work, return_exceptions=True)
            async with self._sessions.begin() as db:
                await queue.put_back(db, job, self._clock())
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
    async with Chrome(settings.browser_url) as chrome:
        checker = Checker(
            sessions,
            clock,
            {
                "check": Checks(sessions, chrome, clock).run,
                "preview": Previews(sessions, chrome, clock).run,
                "clean_up": CleanUp(sessions, clock).run,
            },
        )
        for name in (signal.SIGTERM, signal.SIGINT):
            asyncio.get_running_loop().add_signal_handler(name, checker.stop)
        await plan_clean_up(sessions, clock)
        log.info("Checking pages")
        await checker.run()
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
