"""What do these readings mean? Nothing here loads a page or saves anything."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from app.checks.rules import LOOKS, Outcome, Rule, judge, lost_of
from app.pages.reading import Reading, Target

ANY_CHANGE = Rule()


@dataclass(frozen=True)
class AreaBefore:
    id: UUID
    name: str
    text: str | None  # None: never read
    may_disappear: bool
    rule: Rule = ANY_CHANGE
    known: dict[str, Any] | None = None  # what the rule remembers

    def target(self, selector: str | None, exact: bool) -> Target:
        tracked = self.rule.code == "gone"
        lost = lost_of(self.known) if tracked else None
        return Target(selector, exact, look=self.rule.code in LOOKS, track=tracked, lost=lost)

    def is_same(self, reading: Reading) -> bool:
        """Whether that's what was there at the last check."""
        if self.text is None or (reading.text or "") != self.text:
            return False
        if self.rule.code == "gone":
            return self.known["seen"] == reading.seen
        return self.rule.code not in LOOKS or self.known["pictures"] == list(reading.pictures)


@dataclass(frozen=True)
class ChangedArea:
    id: UUID
    name: str
    outcome: Outcome


@dataclass
class Decision:
    changed: list[ChangedArea] = field(default_factory=list)  # what is worth telling first
    missing: list[UUID] = field(default_factory=list)  # a problem, not a change
    new_texts: dict[UUID, str] = field(default_factory=dict)
    known: dict[UUID, dict[str, Any]] = field(default_factory=dict)  # what the rules remember now
    # Something is gone. Before believing that, load the page once more.
    look_again: bool = False


def decide(areas: Sequence[AreaBefore], readings: Sequence[Reading]) -> Decision:
    decision = Decision()
    for area, reading in zip(areas, readings, strict=True):
        if reading.text is None and _is_problem(area, reading):
            decision.missing.append(area.id)
            decision.look_again = True
            continue
        verdict = judge(area.rule, area.name, area.text, area.known, reading)
        decision.known[area.id] = verdict.known
        decision.look_again |= verdict.look_again
        if (text := reading.text or "") != area.text:
            decision.new_texts[area.id] = text
        if verdict.outcome:
            decision.changed.append(ChangedArea(area.id, area.name, verdict.outcome))
    decision.changed.sort(key=lambda changed: ("yes", "ai", "no").index(changed.outcome.decides))
    return decision


def _is_problem(area: AreaBefore, reading: Reading) -> bool:
    """Not found. For someone who waits for it to disappear that's news, if it's certain."""
    return reading.unsure if area.rule.code == "gone" else not area.may_disappear
