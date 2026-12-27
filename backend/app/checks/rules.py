"""When a part of a page is worth telling about. Nothing here loads a page or saves anything."""

import re
import unicodedata
from collections.abc import Collection, Sequence
from dataclasses import asdict, dataclass
from decimal import Decimal
from hashlib import sha256
from typing import Any, Literal

from app.checks.numbers import Point, numbers_in
from app.pages.reading import LONGEST_TEXT, Lost, Reading

RuleCode = Literal[
    "changes",  # the text changes
    "contains",  # a word is there that wasn't
    "lacks",  # a word isn't there any more
    "below",
    "above",
    "gone",  # it disappears or comes back
    "added",  # something new in a list
    "word",  # something new in a list, with a word
    "picture",  # a picture appears in it
    "appears",  # something appears in an empty place
]
NEEDS_WORD = ("contains", "lacks", "word")
NEEDS_NUMBER = ("below", "above")
LOOKS = ("gone", "picture", "appears")  # the text alone doesn't tell. These need the browser

MOST_LINES = 5000  # that a list remembers
SHORT = 60  # characters

# What a rule remembers from check to check. It's saved as JSON.
type Known = dict[str, Any]


@dataclass(frozen=True)
class Rule:
    code: RuleCode = "changes"
    wanted: str | None = None  # the word, or the number
    point: Point | None = None  # how the page writes decimals


@dataclass(frozen=True)
class Outcome:
    """Something is different."""

    decides: Literal["ai", "yes", "no"]  # who says whether to tell: AI (or always, without it), or the rule
    before: str
    after: str
    said: str | None = None  # the sentence, if before and after don't say it
    reason: str | None = None  # why not, for "no"


@dataclass(frozen=True)
class Verdict:
    outcome: Outcome | None
    known: Known
    look_again: bool = False  # something is gone. Before believing that, load the page once more


def judge(rule: Rule, name: str, text: str | None, known: Known | None, reading: Reading) -> Verdict:
    """`text` and `known` are from the last check, None if there was none. Something missing has no text."""
    before, after = text or "", reading.text or ""
    emptied = bool(before) and not after
    match rule.code:
        case "below" | "above":
            verdict = _number(rule, name, before, known, reading.text)
        case "gone":
            verdict = _presence(name, before, known, reading)
        case "added" | "word":
            verdict = _entries(rule, name, known, after)
        case "picture" | "appears":
            verdict = _appearing(rule, name, before, known, reading)
        case "contains" | "lacks":
            verdict = _word(rule, name, before, known, reading.text)
        case _:
            # Areas from before there were rules have a text, but remember nothing.
            is_new = text is not None and before != after
            verdict = Verdict(Outcome("ai", before, after) if is_new else None, {})
    return Verdict(verdict.outcome, verdict.known, verdict.look_again or emptied)


def _word(rule: Rule, name: str, before: str, known: Known | None, after: str | None) -> Verdict:
    """It remembers whether the word was there, also while there's no text at all."""
    if rule.code == "contains" and not after:
        return Verdict(None, known or {"had": False})
    is_there = has(after or "", rule.wanted)
    now = {"had": is_there}
    if known is None or known["had"] == is_there or is_there != (rule.code == "contains"):
        return Verdict(None, now)
    said = f"{name}: “{rule.wanted}” {'is there now' if is_there else "isn't there any more"}"
    return Verdict(Outcome("yes", before, after or "", said), now)


# Numbers


def _number(rule: Rule, name: str, before: str, known: Known | None, after: str | None) -> Verdict:
    """It remembers the last number, also while there is none."""
    if after is None:
        return Verdict(None, known or {})  # it may disappear, so just wait
    found = numbers_in(after, rule.point)
    last = known.get("number") if known else None
    if len(found) != 1:
        now = {**(known or {}), "unreadable": True}
        if last is None or known.get("unreadable"):
            return Verdict(None, now)
        what = "has several numbers now" if found else "has no number any more"
        said = f"{name} {what}: “{shorten(after)}”" if after else f"{name} is empty now"
        return Verdict(Outcome("yes", before, after, said), now, look_again=True)
    value = found[0].value
    shown = after if len(after) <= SHORT and "\n" not in after else str(value)
    now = {"number": str(value), "shown": shown}
    if known is None or (last is not None and Decimal(last) == value):
        return Verdict(None, now)

    def is_beyond(number: Decimal) -> bool:
        limit = Decimal(rule.wanted)
        return number < limit if rule.code == "below" else number > limit

    is_there = is_beyond(value)
    if is_there and (last is None or not is_beyond(Decimal(last))):
        change = f"{known['shown']} → {shown}" if last else shown
        said = f"{name}: {change}, {rule.code} {rule.wanted}"
        return Verdict(Outcome("yes", before, after, said), now)
    reason = f"was {rule.code} {rule.wanted} already" if is_there else f"isn't {rule.code} {rule.wanted}"
    return Verdict(Outcome("no", before, after, reason=f"{shown} {reason}"), now)


# There and not there


def _presence(name: str, before: str, known: Known | None, reading: Reading) -> Verdict:
    now: Known = {"seen": reading.seen, "ever": reading.seen}
    if reading.seen and reading.lost:
        lost = reading.lost
        now["lost"] = asdict(lost) | {"pictures": list(lost.pictures), "around": list(lost.around)}
    elif known:
        now |= {"lost": known.get("lost"), "ever": known["ever"]}
    if known is None or known["seen"] == reading.seen:
        return Verdict(None, now)
    if reading.seen:
        said = f"{name} is back" if known["ever"] else f"{name} is there now"
        return Verdict(Outcome("yes", "", reading.text or "", said), now)
    return Verdict(Outcome("yes", before, "", f"{name} is gone"), now, look_again=True)


def lost_of(known: Known | None) -> Lost | None:
    """What it was when it was last seen."""
    lost = known and known.get("lost")
    return lost and Lost(**lost | {name: tuple(lost[name]) for name in ("pictures", "around")})


# Lists


def _entries(rule: Rule, name: str, known: Known | None, after: str) -> Verdict:
    """An entry that is gone for a while isn't new when it's back."""
    if len(after) >= LONGEST_TEXT:
        after = after[: after.rfind("\n") + 1].rstrip(
            "\n"
        )  # the last line was cut, each time at another place
    lines = list(dict.fromkeys(after.split("\n"))) if after else []
    marks = [_mark(line) for line in lines]
    before = known["lines"] if known else []
    here = set(marks)
    older = [mark for mark in before if mark not in here]
    room = max(0, MOST_LINES - len(marks))
    now = {"lines": older[len(older) - room :] + marks if room else marks}
    if known is None:
        return Verdict(None, now)
    seen = set(before)
    new = [line for line, mark in zip(lines, marks, strict=True) if mark not in seen]
    if rule.code == "word":
        new = [line for line in new if has(line, rule.wanted)]
    if not new:
        return Verdict(None, now)
    return Verdict(Outcome("yes" if rule.code == "word" else "ai", "", "\n".join(new), _new(name, new)), now)


def _mark(line: str) -> str:
    return sha256(line.encode()).hexdigest()[:16]


def _new(name: str, lines: Sequence[str]) -> str:
    start = f"New in {name}" if len(lines) == 1 else f"{len(lines)} new in {name}"
    return f"{start}: “{shorten(lines[0])}”"


# Something appears


def _appearing(rule: Rule, name: str, before: str, known: Known | None, reading: Reading) -> Verdict:
    """What comes back has appeared again. In a list only after two checks, because a page can load half."""
    now: Known = {"pictures": list(reading.pictures)}
    if known is None:
        return Verdict(None, now)
    lost_pictures = bool(known["pictures"]) and not reading.pictures
    after = reading.text or ""
    earlier: list[str] = []
    if rule.code == "picture":
        now["earlier"], earlier = known["pictures"], known.get("earlier", [])
    if count := _new_pictures(known["pictures"], reading.pictures, earlier):
        said = f"A picture appeared in {name}" if count == 1 else f"{count} pictures appeared in {name}"
        return Verdict(Outcome("yes", before, after, said), now)
    if rule.code == "appears" and after:
        seen = set(before.split("\n"))
        new = [line for line in after.split("\n") if line not in seen]
        if new:
            return Verdict(Outcome("ai", "", "\n".join(new), _new(name, new)), now)
    return Verdict(None, now, look_again=lost_pictures)


def _new_pictures(before: Collection[str], after: Collection[str], earlier: Collection[str]) -> int:
    new = set(after) - set(before) - set(earlier)
    if before and len(new) == len(after) == len(before):
        return 0  # sites give their images new addresses with an update
    return len(new)


# Words for people


def now(rule: Rule, text: str | None, known: Known | None) -> str | None:
    """What to show as the state of a part. None: it hasn't been read."""
    if text is None or known is None:
        return text
    if rule.code == "gone":
        return ("There" + (f": {text}" if text else "")) if known.get("seen") else "Not there"
    if not text and (count := len(known.get("pictures", ()))):
        return "1 picture" if count == 1 else f"{count} pictures"
    return text


def shorten(text: str) -> str:
    text = text.replace("\n", " ")
    return text if len(text) <= SHORT else text[: SHORT - 1] + "…"


def has(text: str, word: str) -> bool:
    return plain(word) in plain(text)


def plain(text: str) -> str:
    """Without case, accents and Arabic vowel signs."""
    letters = (c for c in unicodedata.normalize("NFKD", text) if not unicodedata.category(c).startswith("M"))
    return re.sub(r"\s+", " ", "".join(letters).casefold()).strip()
