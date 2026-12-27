from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, Index, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class Job(Base):
    """Something for a checker to do. It's removed when it's done.

    `subject` is the watch, preview, delivery or login it's about. There's never more than one job of a
    kind for the same subject, so the jobs of kind "check" are the schedule of all active watches.
    """

    __tablename__ = "job"
    __table_args__ = (
        UniqueConstraint("kind", "subject", name="job_only_one", postgresql_nulls_not_distinct=True),
        Index("job_run_at", "run_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    kind: Mapped[str]  # check, preview, clean_up, deliver, sign_in, try_sign_in, try_model, suggest or judge
    subject: Mapped[UUID | None]
    # The login that it uses. Jobs of one group are done one at a time, see queue.take.
    group: Mapped[UUID | None]
    run_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    urgent: Mapped[bool] = mapped_column(default=False, server_default="false")  # someone is waiting for it
    # Set while a checker is working on it. `taken_by` is new each time, so a checker that was
    # too slow notices that the job isn't its own any more.
    taken_by: Mapped[UUID | None]
    taken_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    tries: Mapped[int] = mapped_column(default=0)
