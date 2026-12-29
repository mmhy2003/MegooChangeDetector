from collections.abc import Collection, Sequence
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
from app.watches.models import Area, Watch

AT_ONCE = 50
START = 200  # characters
LATELY = timedelta(days=7)
# What the user hasn't corrected
IGNORED = (Change.verdict == "ignored") & Change.feedback.is_(None)


async def find(
    db: AsyncSession, before: str = "", watch: UUID | None = None, ignored: bool = False
) -> tuple[list[tuple[Change, Watch]], str | None]:
    """Newest first, and where to go on."""
    query = select(Change, Watch).join(Watch).order_by(Change.found_at.desc(), Change.id.desc())
    if watch:
        query = query.where(Change.watch_id == watch)
    else:
        query = query.where(IGNORED if ignored else ~IGNORED)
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
    """How many were ignored lately."""
    lately = (IGNORED, Change.found_at > now - LATELY)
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


def correction_for(change: Change) -> str | None:
    """What the user could say about AI's decision. Without a wish, AI doesn't decide anything."""
    if not change.wish or change.decided_by != "ai":
        return None
    return {"alert": "not_useful", "ignored": "should_have_told"}.get(change.verdict)


async def correct(db: AsyncSession, id: UUID, feedback: str | None, now: datetime) -> Change:
    """Tells AI's next questions that it was wrong. None takes that back."""
    change = await db.get(Change, id, options=[selectinload(Change.texts)], with_for_update=True)
    if change is None:
        raise _gone()
    if feedback not in (None, correction_for(change)):
        raise AppError(409, "nothing_to_correct", "AI didn't decide that about this change.")
    change.feedback, change.feedback_at = feedback, now if feedback else None
    if feedback == "should_have_told":
        after = {text.area_id: text.after for text in change.texts}
        for area in await db.scalars(select(Area).where(Area.id.in_(after))):
            if area.text == after[area.id]:
                area.told = area.text  # now they know
    await tell(db, "change", id)
    return change


async def corrections(db: AsyncSession, change: Change, most: int) -> Sequence[Change]:
    """The newest ones for the same watch and wish, with their texts, oldest first."""
    same = (Change.watch_id == change.watch_id, Change.wish == change.wish, Change.id != change.id)
    query = select(Change).where(*same, Change.feedback.is_not(None)).order_by(Change.feedback_at.desc())
    return (await db.scalars(query.limit(most).options(selectinload(Change.texts)))).all()[::-1]


def _gone() -> AppError:
    return AppError(404, "not_found", "This change doesn't exist any more.")


class Latest(NamedTuple):
    change: Change
    before: str  # the start of the first text that changed
    after: str
    said: str | None
    picture_id: UUID | None  # how it looks after it


async def latest(db: AsyncSession, watches: Collection[UUID]) -> dict[UUID, Latest]:
    """The last change of each of these watches."""
    last = (
        select(Change.id)
        .where(Change.watch_id.in_(watches), ~IGNORED)
        .ext(distinct_on(Change.watch_id))
        .order_by(Change.watch_id, Change.found_at.desc(), Change.id.desc())
    )
    starts = (func.left(ChangedText.before, START), func.left(ChangedText.after, START))
    more = (ChangedText.said, ChangedText.after_picture_id)
    query = (
        select(Change, *starts, *more).join(ChangedText).where(Change.id.in_(last), ChangedText.position == 0)
    )
    return {row[0].watch_id: Latest(*row) for row in await db.execute(query)}
