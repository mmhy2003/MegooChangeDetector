"""Jobs for the checker. The caller decides when to commit."""

from collections.abc import Collection
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.jobs.models import Job

HOLD = timedelta(minutes=2)
TAKING = 0x74616B65  # a lock in the database
RETRY_AFTER = timedelta(seconds=30)

# The checker takes these separately, so that an alert or an API never waits for a page.
PAGES = ("check", "preview", "try_sign_in", "clean_up")
FETCHES = ("fetch", "look")  # from an API: a check, and an answer to choose from
ALERTS = ("deliver",)
QUESTIONS = ("try_model", "suggest", "judge")  # to AI
SIGN_INS = ("sign_in",)  # each takes as long as the user does
READY = ("ready",)  # the same, for getting a page ready


async def put(
    db: AsyncSession,
    kind: str,
    subject: UUID | None,
    run_at: datetime,
    *,
    urgent: bool = False,
    group: UUID | None = None,
) -> None:
    """Adds a job, or starts the existing one over. A checker working on it can't finish it any more."""
    fresh = {
        "run_at": run_at,
        "urgent": urgent,
        "group": group,
        "taken_by": None,
        "taken_until": None,
        "tries": 0,
    }
    new = insert(Job).values(id=uuid4(), kind=kind, subject=subject, **fresh)
    await db.execute(new.on_conflict_do_update(constraint="job_only_one", set_=fresh))


async def remove(db: AsyncSession, kind: str, subject: UUID) -> None:
    await db.execute(delete(Job).filter_by(kind=kind, subject=subject))


async def take(db: AsyncSession, now: datetime, kinds: Collection[str]) -> Job | None:
    """A job to do, held for a while: what someone is waiting for, or else what has waited longest.

    Never one whose group is busy: two checks with the same login could overwrite each other's session.
    Only a user who wants to sign in doesn't wait for that.
    """
    if set(kinds) & set(PAGES + SIGN_INS + READY):
        # One at a time, or two could start jobs of the same group without seeing each other.
        await db.execute(select(func.pg_advisory_xact_lock(TAKING)))
    other = aliased(Job)
    busy = select(other.id).where(other.group == Job.group, other.id != Job.id, other.taken_until > now)
    # Changes of one watch are judged in order, also when an earlier one has to be tried again.
    earlier = (other.tries > Job.tries) | ((other.tries == Job.tries) & (other.run_at < Job.run_at))
    first = select(other.id).where(
        other.group == Job.group, other.kind == "judge", other.id != Job.id, earlier
    )
    waiting = (
        select(Job)
        .where(Job.kind.in_(kinds), Job.run_at <= now, or_(Job.taken_until.is_(None), Job.taken_until <= now))
        .where(or_(Job.kind.in_(SIGN_INS), ~busy.exists()))
        .where(or_(Job.kind != "judge", ~first.exists()))
        .order_by(Job.urgent.desc(), Job.run_at)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    job = await db.scalar(waiting)
    if job is not None:
        job.taken_by, job.taken_until, job.tries = uuid4(), now + HOLD, job.tries + 1
        await db.flush()
        db.expunge(job)  # what it was when it was taken
    return job


async def is_ours(db: AsyncSession, job: Job) -> bool:
    """Whether it hasn't been started over or removed since it was taken."""
    ours = select(Job.id).where(Job.id == job.id, Job.taken_by == job.taken_by)
    return await db.scalar(ours) is not None


async def keep(db: AsyncSession, job: Job, now: datetime) -> bool:
    """Holds the job for longer. False if it's no longer ours."""
    return await _if_ours(db, update(Job).values(taken_until=now + HOLD), job)


async def finish(db: AsyncSession, job: Job) -> bool:
    return await _if_ours(db, delete(Job), job)


async def put_back(db: AsyncSession, job: Job, run_at: datetime) -> bool:
    """For later. It counts as new, not as tried before."""
    fresh = {"run_at": run_at, "urgent": False, "taken_by": None, "taken_until": None, "tries": 0}
    return await _if_ours(db, update(Job).values(**fresh), job)


async def retry(db: AsyncSession, job: Job, now: datetime) -> bool:
    """Something went wrong on our side. Soon again, and it does count as tried."""
    again = {"run_at": now + RETRY_AFTER, "taken_by": None, "taken_until": None}
    return await _if_ours(db, update(Job).values(**again), job)


async def _if_ours(db: AsyncSession, change, job: Job) -> bool:
    change = change.where(Job.id == job.id, Job.taken_by == job.taken_by)
    return (await db.execute(change.execution_options(synchronize_session=False))).rowcount == 1
