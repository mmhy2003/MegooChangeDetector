from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, Index
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class Change(Base):
    """What one check found to be different."""

    __tablename__ = "change"
    __table_args__ = (Index("change_found_at", "found_at", "id"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    watch_id: Mapped[UUID] = mapped_column(ForeignKey("watch.id", ondelete="CASCADE"), index=True)
    found_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    description: Mapped[str] = mapped_column(
        server_default=""
    )  # in one sentence, see describe.py. The texts can be too long for a list
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    before_picture_id: Mapped[UUID | None] = mapped_column(ForeignKey("picture.id", ondelete="SET NULL"))
    after_picture_id: Mapped[UUID | None] = mapped_column(ForeignKey("picture.id", ondelete="SET NULL"))

    # What AI says: none (it wasn't asked), waiting, alert, ignored or failed (then there was an alert too)
    verdict: Mapped[str] = mapped_column(default="none", server_default="none")
    reason: Mapped[str | None]
    summary: Mapped[str | None]  # its sentence, instead of the description
    highlight: Mapped[str | None]  # the words of the summary that are new
    wish: Mapped[str] = mapped_column(default="", server_default="")  # of the watch at that time
    model_name: Mapped[str | None]
    # What the user says about AI's decision: not_useful (for alert) or should_have_told (for ignored)
    feedback: Mapped[str | None]
    feedback_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    texts: Mapped[list["ChangedText"]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True, order_by="ChangedText.position", lazy="raise"
    )

    @property
    def decided_by(self) -> str | None:
        """ai, or the rule of a part. None if the user was told without a decision."""
        if self.model_name:
            return "ai"
        return "rule" if self.verdict == "ignored" else None

    @property
    def sentence(self) -> str:
        return self.summary or self.description


class ChangedText(Base):
    """One area of a change. It keeps the area's name, because the area can be renamed or removed."""

    __tablename__ = "changed_text"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    change_id: Mapped[UUID] = mapped_column(ForeignKey("change.id", ondelete="CASCADE"), index=True)
    area_id: Mapped[UUID | None] = mapped_column(ForeignKey("area.id", ondelete="SET NULL"))
    position: Mapped[int]
    name: Mapped[str]
    before: Mapped[str]
    after: Mapped[str]
    said: Mapped[str | None]  # what happened in a sentence, if before and after don't say it
    # Who says whether it's worth an alert: ai (or always, without AI), or its rule: yes or no
    decides: Mapped[str] = mapped_column(default="ai", server_default="ai")
    reason: Mapped[str | None]  # why not, for "no"
    # If it's about how it looks. `places` is where the two differ: x, y, width and height in the pictures.
    before_picture_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("picture.id", ondelete="SET NULL", name="changed_text_before_picture")
    )
    after_picture_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("picture.id", ondelete="SET NULL", name="changed_text_after_picture")
    )
    places: Mapped[list[Any]] = mapped_column(JSONB, default=list, server_default="[]")
    is_picture: Mapped[bool] = mapped_column(default=False, server_default="false")
