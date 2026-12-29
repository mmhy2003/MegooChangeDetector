from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import DateTime, LargeBinary
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class ApiLook(Base):
    """An answer that was fetched to choose values in it. Kept for a day."""

    __tablename__ = "api_look"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    url: Mapped[str]
    # As in Watch
    request: Mapped[dict[str, Any]] = mapped_column(JSONB)
    request_values: Mapped[bytes | None] = mapped_column(LargeBinary)
    state: Mapped[str]  # working, ready or failed
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    problem: Mapped[str | None]
    problem_detail: Mapped[str | None]
    excerpt: Mapped[str] = mapped_column(default="", server_default="")  # of an answer with an error
    is_page: Mapped[bool] = mapped_column(default=False, server_default="false")
    shape: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))  # as in Watch
    answer: Mapped[Any | None] = mapped_column(JSONB(none_as_null=True))  # see answer.for_screen
