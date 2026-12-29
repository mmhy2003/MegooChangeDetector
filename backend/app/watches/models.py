from datetime import datetime, time
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, Integer, LargeBinary, String, Uuid
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.checks.rules import SEES, Rule, now
from app.db import Base


class Watch(Base):
    __tablename__ = "watch"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    kind: Mapped[str] = mapped_column(default="page", server_default="page")  # or api
    name: Mapped[str]
    url: Mapped[str]
    tags: Mapped[list[str]] = mapped_column(ARRAY(String))
    paused: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Goes up with every edit, so that a check that started before it isn't saved.
    version: Mapped[int] = mapped_column(default=1)

    every_minutes: Mapped[int]
    active_from: Mapped[time | None]
    active_to: Mapped[time | None]
    active_days: Mapped[list[int]] = mapped_column(ARRAY(Integer))

    # What gets the page ready before every check, see pages/step.py. And when each was last needed, by its
    # place in the list.
    steps: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, server_default="[]")
    steps_used: Mapped[dict[str, str]] = mapped_column(JSONB, default=dict, server_default="{}")
    # The last check would have looked twice, but couldn't without repeating a careful tap.
    doubtful: Mapped[bool] = mapped_column(default=False, server_default="false")

    # What it needs to see the page. A watch with a login always loads in the browser.
    login_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("login.id", ondelete="SET NULL", name="watch_login"), index=True
    )

    # Only for an API: how it's asked, see fetching/request.py, and what its last good answer looked like.
    request: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    request_values: Mapped[bytes | None] = mapped_column(LargeBinary)  # sealed
    shape: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))

    loading: Mapped[str]  # automatic, quick or browser
    loads_quickly: Mapped[bool | None]  # what was found to work, when loading is automatic

    # Alerts for this watch. None is "as in Settings".
    push: Mapped[bool | None]
    telegram: Mapped[bool | None]

    # What the user cares about, in their own words. "" is every change.
    wish: Mapped[str] = mapped_column(default="", server_default="")
    ai_off: Mapped[bool] = mapped_column(default=False, server_default="false")
    ai_model_id: Mapped[UUID | None] = mapped_column(  # None: the default one
        ForeignKey("ai_model.id", ondelete="SET NULL", name="watch_ai_model")
    )

    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The last good one. It becomes the "before" picture of the next change.
    picture_id: Mapped[UUID | None] = mapped_column(ForeignKey("picture.id", ondelete="SET NULL"))
    # Codes are in app/checks/problems.py.
    problem: Mapped[str | None]
    problem_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    problem_detail: Mapped[str | None]
    failures: Mapped[int] = mapped_column(default=0)
    missing_areas: Mapped[list[UUID]] = mapped_column(ARRAY(Uuid), default=list, server_default="{}")
    # A text was too long, and only its start is compared.
    shortened: Mapped[bool] = mapped_column(default=False, server_default="false")

    areas: Mapped[list["Area"]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True, order_by="Area.position", lazy="selectin"
    )

    @property
    def can_be_opened(self) -> bool:
        """Whether the user's own browser would show the same at its address."""
        request = self.request
        return not request or (request["method"] == "GET" and not request["headers"] + request["params"])


class Area(Base):
    """A part of the page that is watched, or a value in an API's answer."""

    __tablename__ = "area"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    watch_id: Mapped[UUID] = mapped_column(ForeignKey("watch.id", ondelete="CASCADE"), index=True)
    position: Mapped[int]
    name: Mapped[str]
    selector: Mapped[str | None]  # none is the whole page
    exact: Mapped[bool] = mapped_column(default=False, server_default="false")  # picked, see reading.Target
    # x, y, width and height of a box that was drawn on the page. Then there's no selector
    box: Mapped[list[int] | None] = mapped_column(JSONB(none_as_null=True))
    # The way to a value in an API's answer, see fetching/values.py. Then there's no selector either
    path: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB(none_as_null=True))
    # For a list in it: the name whose value tells whether an entry is new. "": anything in it. None: that is
    # settled when there are entries
    new_by: Mapped[str | None]
    # Of an API: text, picture, video or sound. All but a text are at an address, see fetching/media.py. It's
    # the one from the last check that found any
    show_as: Mapped[str] = mapped_column(default="text", server_default="text")
    address: Mapped[str | None]
    may_disappear: Mapped[bool]
    # When to tell about it, see checks/rules.py.
    rule: Mapped[str] = mapped_column(default="changes", server_default="changes")
    wanted: Mapped[str | None]  # the word, the number as "45.5", or how different: little, clearly or very
    point: Mapped[str | None]  # how the page writes decimals
    # What the rule remembers from the last check. None for areas from before there were rules, too.
    known: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    text: Mapped[str | None]  # the last good one. None until it has been read
    told: Mapped[str | None]  # what the user was last told about. Changes that AI ignored don't count
    # What it's compared with, if it's about how it looks: from the last change, or from the first check.
    picture_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("picture.id", ondelete="SET NULL", name="area_picture")
    )
    # How it looked in the last check, if that couldn't look twice, see Watch.doubtful.
    doubted_picture_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("picture.id", ondelete="SET NULL", name="area_doubted_picture")
    )
    doubted: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))

    def start_over(self) -> None:
        """What was there before says nothing any more. The next check is like the first one."""
        self.text = self.told = self.known = self.picture_id = self.address = None
        self.doubted = self.doubted_picture_id = None

    @property
    def tells(self) -> Rule:
        return Rule(self.rule, self.wanted, self.point)

    @property
    def now(self) -> str | None:
        """Its state, in words for the user."""
        if self.rule in SEES:
            return "Looks the same" if self.picture_id else None
        return now(self.tells, self.text, self.known)
