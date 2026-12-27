from collections.abc import Sequence
from difflib import SequenceMatcher

from app.changes.difference import lines_of
from app.changes.models import ChangedText

SHORT = 60  # characters


def describe(changed: Sequence[ChangedText]) -> str:
    """A change in one sentence, for the list and for alerts."""
    others = len(changed) - 1
    return _one(changed[0]) + (f" and {others} more" if others else "")


def _one(text: ChangedText) -> str:
    if text.said:
        return text.said
    name, before, after = text.name, text.before, text.after
    if not before:
        return f"{name} appeared: “{_shorten(after)}”"
    if not after:
        return f"{name} is gone"
    if all(len(t) <= SHORT and "\n" not in t for t in (before, after)):
        return f"{name}: {before} → {after}"
    added, removed = _count_lines(before, after)
    counts = [f"{n} {what}" for n, what in ((added, "added"), (removed, "removed")) if n]
    return f"{name} changed: {', '.join(counts)}"


def _shorten(text: str) -> str:
    text = text.replace("\n", " ")
    return text if len(text) <= SHORT else text[: SHORT - 1] + "…"


def _count_lines(before: str, after: str) -> tuple[int, int]:
    old = [line.rstrip("\n") for line in lines_of(before)]
    new = [line.rstrip("\n") for line in lines_of(after)]
    added = removed = 0
    for kind, i1, i2, j1, j2 in SequenceMatcher(None, old, new).get_opcodes():
        if kind != "equal":
            removed += i2 - i1
            added += j2 - j1
    return added, removed
