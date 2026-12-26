from collections.abc import Mapping
from datetime import timedelta
from typing import Protocol

from sqlalchemy.ext.asyncio import AsyncSession

from app.alerts.models import Alert


class TryLater(Exception):
    """It didn't work this time. `after` is how long the service asked to wait."""

    def __init__(self, after: timedelta | None = None):
        super().__init__()
        self.after = after


class GaveUp(Exception):
    """It won't work until the user does something. The reason is shown to the user."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class Channel(Protocol):
    async def is_ready(self, db: AsyncSession) -> bool:
        """Whether the user has set it up."""

    async def send(self, alert: Alert) -> None:
        """Raises TryLater or GaveUp if it didn't work."""


Channels = Mapping[str, Channel]  # push and telegram
