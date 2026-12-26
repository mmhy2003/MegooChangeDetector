from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import Protocol

from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.alerts.models import Alert, ChannelProblem


class TryLater(Exception):
    """It didn't work this time. `after` is how long the service asked to wait."""

    def __init__(self, after: timedelta | None = None):
        super().__init__()
        self.after = after


class GaveUp(Exception):
    """It won't work until the user does something. The reason is shown to the user.

    `by_user`: the user has just turned it off, so there's nothing to solve.
    """

    def __init__(self, reason: str, by_user: bool = False):
        super().__init__(reason)
        self.reason = reason
        self.by_user = by_user


class Channel(Protocol):
    async def is_ready(self, db: AsyncSession) -> bool:
        """Whether the user has set it up."""

    async def send(self, alert: Alert) -> None:
        """Raises TryLater or GaveUp if it didn't work."""


Channels = Mapping[str, Channel]  # push and telegram


async def set_problem(db: AsyncSession, channel: str, problem: str, now: datetime) -> None:
    new = insert(ChannelProblem).values(channel=channel, problem=problem, since=now)
    await db.execute(new.on_conflict_do_update(index_elements=["channel"], set_={"problem": problem}))


async def problem_solved(db: AsyncSession, channel: str) -> None:
    await db.execute(delete(ChannelProblem).filter_by(channel=channel))
