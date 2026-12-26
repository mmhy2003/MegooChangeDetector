import re
from collections.abc import Iterator, Sequence
from difflib import SequenceMatcher
from typing import Literal, NamedTuple


class Part(NamedTuple):
    kind: Literal["same", "removed", "added", "skipped"]
    text: str  # for "skipped", how much


# Comparing by words takes long for long texts. Above this many pairs, a whole block counts as changed.
MOST_PAIRS = 4_000_000
LONG_STRETCH = 5  # lines
AROUND = 2  # unchanged lines shown before and after a change

_LINES = re.compile(r"[^\n]*\n|[^\n]+")
_WORDS = re.compile(r"\n|[^\S\n]+|\w+|[^\w\s]")


def lines_of(text: str) -> list[str]:
    return _LINES.findall(text)


def difference(before: str, after: str, *, skip: bool = True) -> list[Part]:
    """What was removed and added, by words. Long unchanged stretches are left out if `skip`."""
    parts = _tidy(_by_lines(lines_of(before), lines_of(after)))
    return list(_skip_long_stretches(parts)) if skip else parts


# A block that is the same on both sides, or what was there and what is there instead.
_Block = tuple[bool, str, str]


def _compare(
    before: Sequence[str], after: Sequence[str], careful: bool
) -> Iterator[tuple[bool, slice, slice]]:
    # When not careful, difflib ignores what occurs very often, which is much faster.
    matcher = SequenceMatcher(None, before, after, autojunk=not careful)
    for kind, i1, i2, j1, j2 in matcher.get_opcodes():
        yield kind == "equal", slice(i1, i2), slice(j1, j2)


def _by_lines(before: list[str], after: list[str]) -> Iterator[_Block]:
    for same, old, new in _compare(before, after, careful=False):
        was, now = "".join(before[old]), "".join(after[new])
        if same:
            yield True, was, now
        else:
            yield from _by_words(was, now)


def _by_words(was: str, now: str) -> Iterator[_Block]:
    before, after = _WORDS.findall(was), _WORDS.findall(now)
    if len(before) * len(after) > MOST_PAIRS:
        yield False, was, now
        return
    for same, old, new in _compare(before, after, careful=True):
        yield same, "".join(before[old]), "".join(after[new])


def _tidy(blocks: Iterator[_Block]) -> list[Part]:
    joined: list[_Block] = []
    for block in blocks:
        same, was, now = block
        if joined and joined[-1][0] == same:
            joined[-1] = (same, joined[-1][1] + was, joined[-1][2] + now)
        elif len(joined) > 1 and not same and joined[-1][1].strip(" ") == "":
            # Only a space between two changes: "14 January" to "2 February" is one change, not two.
            _, space, _ = joined.pop()
            _, old, new = joined.pop()
            joined.append((False, old + space + was, new + space + now))
        else:
            joined.append(block)
    parts = []
    for same, was, now in joined:
        if same:
            parts.append(Part("same", was))
            continue
        if was:
            parts.append(Part("removed", was))
        if now:
            parts.append(Part("added", now))
    return parts


def _skip_long_stretches(parts: list[Part]) -> Iterator[Part]:
    for i, part in enumerate(parts):
        lines = lines_of(part.text)
        if part.kind != "same" or len(parts) == 1 or len(lines) <= LONG_STRETCH:
            yield part
            continue
        # The rest of the line with the change before it, and the start of the line with the next one.
        start = 0 if i == 0 else 1 + AROUND
        end = 0 if i == len(parts) - 1 else AROUND + (not lines[-1].endswith("\n"))
        left_out = len(lines) - start - end
        if left_out < 1:
            yield part
            continue
        if start:
            yield Part("same", "".join(lines[:start]))
        yield Part("skipped", "1 line" if left_out == 1 else f"{left_out} lines")
        if end:
            yield Part("same", "".join(lines[-end:]))
