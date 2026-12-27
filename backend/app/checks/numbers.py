"""Finds the numbers in a text, in the ways people write them: 1,299.00, 1.299,00, 1 299, in any digits."""

import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

type Point = Literal[".", ","]

ARABIC_POINT = "\u066b"  # always stands before decimals
APOSTROPHE = "'"
MOST = 100  # numbers. Nobody needs more, and a page can have very many

_STEERING = {*range(0x200E, 0x2010), 0x061C, *range(0x202A, 0x202F), *range(0x2066, 0x206A)}
_THOUSANDS = {"\u066c": APOSTROPHE, "\u2019": APOSTROPHE, "\u00a0": " ", "\u2009": " ", "\u202f": " "}
_ALIKE = str.maketrans(_THOUSANDS) | dict.fromkeys(_STEERING)
# Digits, and more of them after a single sign. A new line is no such sign.
_CHAIN = re.compile(rf"[0-9]+(?:[.,{ARABIC_POINT}{APOSTROPHE} ][0-9]+)*")


@dataclass(frozen=True)
class Number:
    value: Decimal
    other: Decimal | None  # how else it could be read. None: it's clear
    point: Point | None  # the sign before decimals on this page, if this number shows it


def numbers_in(text: str, point: Point | None = None) -> list[Number]:
    """`point`: the sign that the page is known to write before decimals. It settles what "1.299" is."""
    text = text.translate(_ALIKE)
    text = "".join(str(unicodedata.decimal(c)) if c.isdecimal() else c for c in text)
    found: list[Number] = []
    for chain in _CHAIN.finditer(text):
        if len(found) >= MOST:
            break
        parts = re.split(r"([^0-9])", chain[0])
        groups, signs = parts[::2], parts[1::2]
        i, start = 0, True
        while i < len(groups) and len(found) < MOST:
            number, i = _read(groups, signs, i, point)
            negative = start and _has_minus(text, chain.start())
            found += [_negative(n) for n in number] if negative else number
            start = False
    return found[:MOST]


def _read(groups: list[str], signs: list[str], i: int, point: Point | None) -> tuple[list[Number], int]:
    """The number that begins with this group, and where the next one begins."""
    first, end = groups[i], i + 1
    sign = signs[i] if i < len(signs) else None
    if sign is not None and len(first) <= 3 and sign != ARABIC_POINT:
        while end < len(groups) and signs[end - 1] == sign and len(groups[end]) == 3:
            end += 1
    thousands = end - i - 1
    after = signs[end - 1] if end <= len(signs) else None  # the sign after the thousands
    if thousands == 0 and sign in (" ", APOSTROPHE):
        return [_clear(first, None, None)], end
    if after == sign and sign in (".", ","):
        # The same sign goes on, without groups of three: a date or a version, or one sign before decimals.
        last = end
        while last < len(groups) and signs[last - 1] == sign:
            last += 1
        if last - i > 2:
            return [_clear(group, None, None) for group in groups[i:last][:MOST]], last
        return [_clear(first, groups[i + 1], sign)], last

    whole = "".join(groups[i:end])
    if after in (".", ",", ARABIC_POINT):
        decimals = groups[end]
        # "49.00 1.50": the second one doesn't belong to the first
        return [_clear(whole, decimals, after if after != ARABIC_POINT else None)], end + 1
    if thousands == 1 and sign in (".", ","):
        as_decimals = Decimal(f"{first}.{groups[i + 1]}")
        if first.startswith("0") or point == sign:
            return [Number(as_decimals, None, sign)], end
        if point is None:
            return [Number(Decimal(whole), as_decimals, None)], end
    shown = {".": ",", ",": "."}.get(sign) if thousands else None
    return [_clear(whole, None, shown)], end


def _clear(whole: str, decimals: str | None, point: Point | None) -> Number:
    return Number(Decimal(whole if decimals is None else f"{whole}.{decimals}"), None, point)


def _negative(number: Number) -> Number:
    return Number(-number.value, None if number.other is None else -number.other, number.point)


def _has_minus(text: str, start: int) -> bool:
    """Not in "10-20" or "A-5"."""
    return text[start - 1 : start] in ("-", "\u2212") and not text[max(0, start - 2) : start - 1].isalnum()
