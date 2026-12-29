import time
from collections.abc import Collection, Iterator
from datetime import datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import sqlalchemy
from sqlalchemy import ColumnElement, and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.changes.models import Change, ChangedText
from app.config import get_settings
from app.pages.models import Preview
from app.pages.reading import Box
from app.pictures.models import Picture
from app.watches.models import Area, Watch


def folder() -> Path:
    return get_settings().pictures_folder


def path(id: UUID) -> Path:
    return folder() / f"{id}.jpg"


def read(id: UUID | None) -> bytes | None:
    """None if there's none, or if its file is gone. Then it's as if there never was one."""
    try:
        return path(id).read_bytes() if id else None
    except OSError:
        return None


async def save(
    db: AsyncSession, jpeg: bytes, size: tuple[int, int], boxes: dict[str, Box], now: datetime
) -> Picture:
    """If the transaction is undone, the file stays until the daily clean-up."""
    picture = Picture(id=uuid4(), width=size[0], height=size[1], boxes=boxes, taken_at=now)
    path(picture.id).write_bytes(jpeg)
    db.add(picture)
    await db.flush()
    return picture


async def delete(db: AsyncSession, ids: Collection[UUID]) -> None:
    await db.execute(sqlalchemy.delete(Picture).where(Picture.id.in_(ids)))
    for id in ids:
        path(id).unlink(missing_ok=True)


def unused() -> ColumnElement[bool]:
    """That nothing refers to a picture."""

    def in_changes(table: type[Change] | type[ChangedText]) -> ColumnElement[bool]:
        ours = or_(table.before_picture_id == Picture.id, table.after_picture_id == Picture.id)
        return select(table.id).where(ours).exists()

    in_area = or_(Area.picture_id == Picture.id, Area.doubted_picture_id == Picture.id)
    return and_(
        ~in_changes(Change),
        ~in_changes(ChangedText),
        ~select(Watch.id).where(Watch.picture_id == Picture.id).exists(),
        ~select(Area.id).where(in_area).exists(),
        ~select(Preview.id).where(Preview.picture_id == Picture.id).exists(),
    )


async def forget_if_unused(db: AsyncSession, id: UUID) -> bool:
    """The caller removes the file, once this has been saved."""
    result = await db.execute(sqlalchemy.delete(Picture).where(Picture.id == id, unused()))
    return result.rowcount == 1


def old_files(age: timedelta) -> Iterator[Path]:
    before = time.time() - age.total_seconds()
    return (file for file in folder().iterdir() if file.stat().st_mtime < before)
