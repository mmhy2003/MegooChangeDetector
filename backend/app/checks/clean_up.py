from datetime import timedelta
from pathlib import Path
from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.account.service import get_account
from app.changes.models import Change, ChangedText
from app.clock import Clock
from app.fetching.models import ApiLook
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
            is_old = Change.found_at < now - keep
            old_texts = ChangedText.change_id.in_(select(Change.id).where(is_old))
            for table, which in ((Change, is_old), (ChangedText, old_texts)):
                none = {"before_picture_id": None, "after_picture_id": None}
                await db.execute(update(table).where(which).values(none))
            for table in (Preview, ApiLook):
                await db.execute(delete(table).where(table.created_at < now - KEEP_PREVIEWS))
            unused = select(Picture.id).where(Picture.taken_at < now - FRESH, store.unused())
            await store.delete(db, (await db.scalars(unused)).all())
            await queue.put_back(db, job, now + EVERY)

        # Files whose picture was never saved, or whose deletion was interrupted.
        async with self.sessions() as db:
            known = set(await db.scalars(select(Picture.id)))
        for file in store.old_files(FRESH):
            if (id := _id(file)) and id not in known:
                file.unlink(missing_ok=True)


def _id(file: Path) -> UUID | None:
    """Of the picture in this file. None if it's something else, which isn't ours to remove."""
    if file.suffix != ".jpg" or not file.is_file():
        return None
    try:
        return UUID(file.stem)
    except ValueError:
        return None
