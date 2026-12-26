import time
from collections.abc import Collection, Iterator
from datetime import datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import sqlalchemy
from sqlalchemy import ColumnElement, and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.changes.models import Change
from app.config import get_settings
from app.pages.models import Preview
from app.pages.reading import Box
from app.pictures.models import Picture
from app.watches.models import Watch


def folder() -> Path:
    return get_settings().pictures_folder


def path(id: UUID) -> Path:
    return folder() / f"{id}.jpg"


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
    changes = or_(Change.before_picture_id == Picture.id, Change.after_picture_id == Picture.id)
    return and_(
        ~select(Change.id).where(changes).exists(),
        ~select(Watch.id).where(Watch.picture_id == Picture.id).exists(),
        ~select(Preview.id).where(Preview.picture_id == Picture.id).exists(),
    )


async def forget_if_unused(db: AsyncSession, id: UUID) -> bool:
    """The caller removes the file, once this has been saved."""
    result = await db.execute(sqlalchemy.delete(Picture).where(Picture.id == id, unused()))
    return result.rowcount == 1


def old_files(age: timedelta) -> Iterator[Path]:
    before = time.time() - age.total_seconds()
    return (file for file in folder().iterdir() if file.stat().st_mtime < before)
