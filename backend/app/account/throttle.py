import math
from dataclasses import dataclass
from datetime import datetime, timedelta

from app.clock import Clock
from app.errors import AppError

FREE_TRIES = 5
FIRST_WAIT = timedelta(seconds=30)
LONGEST_WAIT = timedelta(minutes=15)
FORGET_AFTER = timedelta(days=1)


@dataclass
class _Tries:
    count: int
    last: datetime
    wait_until: datetime


class Throttle:
    """Slows down guessing, separately for each address. Kept in memory: a restart forgets it."""

    def __init__(self, clock: Clock):
        self._clock = clock
        self._tries: dict[str, _Tries] = {}

    def attempt(self, address: str) -> None:
        """Call before checking a password or code. Raises if the address has to wait.

        Every try counts as wrong until `succeeded` says otherwise, so that sending many
        guesses at the same moment doesn't help.
        """
        now = self._clock()
        self._forget_old(now)
        tries = self._tries.setdefault(address, _Tries(0, now, now))
        if tries.wait_until > now:
            raise _too_many_tries(tries.wait_until - now)
        tries.count += 1
        tries.last = now
        if tries.count >= FREE_TRIES:
            doublings = min(tries.count - FREE_TRIES, 10)
            tries.wait_until = now + min(FIRST_WAIT * 2**doublings, LONGEST_WAIT)

    def succeeded(self, address: str) -> None:
        self._tries.pop(address, None)

    def _forget_old(self, now: datetime) -> None:
        self._tries = {a: t for a, t in self._tries.items() if now - t.last < FORGET_AFTER}


def _too_many_tries(wait: timedelta) -> AppError:
    seconds = math.ceil(wait.total_seconds())
    amount, unit = (seconds, "second") if seconds < 60 else (math.ceil(seconds / 60), "minute")
    message = f"Too many tries. Try again in {amount} {unit}{'' if amount == 1 else 's'}."
    return AppError(429, "too_many_tries", message, {"Retry-After": str(seconds)})
