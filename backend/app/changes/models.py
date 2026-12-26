from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, Index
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

    texts: Mapped[list["ChangedText"]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True, order_by="ChangedText.position", lazy="raise"
    )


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
