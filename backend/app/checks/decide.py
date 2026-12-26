"""What do these readings mean? Nothing here loads a page or saves anything."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from uuid import UUID

from app.pages.reading import Reading


@dataclass(frozen=True)
class AreaBefore:
    id: UUID
    name: str
    text: str | None  # None: never read
    may_disappear: bool


@dataclass(frozen=True)
class ChangedArea:
    id: UUID
    name: str
    before: str
    after: str


@dataclass
class Decision:
    changed: list[ChangedArea] = field(default_factory=list)
    missing: list[UUID] = field(default_factory=list)  # a problem, not a change
    new_texts: dict[UUID, str] = field(default_factory=dict)
    # Something is gone. Before believing that, load the page once more.
    look_again: bool = False


def decide(areas: Sequence[AreaBefore], readings: Sequence[Reading]) -> Decision:
    decision = Decision()
    for area, reading in zip(areas, readings, strict=True):
        text = reading.text
        if text is None:
            if not area.may_disappear:
                decision.missing.append(area.id)
                decision.look_again = True
                continue
            text = ""
        if text == area.text:
            continue
        decision.new_texts[area.id] = text
        if area.text is None:
            continue  # read for the first time
        decision.changed.append(ChangedArea(area.id, area.name, area.text, text))
        if text == "":
            decision.look_again = True
    return decision
