from collections.abc import Collection
from datetime import datetime
from pathlib import Path
from uuid import UUID, uuid4

import sqlalchemy
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.pages.reading import Box
from app.pictures.models import Picture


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
