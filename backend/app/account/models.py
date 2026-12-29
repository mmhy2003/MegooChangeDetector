from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, LargeBinary, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class Account(Base):
    """The one account. The database itself refuses a second one."""

    __tablename__ = "account"
    __table_args__ = (CheckConstraint("id = 1", name="account_only_one"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False, default=1)
    password_hash: Mapped[str]
    timezone: Mapped[str]
    time_format: Mapped[str] = mapped_column(default="24h", server_default="24h")  # or 12h, with AM and PM
    push_on: Mapped[bool] = mapped_column(default=True, server_default="true")
    telegram_on: Mapped[bool] = mapped_column(default=True, server_default="true")
    app_address: Mapped[str | None]  # such as https://changes.example.com, for links in alerts
    keep_pictures_days: Mapped[int] = mapped_column(default=90, server_default="90")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class SignIn(Base):
    """A signed-in device. Holds a hash, so a copy of the database can't be used to sign in."""

    __tablename__ = "sign_in"

    token_hash: Mapped[bytes] = mapped_column(LargeBinary, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_used_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Tries(Base):
    """Wrong passwords and codes from one address."""

    __tablename__ = "throttle"

    address: Mapped[str] = mapped_column(String, primary_key=True)
    count: Mapped[int]
    last: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    wait_until: Mapped[datetime] = mapped_column(DateTime(timezone=True))
