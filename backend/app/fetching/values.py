"""The values in an API's answer: where they are, how they read, and whether they're the same."""

import json
import re
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from typing import Any

from app.pages.reading import Entry


class Num(str):
    """A number as the API wrote it. Python's own would change some."""

    __slots__ = ()


type Value = str | Num | bool | None | list[Value] | dict[str, Value]
# The way to a value: {"name": "orders"}, {"at": 0} or {"by": "id", "is": "4821"}. Without any it's everything.
type Path = list[dict[str, Any]]

LONGEST_EXPONENT = 30  # digits that are written out
MOST_IDS = 3
SURE_IDS = ("id", "uuid", "key")  # also if there's only one entry
IDS = ("id", "uuid", "guid", "key", "slug", "sku", "code", "number")
ENDS_IN_ID = re.compile(r"[a-z0-9](Id|ID)$|[_-](id|ID|Id)$")
NAMES = ("name", "title")


@dataclass(frozen=True)
class Found:
    value: Value = None
    there: bool = True
    certain: bool = True  # if it isn't there: what it was in is
    left_a_list: bool = False  # if it isn't there: it was in an entry that is gone


def find(answer: Value, path: Path) -> Found:
    value = answer
    for step, part in enumerate(path):
        if "name" in part:
            if isinstance(value, dict) and part["name"] in value:
                value = value[part["name"]]
                continue
            is_last = step == len(path) - 1
            return Found(there=False, certain=isinstance(value, dict) and is_last)
        if not isinstance(value, list):
            return Found(there=False, certain=False)
        if "at" in part:
            entries = value[part["at"] : part["at"] + 1]
        else:
            entries = [entry for entry in value if _has_id(entry, part["by"], part["is"])]
        if len(entries) != 1:
            return Found(there=False, certain=not entries, left_a_list=not entries)
        value = entries[0]
    return Found(value)


def _has_id(entry: Value, by: str, wanted: str) -> bool:
    if not isinstance(entry, dict):
        return False
    id = entry.get(by)
    return id == wanted or (isinstance(id, Num) and _exactly(id) == _exactly(Num(wanted)))


def _id_of(entry: Value, by: str) -> str | None:
    id = entry.get(by) if isinstance(entry, dict) else None
    if isinstance(id, Num) or (isinstance(id, str) and re.fullmatch("[1-9][0-9]*", id)):
        return _exactly(id)  # 4821 and "4821" are the same id
    return id if isinstance(id, str) and id else None


# How it reads


def text_of(value: Value) -> str:
    """A list has one line for each entry, and a group one for each value."""
    match value:
        case dict():
            return "\n".join(f"{name}: {_inside(v)}".rstrip() for name, v in value.items())
        case list():
            return "\n".join(line_of(entry) for entry in value)
        case Num():
            return _written_out(value)
        case bool():
            return "true" if value else "false"
        case None:
            return ""
    return value


def line_of(value: Value) -> str:
    if isinstance(value, dict):
        return ", ".join(f"{name}: {_inside(v)}".rstrip() for name, v in value.items())
    return _inside(value)


def _inside(value: Value) -> str:
    if isinstance(value, dict):
        return f"({line_of(value)})"
    if isinstance(value, list):
        return f"[{', '.join(map(_inside, value))}]"
    return text_of(value).replace("\n", " ")


def _written_out(number: Num) -> str:
    if "e" not in number and "E" not in number:
        return str(number)
    try:
        exact = Decimal(number)
    except InvalidOperation:
        return str(number)
    return format(exact, "f") if abs(exact.adjusted()) <= LONGEST_EXPONENT else str(number)


# Whether it's the same


def digest(value: Value) -> str:
    """The same for numbers with the same value, and for groups with their names in another order."""
    return _hash(json.dumps(_plain(value), sort_keys=True))


def _plain(value: Value) -> Any:
    match value:
        case dict():
            return {name: _plain(v) for name, v in value.items()}
        case list():
            return [_plain(entry) for entry in value]
        case Num():
            return ["n", _exactly(value)]  # a list of two texts can't be anything else, see below
        case str():
            return f"t{value}"
    return value


def _exactly(number: str) -> str:
    """One way to write each value, with all of its digits."""
    try:
        sign, digits, exponent = Decimal(number).as_tuple()
    except InvalidOperation:
        return number
    if not isinstance(exponent, int):
        return number  # it's "NaN" or so
    written = "".join(map(str, digits)).lstrip("0")
    short = written.rstrip("0")
    if not short:
        return "0"
    return f"{'-' if sign else ''}{short}e{exponent + len(written) - len(short)}"


def _hash(text: str) -> str:
    return sha256(text.encode()).hexdigest()[:16]


# The entries of a list


def ids_of(entries: list[Value]) -> list[str]:
    """Names whose value tells the entries apart, the best first."""
    if not entries or not all(isinstance(entry, dict) for entry in entries):
        return []
    fitting = []
    for name in entries[0]:
        if (rank := _rank(name)) is None or (len(entries) == 1 and rank >= len(SURE_IDS)):
            continue
        ids = [_id_of(entry, name) for entry in entries]
        if None not in ids and len(set(ids)) == len(ids):
            fitting.append((rank, name))
    return [name for _, name in sorted(fitting, key=lambda fit: fit[0])][:MOST_IDS]


ORDER = (*SURE_IDS, *(name for name in IDS if name not in SURE_IDS))


def _rank(name: str) -> int | None:
    plain = name.strip("_").lower()
    if plain in ORDER:
        return ORDER.index(plain)
    if ENDS_IN_ID.search(name):
        return len(ORDER)
    return len(ORDER) + 1 + NAMES.index(plain) if plain in NAMES else None


def entries_of(value: list[Value], by: str) -> tuple[Entry, ...]:
    """`by`: the name by which they're known. "", or if one has no such id for itself: by everything in it."""
    ids = [_id_of(entry, by) if by else None for entry in value]
    often = Counter(ids)
    return tuple(
        Entry(f"#{_hash(id)}" if id is not None and often[id] == 1 else digest(entry), line_of(entry))
        for id, entry in zip(ids, value, strict=True)
    )
