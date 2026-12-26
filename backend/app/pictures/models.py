from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import DateTime
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class Picture(Base):
    """A picture of a page. The image itself is a file, see store.py."""

    __tablename__ = "picture"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    width: Mapped[int]
    height: Mapped[int]
    boxes: Mapped[dict[str, Any]] = mapped_column(JSONB)  # area id -> [x, y, width, height] in the picture
    taken_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
