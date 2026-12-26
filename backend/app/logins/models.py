from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class Login(Base):
    """A saved sign-in for a site. Any number of watches share it.

    Everything secret is sealed, see vault.py. Read it only through service.py.
    """

    __tablename__ = "login"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    name: Mapped[str]
    sign_in_url: Mapped[str]
    test_url: Mapped[str | None]  # a page that only the user can see
    state: Mapped[str] = mapped_column(default="new")  # new, ready or signed_out
    signed_out_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    # Large, and hardly ever needed, so it's only loaded when asked for.
    session: Mapped[bytes | None] = mapped_column(deferred=True)
    # Goes up with every sign-in, so that a check with the session before can't save over the new one.
    session_version: Mapped[int] = mapped_column(default=0, server_default="0")
    # Goes up each time the session is replaced, also by what the site renewed.
    renewals: Mapped[int] = mapped_column(default=0, server_default="0")
    marks: Mapped[bytes | None]  # how the test page looks, see signed_in.py

    # Sign in for me, see automatic.py
    automatic: Mapped[str] = mapped_column(default="off", server_default="off")  # off, trying or on
    automatic_failed: Mapped[bool] = mapped_column(default=False, server_default="false")  # since then: ask
    # Since when the sign-in page can't be opened, although the session has ended.
    automatic_waits_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    automatic_message: Mapped[str | None]  # why it didn't work, for the user
    username: Mapped[bytes | None]
    password: Mapped[bytes | None]
    password_origin: Mapped[str | None]  # the only place where the password may be typed
