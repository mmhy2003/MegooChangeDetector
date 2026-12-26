from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class Alert(Base):
    """Something to tell the user."""

    __tablename__ = "alert"
    # One alert for each change, and one for each problem until it's solved.
    __table_args__ = (UniqueConstraint("watch_id", "problem_since", name="alert_once_per_problem"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    kind: Mapped[str]  # change or problem
    watch_id: Mapped[UUID] = mapped_column(ForeignKey("watch.id", ondelete="CASCADE"), index=True)
    change_id: Mapped[UUID | None] = mapped_column(ForeignKey("change.id", ondelete="CASCADE"), unique=True)
    problem_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    title: Mapped[str]
    body: Mapped[str]
    path: Mapped[str]  # what to open in the app
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Delivery(Base):
    """An alert on its way through one channel. Its job is of the kind "deliver"."""

    __tablename__ = "delivery"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    alert_id: Mapped[UUID] = mapped_column(ForeignKey("alert.id", ondelete="CASCADE"), index=True)
    channel: Mapped[str]  # push or telegram
    state: Mapped[str] = mapped_column(default="waiting")  # waiting, sent or failed
    tries: Mapped[int] = mapped_column(default=0)
    reason: Mapped[str | None]

    alert: Mapped[Alert] = relationship(lazy="joined")


class ChannelProblem(Base):
    """Why a channel doesn't work at the moment, in words for the user."""

    __tablename__ = "channel_problem"

    channel: Mapped[str] = mapped_column(primary_key=True)
    problem: Mapped[str]
    since: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class PushKeys(Base):
    """What proves to push services that alerts come from this installation."""

    __tablename__ = "push_keys"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False, default=1)
    public: Mapped[str]
    private: Mapped[bytes]  # sealed, see vault.py


class PushDevice(Base):
    """A browser that wants alerts. Its endpoint is a secret address at Google, Apple or Mozilla."""

    __tablename__ = "push_device"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    endpoint: Mapped[str] = mapped_column(unique=True)
    p256dh: Mapped[str]
    auth: Mapped[str]
    name: Mapped[str]
    # The hash of the sign-in that added it. Not a reference: a sign-in that ends by itself after 90
    # days leaves the device alone, because its user may read alerts without ever opening the app.
    sign_in: Mapped[bytes]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
