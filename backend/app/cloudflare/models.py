from datetime import datetime

from sqlalchemy import DateTime
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class Clearance(Base):
    """How one site lets us in, although Cloudflare asks. Only sites that have asked are here."""

    __tablename__ = "clearance"

    host: Mapped[str] = mapped_column(primary_key=True)  # with the port, if it has one
    # cookies: FlareSolverr's, in our own browser. page: only what FlareSolverr's browser got.
    way: Mapped[str | None]
    cookies: Mapped[bytes | None]  # sealed, see vault.py
    own: Mapped[bool] = mapped_column(default=False)  # the user passed the check, in our browser
    solved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Our own browser was refused with these cookies. Until then it isn't tried again.
    only_page_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failures: Mapped[int] = mapped_column(default=0)  # in a row
    leave_alone_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Helper(Base):
    """Whether FlareSolverr is there, see state.py."""

    __tablename__ = "helper"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False, default=1)
    state: Mapped[str]
