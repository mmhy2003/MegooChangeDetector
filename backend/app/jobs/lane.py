"""How many jobs run at once.

A job has a place while it runs. One that waits for something else, with no page open, gives its place to
another job until it goes on.
"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from contextvars import ContextVar


class Lane:
    def __init__(self, at_once: int, waiting: int = 0):
        """`waiting`: how many more there can be, as long as they wait."""
        self._jobs = asyncio.Semaphore(at_once + waiting)
        self._places = asyncio.Semaphore(at_once)

    async def enter(self) -> "Place":
        await self._jobs.acquire()
        try:
            await self._places.acquire()
        except asyncio.CancelledError:
            self._jobs.release()
            raise
        return Place(self)


class Place:
    def __init__(self, lane: Lane):
        self._lane = lane
        self._taken = True

    def take(self) -> None:
        """From now on, the current task and those that it starts have this place."""
        _mine.set(self)

    def leave(self) -> None:
        """The job is over."""
        self._give_up()
        self._lane._jobs.release()

    def _give_up(self) -> None:
        if self._taken:
            self._taken = False
            self._lane._places.release()

    async def _come_back(self) -> None:
        await self._lane._places.acquire()  # if it's cancelled here, it stays without
        self._taken = True


_mine: ContextVar[Place | None] = ContextVar("place", default=None)


@asynccontextmanager
async def step_aside() -> AsyncIterator[None]:
    """Around something that takes long and needs no page."""
    place = _mine.get()
    if place is None or not place._taken:
        yield
        return
    place._give_up()
    try:
        yield
    finally:
        await place._come_back()
