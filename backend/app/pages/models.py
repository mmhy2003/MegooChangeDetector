from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class Preview(Base):
    """A page that was opened to pick something on it. Kept for a day."""

    __tablename__ = "preview"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    url: Mapped[str]
    login_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("login.id", ondelete="CASCADE", name="preview_login")
    )
    state: Mapped[str]  # working, ready or failed
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    problem: Mapped[str | None]
    problem_detail: Mapped[str | None]
    # It was opened without a login, and seems to need one.
    needs_login: Mapped[bool] = mapped_column(default=False, server_default="false")
    title: Mapped[str] = mapped_column(default="")
    picture_id: Mapped[UUID | None] = mapped_column(ForeignKey("picture.id", ondelete="SET NULL"))
    width: Mapped[int] = mapped_column(default=0)
    height: Mapped[int] = mapped_column(default=0)
    shortened: Mapped[bool] = mapped_column(default=False)  # the page is longer than the picture
    text_shortened: Mapped[bool] = mapped_column(
        default=False, server_default="false"
    )  # its text is longer than what is compared
    elements: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list)
    empty_places: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, server_default="[]")

    # What AI was asked to find on it, and what it found. None: it wasn't asked.
    suggesting: Mapped[str | None]  # working, ready or failed
    wish: Mapped[str] = mapped_column(default="", server_default="")
    find: Mapped[dict[str, str] | None] = mapped_column(JSONB(none_as_null=True))  # an area that is gone
    ai_model_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("ai_model.id", ondelete="SET NULL", name="preview_ai_model")
    )
    suggested: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, server_default="[]")
    suggestion_message: Mapped[str | None]
