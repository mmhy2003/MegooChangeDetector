from datetime import datetime
from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel

from app.changes.difference import Part
from app.pictures.models import Picture


class WatchName(BaseModel):
    id: UUID
    name: str


class ChangeListed(BaseModel):
    id: UUID
    watch: WatchName
    found_at: datetime
    read: bool
    description: str  # AI's sentence, if there is one
    highlight: str | None  # the new words in AI's sentence
    verdict: Literal["none", "waiting", "alert", "ignored", "failed"]  # AI's, see models.py
    decided_by: Literal["ai", "rule"] | None
    reason: str | None
    delivery: Literal["none", "waiting", "sent", "failed"]  # of its alerts


class ChangeList(BaseModel):
    changes: list[ChangeListed]
    older: str | None  # give this as `before` for the next ones
    unread: int  # of all changes
    ignored: int  # by AI, in the last days


class PartOut(BaseModel):
    kind: Literal["same", "removed", "added", "skipped"]
    text: str

    @classmethod
    def of(cls, part: Part) -> Self:
        return cls(kind=part.kind, text=part.text)


class PictureOut(BaseModel):
    id: UUID
    width: int
    height: int
    boxes: dict[str, tuple[int, int, int, int]]

    @classmethod
    def of(cls, picture: Picture | None) -> Self | None:
        return picture and cls.model_validate(picture, from_attributes=True)


class TextOut(BaseModel):
    area_id: UUID | None
    name: str
    only_new: bool  # there's nothing to compare it with, such as for a new entry of a list
    parts: list[PartOut]
    is_picture: (
        bool  # it's about how it looks. Then the pictures are missing only if they aren't kept any more
    )
    before_picture: PictureOut | None
    after_picture: PictureOut | None
    places: list[tuple[int, int, int, int]]  # where these two differ


Feedback = Literal["not_useful", "should_have_told"]


class FeedbackIn(BaseModel):
    feedback: Feedback | None  # None takes it back


class ChangeOut(ChangeListed):
    wish: str
    feedback: Feedback | None
    can_correct: bool
    kind: Literal["page", "api"]  # of the watch
    url: str | None  # None: it can't be opened in the user's own browser
    texts: list[TextOut]
    before_picture: PictureOut | None
    after_picture: PictureOut | None


class LastChange(BaseModel):
    """What the list of watches shows about the latest change."""

    id: UUID
    found_at: datetime
    read: bool
    # The start of the first area that changed
    before: str | None  # None: there's nothing to compare it with
    after: str
    picture_id: UUID | None = None  # of an API: what it looks like now
