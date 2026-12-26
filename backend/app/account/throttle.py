import math
from datetime import timedelta

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.account.models import Tries
from app.clock import Clock
from app.errors import AppError

FREE_TRIES = 5
FIRST_WAIT = timedelta(seconds=30)
LONGEST_WAIT = timedelta(minutes=15)
FORGET_AFTER = timedelta(days=1)


class Throttle:
    """Slows down guessing, separately for each address.

    Give it its own database connections. A wrong password undoes the request's own changes, and
    the count has to stay.
    """

    def __init__(self, sessions: async_sessionmaker[AsyncSession], clock: Clock):
        self._sessions = sessions
        self._clock = clock

    async def attempt(self, address: str) -> None:
        """Call before checking a password or code. Raises if the address has to wait.

        Every try counts as wrong until `succeeded` says otherwise, so that sending many
        guesses at the same moment doesn't help.
        """
        now = self._clock()
        async with self._sessions.begin() as db:
            await db.execute(delete(Tries).where(Tries.last < now - FORGET_AFTER))
            new = insert(Tries).values(address=address, count=0, last=now, wait_until=now)
            await db.execute(new.on_conflict_do_nothing())
            tries = (
                await db.execute(select(Tries).filter_by(address=address).with_for_update())
            ).scalar_one()
            if tries.wait_until > now:
                raise _too_many_tries(tries.wait_until - now)
            tries.count += 1
            tries.last = now
            if tries.count >= FREE_TRIES:
                doublings = min(tries.count - FREE_TRIES, 10)
                tries.wait_until = now + min(FIRST_WAIT * 2**doublings, LONGEST_WAIT)

    async def succeeded(self, address: str) -> None:
        async with self._sessions.begin() as db:
            await db.execute(delete(Tries).filter_by(address=address))


def _too_many_tries(wait: timedelta) -> AppError:
    seconds = math.ceil(wait.total_seconds())
    amount, unit = (seconds, "second") if seconds < 60 else (math.ceil(seconds / 60), "minute")
    message = f"Too many tries. Try again in {amount} {unit}{'' if amount == 1 else 's'}."
    return AppError(429, "too_many_tries", message, {"Retry-After": str(seconds)})
