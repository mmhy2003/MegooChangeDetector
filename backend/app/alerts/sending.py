import logging
from datetime import timedelta

from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.alerts.channel import Channels, GaveUp, TryLater
from app.alerts.models import ChannelProblem, Delivery
from app.clock import Clock
from app.events import tell
from app.jobs import queue
from app.jobs.models import Job

__all__ = ["Deliveries", "GaveUp", "TryLater"]

log = logging.getLogger("checker")

PAUSES = [timedelta(minutes=m) for m in (0.5, 1, 2, 5, 10, 15)]  # and then the last one again
GIVE_UP_AFTER = timedelta(hours=1)


class Deliveries:
    """Does jobs of the kind "deliver": sends one alert through one channel, and tries again for an hour."""

    def __init__(self, sessions: async_sessionmaker[AsyncSession], channels: Channels, clock: Clock):
        self.sessions = sessions
        self.channels = channels
        self.clock = clock

    async def run(self, job: Job) -> None:
        async with self.sessions.begin() as db:
            delivery = await db.get(Delivery, job.subject)
            if delivery is None or delivery.state != "waiting":
                await queue.finish(db, job)
                return

        pause, reason = None, None
        try:
            await self.channels[delivery.channel].send(delivery.alert)
        except GaveUp as error:
            reason = error.reason
        except TryLater as error:
            pause = self._pause(delivery, error.after)
        except Exception as error:
            # Not its message, which can contain a token.
            log.error("Sending through %s failed (%s)", delivery.channel, type(error).__name__)
            pause = self._pause(delivery, None)

        async with self.sessions.begin() as db:
            saved = await db.get(Delivery, delivery.id)
            if saved is None:
                await queue.finish(db, job)
                return
            now = self.clock()
            saved.tries += 1
            if pause is not None and now + pause <= saved.alert.created_at + GIVE_UP_AFTER:
                await queue.put_back(db, job, now + pause)
                return
            failed = reason is not None or pause is not None
            saved.state, saved.reason = ("failed" if failed else "sent"), reason
            await queue.finish(db, job)
            if reason is not None:
                await self._set_problem(db, saved.channel, reason)
            elif not failed:
                await db.execute(delete(ChannelProblem).filter_by(channel=saved.channel))
            await tell(db, "change", saved.alert.change_id)

    def _pause(self, delivery: Delivery, asked: timedelta | None) -> timedelta:
        usual = PAUSES[min(delivery.tries, len(PAUSES) - 1)]
        return max(usual, asked or usual)

    async def _set_problem(self, db: AsyncSession, channel: str, problem: str) -> None:
        new = insert(ChannelProblem).values(channel=channel, problem=problem, since=self.clock())
        await db.execute(new.on_conflict_do_update(index_elements=["channel"], set_={"problem": problem}))
