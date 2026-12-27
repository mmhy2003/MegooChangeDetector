from datetime import date, datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, Index, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class AiModel(Base):
    """A model that the user has added, at a provider or on a computer of their own."""

    __tablename__ = "ai_model"
    __table_args__ = (
        Index("ai_model_one_default", "is_default", unique=True, postgresql_where=text("is_default")),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    name: Mapped[str]
    provider: Mapped[str]  # see PROVIDERS in service.py
    model: Mapped[str]
    address: Mapped[str | None]
    key: Mapped[bytes | None]  # sealed, see vault.py
    is_default: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    works: Mapped[bool] = mapped_column(default=False)  # it has answered, the way it's set up now
    trying: Mapped[bool] = mapped_column(default=False)
    note: Mapped[str | None]  # what the trial showed
    # Codes are in app/ai/problems.py. The next answer clears it.
    problem: Mapped[str | None]
    problem_detail: Mapped[str | None]
    problem_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AiUsage(Base):
    """How much a model was asked in one month."""

    __tablename__ = "ai_usage"

    model_id: Mapped[UUID] = mapped_column(ForeignKey("ai_model.id", ondelete="CASCADE"), primary_key=True)
    month: Mapped[date] = mapped_column(primary_key=True)  # its first day, in the account's time zone
    requests: Mapped[int]
    tokens_in: Mapped[int]
    tokens_out: Mapped[int]
