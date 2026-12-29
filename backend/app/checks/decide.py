"""What do these readings mean? Nothing here loads a page or saves anything."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from app.checks.rules import LOOKS, SEES, Outcome, Rule, Verdict, judge, look, lost_of
from app.pages.reading import Reading, Target
from app.pages.shots import Shot, alike
from app.pictures.compare import calm

ANY_CHANGE = Rule()
# What keeps a part from being compared. The user is shown the first of these.
MISSING = ("area_missing", "value_missing", "entry_missing")
TROUBLES = (*MISSING, "part_covered", "not_loaded", "part_moves")


@dataclass(frozen=True)
class AreaBefore:
    id: UUID
    name: str
    text: str | None  # None: never read
    may_disappear: bool
    rule: Rule = ANY_CHANGE
    known: dict[str, Any] | None = None  # what the rule remembers
    picture: bytes | None = None  # what it's compared with, if the rule is about how it looks

    def target(self, selector: str | None, exact: bool, box: Sequence[int] | None = None) -> Target:
        if self.rule.code in SEES:
            kind = "image" if self.rule.code == "replaced" else "seen"
            box = tuple(box) if box else None
            first = self.picture is None
            return Target(selector, exact, box=box, shot=kind, first=first, level=self.rule.wanted)
        tracked = self.rule.code == "gone"
        lost = lost_of(self.known) if tracked else None
        return Target(selector, exact, look=self.rule.code in LOOKS, track=tracked, lost=lost)

    def is_same(self, reading: Reading) -> bool:
        """Whether that's what was there at the last check. How it looks is another question."""
        if self.rule.code in SEES:
            return True
        if self.text is None or (reading.text or "") != self.text:
            return False
        if self.rule.code == "gone":
            return self.known["seen"] == reading.seen
        return self.rule.code not in LOOKS or self.known["pictures"] == list(reading.pictures)

    def looks_same(self, shot: Shot, earlier: Shot | None = None) -> bool:
        """Whether there's nothing new about it, so that one look is enough. `earlier`: before the page was
        loaded once more."""
        if self.picture is None or not self.known:
            kind = "image" if self.rule.code == "replaced" else "seen"
            return bool(earlier and earlier.image) and alike(kind, earlier, shot, calm(self.rule.wanted))
        browser = self.known.get("browser", "")
        verdict = look(self.rule, self.name, self.picture, self.known, shot, browser=browser)
        return not (verdict.outcome or verdict.keep_shot or verdict.trouble)


@dataclass(frozen=True)
class ChangedArea:
    id: UUID
    name: str
    outcome: Outcome


@dataclass
class Decision:
    changed: list[ChangedArea] = field(default_factory=list)  # what is worth telling first
    troubles: dict[UUID, str] = field(default_factory=dict)  # a problem, not a change. One of TROUBLES
    new_texts: dict[UUID, str] = field(default_factory=dict)
    known: dict[UUID, dict[str, Any]] = field(default_factory=dict)  # what the rules remember now
    new_shots: dict[UUID, Shot] = field(default_factory=dict)  # what the next ones are compared with
    # Something is gone, or looks different. Before believing that, load the page once more.
    look_again: bool = False

    @property
    def missing(self) -> list[UUID]:
        return [id for id, code in self.troubles.items() if code in MISSING]

    @property
    def problem(self) -> tuple[str, list[UUID]] | None:
        """The one to show, and which parts have it."""
        if not self.troubles:
            return None
        code = min(self.troubles.values(), key=TROUBLES.index)
        return code, [id for id, other in self.troubles.items() if other == code]


def decide(
    areas: Sequence[AreaBefore],
    readings: Sequence[Reading],
    earlier: Sequence[Reading] | None = None,
    *,
    browser: str = "",
) -> Decision:
    """`earlier` is what was there a moment ago, if the page has been loaded once more. `browser` is the
    version of the one that has made the pictures."""
    decision = Decision()
    for i, (area, reading) in enumerate(zip(areas, readings, strict=True)):
        is_picture = area.rule.code in SEES
        is_missing = reading.text is None or (is_picture and reading.shot is None)
        if is_missing and _is_problem(area, reading):
            decision.troubles[area.id] = reading.missing_as
            decision.look_again = True
            continue
        if is_picture:
            if area.text is None:
                decision.new_texts[area.id] = ""
            if not is_missing:
                before = earlier[i].shot if earlier else None
                known = (area.picture, area.known, reading.shot)
                verdict = look(area.rule, area.name, *known, earlier=before, browser=browser)
                _take_over(decision, area, verdict)
                if verdict.keep_shot:
                    decision.new_shots[area.id] = reading.shot
            continue
        verdict = judge(area.rule, area.name, area.text, area.known, reading)
        _take_over(decision, area, verdict)
        if (text := reading.text or "") != area.text:
            decision.new_texts[area.id] = text
    decision.changed.sort(key=lambda changed: ("yes", "ai", "no").index(changed.outcome.decides))
    return decision


def _take_over(decision: Decision, area: AreaBefore, verdict: Verdict) -> None:
    decision.look_again |= verdict.look_again
    if verdict.known or not verdict.trouble:
        decision.known[area.id] = verdict.known
    if verdict.trouble:
        decision.troubles[area.id] = verdict.trouble
        return
    if verdict.outcome:
        decision.changed.append(ChangedArea(area.id, area.name, verdict.outcome))


def _is_problem(area: AreaBefore, reading: Reading) -> bool:
    """Not found. For someone who waits for it to disappear that's news, if it's certain."""
    from_api = reading.missing_as != "area_missing"
    if area.rule.code == "gone" or (from_api and reading.unsure):
        return reading.unsure
    return not area.may_disappear
