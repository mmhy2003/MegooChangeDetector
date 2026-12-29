import re
from datetime import datetime, time
from typing import Annotated, Any, Literal, TypedDict
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    PlainSerializer,
    StringConstraints,
    model_validator,
    with_config,
)

from app.changes.schemas import LastChange
from app.checks.numbers import Point
from app.checks.problems import ProblemOut
from app.checks.rules import NEEDS_NUMBER, NEEDS_WORD, SEES, RuleCode, plain
from app.errors import AppError
from app.fetching.request import RequestIn
from app.pages.loading import WIDTH
from app.pages.shots import TALLEST, TALLEST_PAGE
from app.pages.step import Step
from app.pictures.compare import LEVELS

MOST_AREAS = 20
MOST_STEPS = 20
SMALLEST_BOX = 16  # pixels each way
SHORTEST_INTERVAL = 5
LONGEST_URL = 2000


def usable_address(typed: str) -> str:
    """The address of a web page, the way people type it: "example.com" is enough."""
    unusable = AppError(422, "unusable_address", "That isn't the address of a web page.")
    url = typed.strip()
    # "localhost:8080" has no scheme, but "javascript:" does.
    if not re.match(r"[a-zA-Z][a-zA-Z0-9+.-]*:(?!\d)", url):
        url = f"https://{url}"
    if len(url) > LONGEST_URL or re.search(r"[\s\x00-\x1f\x7f]", url):
        raise unusable
    try:
        parts = urlsplit(url)
        _ = parts.port  # raises if it isn't a number
    except ValueError:
        raise unusable from None
    if parts.scheme.lower() not in ("http", "https") or not parts.hostname:
        raise unusable
    return url


def _tidy_tags(tags: list[str]) -> list[str]:
    tidy: dict[str, str] = {}
    for tag in (t.strip() for t in tags):
        if tag:
            tidy.setdefault(tag.casefold(), tag)
    return list(tidy.values())


def _often_enough(minutes: int) -> int:
    if minutes < SHORTEST_INTERVAL:
        raise AppError(422, "too_often", f"Check every {SHORTEST_INTERVAL} minutes at most.")
    return minutes


Name = Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)]
Tag = Annotated[str, StringConstraints(max_length=30)]
Day = Annotated[int, Field(ge=0, le=6)]
Clock = Annotated[time, PlainSerializer(lambda t: t.strftime("%H:%M"), when_used="json")]


Key = Annotated[str, StringConstraints(max_length=2000)]
_exactly = with_config(ConfigDict(extra="forbid"))
# One step on the way to a value, see fetching/values.py.
ByName = _exactly(TypedDict("ByName", {"name": Key}))
ByPlace = _exactly(TypedDict("ByPlace", {"at": Annotated[int, Field(ge=0, le=2_000_000)]}))
ById = _exactly(TypedDict("ById", {"by": Key, "is": Key}))


Path = Annotated[list[ByName | ByPlace | ById], Field(max_length=200)]
ShowAs = Literal["text", "picture", "video", "sound"]


class AreaIn(BaseModel):
    id: UUID | None = None  # of an area that stays
    name: Annotated[Name, Field(min_length=1)]
    selector: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)] | None
    exact: bool = False  # picked on the page, so it has to match one element
    may_disappear: bool = False
    rule: RuleCode = "changes"  # when to tell about it
    wanted: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] | None = None
    point: Point | None = None  # how the page writes decimals
    box: list[int] | None = None  # x, y, width and height, if it was drawn on the page
    # Only for an API. The first is the way to the value, and [] everything
    path: Path | None = None
    new_by: Key | None = None
    show_as: ShowAs = "text"

    @model_validator(mode="after")
    def _is_somewhere(self):
        if self.box is not None and not (
            self.selector is None and self.rule == "looks" and _fits_on_a_page(self.box)
        ):
            raise AppError(422, "unusable_box", "This box can't be watched. Draw it again.")
        if self.rule in SEES and self.selector is None and self.box is None and self.path is None:
            advice = "The whole page can't be compared as a picture. Choose a part of it, or draw a box."
            raise AppError(422, "needs_a_part", advice)
        return self

    @model_validator(mode="after")
    def _knows_what_to_look_for(self):
        if self.rule in NEEDS_WORD:
            if not plain(self.wanted or ""):
                raise AppError(422, "word_missing", "Say which word.")
        elif self.rule == "becomes":
            if self.wanted not in ("true", "false"):
                raise AppError(422, "word_missing", "Say whether it has to become true or false.")
        elif self.rule in NEEDS_NUMBER:
            if not re.fullmatch(r"-?[0-9]{1,15}(\.[0-9]{1,6})?", self.wanted or ""):
                raise AppError(422, "number_missing", "Say which number.")
        elif self.rule == "looks":
            self.wanted = self.wanted or "clearly"
            if self.wanted not in LEVELS:
                raise AppError(422, "unknown_level", "Say how much has to change.")
        else:
            self.wanted = None
        if self.rule not in NEEDS_NUMBER:
            self.point = None
        return self


def _fits_on_a_page(box: list[int]) -> bool:
    if len(box) != 4:
        return False
    x, y, width, height = box
    is_large_enough = width >= SMALLEST_BOX and height >= SMALLEST_BOX
    is_inside = x >= 0 and y >= 0 and x + width <= WIDTH and y + height <= TALLEST_PAGE
    return is_large_enough and is_inside and height <= TALLEST


def _some_areas(areas: list[AreaIn]) -> list[AreaIn]:
    if not areas:
        raise AppError(422, "no_areas", "Choose at least one part of the page.")
    if len(areas) > MOST_AREAS:
        raise AppError(422, "too_many_areas", f"Choose at most {MOST_AREAS} parts of the page.")
    return areas


def some_steps(steps: list[Step]) -> list[Step]:
    if len(steps) > MOST_STEPS:
        raise AppError(422, "too_many_steps", f"A page can have at most {MOST_STEPS} steps.")
    return steps


class _Settings(BaseModel):
    @model_validator(mode="after")
    def _both_hours_or_none(self):
        if (self.active_from is None) != (self.active_to is None):
            raise ValueError("active hours need a start and an end")
        return self


class WatchIn(_Settings):
    kind: Literal["page", "api"] = "page"
    request: RequestIn | None = None  # only for an API
    look_id: UUID | None = None  # the answer in which its values were chosen
    url: Annotated[str, AfterValidator(usable_address)]
    name: Name = ""
    areas: Annotated[list[AreaIn], AfterValidator(_some_areas)]
    steps: Annotated[list[Step], AfterValidator(some_steps)] = []
    tags: Annotated[list[Tag], AfterValidator(_tidy_tags)] = []
    every_minutes: Annotated[int, Field(le=60 * 24 * 365), AfterValidator(_often_enough)] = 60
    active_from: Clock | None = None
    active_to: Clock | None = None
    active_days: Annotated[list[Day], AfterValidator(lambda days: sorted(set(days)))] = []
    loading: Literal["automatic", "quick", "browser"] = "automatic"
    push: bool | None = None
    telegram: bool | None = None
    login_id: UUID | None = None
    wish: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = ""
    ai_off: bool = False
    ai_model_id: UUID | None = None


class WatchChange(_Settings):
    """Only what was sent is changed."""

    kind: Literal["page", "api"] = "page"  # that can't be changed
    request: RequestIn | None = None
    look_id: UUID | None = None
    url: Annotated[str, AfterValidator(usable_address)] = ""
    name: Name = ""
    areas: Annotated[list[AreaIn], AfterValidator(_some_areas)] = []
    steps: Annotated[list[Step], AfterValidator(some_steps)] = []
    tags: Annotated[list[Tag], AfterValidator(_tidy_tags)] = []
    every_minutes: Annotated[int, Field(le=60 * 24 * 365), AfterValidator(_often_enough)] = 60
    active_from: Clock | None = None
    active_to: Clock | None = None
    active_days: Annotated[list[Day], AfterValidator(lambda days: sorted(set(days)))] = []
    loading: Literal["automatic", "quick", "browser"] = "automatic"
    push: bool | None = None
    telegram: bool | None = None
    login_id: UUID | None = None
    wish: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = ""
    ai_off: bool = False
    ai_model_id: UUID | None = None


class ManyIn(BaseModel):
    """One action for many watches."""

    ids: Annotated[list[UUID], Field(min_length=1, max_length=500)]
    action: Literal["pause", "resume", "check", "delete", "add_tag", "remove_tag"]
    tag: Tag | None = None


class ManyOut(BaseModel):
    done: int
    left_out: list[str]  # which, and why, in sentences


class LoginName(BaseModel):
    id: UUID
    name: str
    state: Literal["new", "ready", "signed_out"]


class RequestOut(BaseModel):
    """Without any values."""

    method: str
    body: str
    headers: list[str]
    params: list[str]


class AreaOut(BaseModel):
    id: UUID
    name: str
    selector: str | None
    exact: bool
    may_disappear: bool
    rule: RuleCode
    wanted: str | None
    point: Point | None
    box: list[int] | None
    path: list[dict[str, Any]] | None
    new_by: str | None
    show_as: ShowAs
    address: str | None  # of a picture, a video or a sound
    picture_id: UUID | None  # what it's compared with, if it's about how it looks
    text: str | None
    now: str | None  # its state in words, such as "Not there"


class WatchOut(BaseModel):
    id: UUID
    kind: Literal["page", "api"]
    request: RequestOut | None
    can_be_opened: bool  # in the user's own browser
    name: str
    url: str
    tags: list[str]
    paused: bool
    created_at: datetime
    every_minutes: int
    active_from: Clock | None
    active_to: Clock | None
    active_days: list[int]
    loading: str
    push: bool | None
    telegram: bool | None
    login: LoginName | None
    wish: str
    ai_off: bool
    ai_model_id: UUID | None
    by_flaresolverr: bool  # the site only shows the page to its browser
    areas: list[AreaOut]
    steps: list[dict[str, Any]]
    steps_used: dict[str, datetime]  # by their place in the list
    last_checked_at: datetime | None
    next_check_at: datetime | None
    checking: bool
    picture_id: UUID | None
    problem: ProblemOut | None
    missing_areas: list[UUID]
    shortened: bool
    last_change: LastChange | None
