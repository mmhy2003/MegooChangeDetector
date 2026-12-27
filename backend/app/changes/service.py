from collections.abc import Collection
from datetime import datetime, timedelta
from typing import NamedTuple
from uuid import UUID

from sqlalchemy import func, select, tuple_, update
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.changes.models import Change, ChangedText
from app.errors import AppError
from app.events import tell
from app.watches.models import Watch

AT_ONCE = 50
START = 200  # characters
LATELY = timedelta(days=7)


async def find(
    db: AsyncSession, before: str = "", watch: UUID | None = None, ignored: bool = False
) -> tuple[list[tuple[Change, Watch]], str | None]:
    """Newest first, and where to go on."""
    query = select(Change, Watch).join(Watch).order_by(Change.found_at.desc(), Change.id.desc())
    if watch:
        query = query.where(Change.watch_id == watch)
    else:
        query = query.where((Change.verdict == "ignored") == ignored)
    if before:
        query = query.where(tuple_(Change.found_at, Change.id) < _read_place(before))
    found = [(change, watch) for change, watch in await db.execute(query.limit(AT_ONCE + 1))]
    if len(found) <= AT_ONCE:
        return found, None
    last = found[AT_ONCE - 1][0]
    return found[:AT_ONCE], f"{last.found_at.isoformat()}~{last.id}"


def _read_place(place: str) -> tuple[datetime, UUID]:
    try:
        found_at, id = place.split("~")
        return datetime.fromisoformat(found_at), UUID(id)
    except ValueError:
        raise AppError(422, "invalid_input", "This part of the list doesn't exist.") from None


async def unread(db: AsyncSession) -> int:
    return await db.scalar(select(func.count()).select_from(Change).where(Change.read_at.is_(None)))


async def ignored(db: AsyncSession, now: datetime) -> int:
    """How many AI has ignored lately."""
    lately = (Change.verdict == "ignored", Change.found_at > now - LATELY)
    return await db.scalar(select(func.count()).select_from(Change).where(*lately))


async def get(db: AsyncSession, id: UUID) -> Change:
    """With its texts."""
    change = await db.get(Change, id, options=[selectinload(Change.texts)])
    if change is None:
        raise _gone()
    return change


async def mark_read(db: AsyncSession, id: UUID | None, now: datetime) -> None:
    """One change, or all of them."""
    if id and await db.get(Change, id) is None:
        raise _gone()
    change = update(Change).where(Change.read_at.is_(None))
    if id:
        change = change.where(Change.id == id)
    if (await db.execute(change.values(read_at=now))).rowcount:
        await tell(db, "change", id)


def _gone() -> AppError:
    return AppError(404, "not_found", "This change doesn't exist any more.")


class Latest(NamedTuple):
    change: Change
    before: str  # the start of the first text that changed
    after: str


async def latest(db: AsyncSession, watches: Collection[UUID]) -> dict[UUID, Latest]:
    """The last change of each of these watches."""
    last = (
        select(Change.id)
        .where(Change.watch_id.in_(watches), Change.verdict != "ignored")
        .ext(distinct_on(Change.watch_id))
        .order_by(Change.watch_id, Change.found_at.desc(), Change.id.desc())
    )
    starts = (func.left(ChangedText.before, START), func.left(ChangedText.after, START))
    query = select(Change, *starts).join(ChangedText).where(Change.id.in_(last), ChangedText.position == 0)
    return {row[0].watch_id: Latest(*row) for row in await db.execute(query)}
