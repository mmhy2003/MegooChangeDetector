from datetime import datetime
from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel

from app.changes.difference import Part
from app.changes.models import Change
from app.pictures.models import Picture


class WatchName(BaseModel):
    id: UUID
    name: str


class ChangeListed(BaseModel):
    id: UUID
    watch: WatchName
    found_at: datetime
    read: bool
    description: str


class ChangeList(BaseModel):
    changes: list[ChangeListed]
    older: str | None  # give this as `before` for the next ones
    unread: int  # of all changes


class PartOut(BaseModel):
    kind: Literal["same", "removed", "added", "skipped"]
    text: str

    @classmethod
    def of(cls, part: Part) -> Self:
        return cls(kind=part.kind, text=part.text)


class TextOut(BaseModel):
    area_id: UUID | None
    name: str
    parts: list[PartOut]


class PictureOut(BaseModel):
    id: UUID
    width: int
    height: int
    boxes: dict[str, tuple[int, int, int, int]]

    @classmethod
    def of(cls, picture: Picture | None) -> Self | None:
        return picture and cls.model_validate(picture, from_attributes=True)


class ChangeOut(ChangeListed):
    url: str
    texts: list[TextOut]
    before_picture: PictureOut | None
    after_picture: PictureOut | None


class LastChange(BaseModel):
    """What the list of watches shows about the latest change."""

    id: UUID
    found_at: datetime
    read: bool
    before: str

    @classmethod
    def of(cls, change: Change | None) -> Self | None:
        if change is None:
            return None
        before = change.texts[0].before[:200] if change.texts else ""
        return cls(id=change.id, found_at=change.found_at, read=change.read_at is not None, before=before)
