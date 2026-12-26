from datetime import timedelta
from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.account.service import get_account
from app.changes.models import Change
from app.clock import Clock
from app.jobs import queue
from app.jobs.models import Job
from app.pages.models import Preview
from app.pictures import store
from app.pictures.models import Picture

EVERY = timedelta(days=1)
KEEP_PREVIEWS = timedelta(days=1)
KEEP_PICTURES_DAYS = 90
# A picture is written a moment before what refers to it is saved.
FRESH = timedelta(hours=1)


class CleanUp:
    """Does the daily job of the kind "clean_up"."""

    def __init__(self, sessions: async_sessionmaker[AsyncSession], clock: Clock):
        self.sessions = sessions
        self.clock = clock

    async def run(self, job: Job) -> None:
        now = self.clock()
        async with self.sessions.begin() as db:
            account = await get_account(db)
            keep = timedelta(days=account.keep_pictures_days if account else KEEP_PICTURES_DAYS)
            old = update(Change).where(Change.found_at < now - keep)
            await db.execute(old.values(before_picture_id=None, after_picture_id=None))
            await db.execute(delete(Preview).where(Preview.created_at < now - KEEP_PREVIEWS))
            unused = select(Picture.id).where(Picture.taken_at < now - FRESH, store.unused())
            await store.delete(db, (await db.scalars(unused)).all())
            await queue.put_back(db, job, now + EVERY)

        # Files whose picture was never saved, or whose deletion was interrupted.
        async with self.sessions() as db:
            known = set(await db.scalars(select(Picture.id)))
        for file in store.old_files(FRESH):
            if _id(file.stem) not in known:
                file.unlink(missing_ok=True)


def _id(name: str) -> UUID | None:
    try:
        return UUID(name)
    except ValueError:
        return None
