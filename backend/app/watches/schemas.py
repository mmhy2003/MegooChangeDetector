import re
from datetime import datetime, time
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import AfterValidator, BaseModel, Field, PlainSerializer, StringConstraints, model_validator

from app.changes.schemas import LastChange
from app.checks.numbers import Point
from app.checks.problems import ProblemOut
from app.checks.rules import NEEDS_NUMBER, NEEDS_WORD, RuleCode, plain
from app.errors import AppError
from app.pages.step import Step

MOST_AREAS = 20
MOST_STEPS = 20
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


class AreaIn(BaseModel):
    id: UUID | None = None  # of an area that stays
    name: Annotated[Name, Field(min_length=1)]
    selector: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)] | None
    exact: bool = False  # picked on the page, so it has to match one element
    may_disappear: bool = False
    rule: RuleCode = "changes"  # when to tell about it
    wanted: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] | None = None
    point: Point | None = None  # how the page writes decimals

    @model_validator(mode="after")
    def _knows_what_to_look_for(self):
        if self.rule in NEEDS_WORD:
            if not plain(self.wanted or ""):
                raise AppError(422, "word_missing", "Say which word.")
        elif self.rule in NEEDS_NUMBER:
            if not re.fullmatch(r"-?[0-9]{1,15}(\.[0-9]{1,6})?", self.wanted or ""):
                raise AppError(422, "number_missing", "Say which number.")
        else:
            self.wanted = None
        if self.rule not in NEEDS_NUMBER:
            self.point = None
        return self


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


class AreaOut(BaseModel):
    id: UUID
    name: str
    selector: str | None
    exact: bool
    may_disappear: bool
    rule: RuleCode
    wanted: str | None
    point: Point | None
    text: str | None
    now: str | None  # its state in words, such as "Not there"


class WatchOut(BaseModel):
    id: UUID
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
