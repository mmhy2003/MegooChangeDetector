from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.alerts.channel import Channels
from app.alerts.push import Push
from app.clock import Clock


def make_channels(sessions: async_sessionmaker[AsyncSession], clock: Clock) -> Channels:
    """All ways to reach the user."""
    return {"push": Push(sessions, clock)}
