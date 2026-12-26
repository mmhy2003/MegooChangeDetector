from collections.abc import Collection
from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select, tuple_, update
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from app.changes.models import Change
from app.errors import AppError
from app.events import tell
from app.watches.models import Watch

AT_ONCE = 50


async def find(
    db: AsyncSession, before: str = "", watch: UUID | None = None
) -> tuple[list[tuple[Change, Watch]], str | None]:
    """Newest first, and where to go on."""
    query = select(Change, Watch).join(Watch).order_by(Change.found_at.desc(), Change.id.desc())
    if watch:
        query = query.where(Change.watch_id == watch)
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


async def get(db: AsyncSession, id: UUID) -> Change:
    change = await db.get(Change, id)
    if change is None:
        raise AppError(404, "not_found", "This change doesn't exist any more.")
    return change


async def mark_read(db: AsyncSession, id: UUID | None, now: datetime) -> None:
    """One change, or all of them."""
    if id:
        await get(db, id)
    change = update(Change).where(Change.read_at.is_(None))
    if id:
        change = change.where(Change.id == id)
    if (await db.execute(change.values(read_at=now))).rowcount:
        await tell(db, "change", id)


async def latest(db: AsyncSession, watches: Collection[UUID]) -> dict[UUID, Change]:
    """The last change of each of these watches."""
    query = (
        select(Change)
        .where(Change.watch_id.in_(watches))
        .ext(distinct_on(Change.watch_id))
        .order_by(Change.watch_id, Change.found_at.desc(), Change.id.desc())
    )
    return {change.watch_id: change for change in await db.scalars(query)}
