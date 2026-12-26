from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.alerts.channel import Channels
from app.alerts.push import Push
from app.alerts.telegram import Telegram
from app.clock import Clock
from app.config import get_settings


def make_channels(sessions: async_sessionmaker[AsyncSession], clock: Clock) -> Channels:
    """All ways to reach the user."""
    return {
        "push": Push(sessions, clock),
        "telegram": Telegram(sessions, clock, get_settings().telegram_address),
    }
