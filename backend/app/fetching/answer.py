"""From what came to values, and whether that's an answer at all."""

import json
import re
from collections.abc import Sequence
from typing import Any, NoReturn
from urllib.parse import quote

from app.fetching.client import ApiError, Raw
from app.fetching.values import Num, Path, Value, ids_of, text_of
from app.pages.elements import LONGEST_NUMBER, number_in
from app.pages.reading import normal

DEEPEST = 100  # levels
MOST_NAMES = 200  # that are remembered of an answer
LONGEST_EXCERPT = 500  # characters
LONGEST_LOOK = 100_000  # characters. Longer than any key, in whatever way it's written
SHORTEST_SECRET = 8  # characters. Dots for every "2" would spoil the values
DOTS = "••••••••"
ERRORS = ("error", "errors")


def parse(raw: Raw, secrets: Sequence[str]) -> Value:
    """Raises ApiError. An API may repeat what it was sent, so `secrets` in it are replaced by dots."""
    text = raw.text
    try:
        value = json.loads(text, parse_int=Num, parse_float=Num, parse_constant=_not_a_number)
        return _tidy(value, _pattern(secrets), 0)
    except RecursionError:
        raise ApiError("answer_too_large") from None
    except ValueError:
        raise ApiError("not_json", said=excerpt_of(text, secrets), is_page=raw.is_page) from None


def _not_a_number(name: str) -> NoReturn:
    raise ValueError(name)


def _tidy(value: Any, secrets: re.Pattern | None, level: int) -> Value:
    if isinstance(value, (list, dict)):
        if level == DEEPEST:
            raise RecursionError
        if isinstance(value, list):
            return [_tidy(entry, secrets, level + 1) for entry in value]
        inside = {_tidy(name, secrets, 0): _tidy(v, secrets, level + 1) for name, v in value.items()}
        return inside
    if isinstance(value, Num):
        return DOTS if secrets and secrets.search(value) else value
    if isinstance(value, str):
        return _tidy_text(secrets.sub(DOTS, value) if secrets else value)
    return value


def _tidy_text(text: str) -> str:
    """Most texts are fine as they are, and there can be a hundred thousand of them."""
    if text.isascii() and text.isprintable() and "  " not in text and text == text.strip():
        return text
    return normal(text)


def excerpt_of(text: str, secrets: Sequence[str]) -> str:
    """The start of what the API said, for the user. It can be anything, also a picture."""
    # First hidden and then cut, or a part of a key could be left at the end.
    return normal(hidden(text[:LONGEST_LOOK], secrets))[:LONGEST_EXCERPT]


def hidden(text: str, secrets: Sequence[str]) -> str:
    pattern = _pattern(secrets)
    return pattern.sub(DOTS, text) if pattern else text


def _pattern(secrets: Sequence[str]) -> re.Pattern | None:
    """Finds them in all the ways they can be written in an answer."""
    # In "Bearer abc…", the key is what comes last.
    every = {part for secret in secrets for part in (secret, *secret.split()[-1:])}
    written: set[str] = set()
    for secret in every:
        if len(secret) >= SHORTEST_SECRET:
            escaped = json.dumps(secret)[1:-1], json.dumps(secret, ensure_ascii=False)[1:-1]
            written |= {secret, quote(secret), quote(secret, safe=""), *escaped}
            written |= {way.replace("/", "\\/") for way in escaped}
    longest_first = sorted(written, key=len, reverse=True)
    return re.compile("|".join(map(re.escape, longest_first))) if written else None


# Whether it's an answer like the last one


def shape_of(value: Value) -> dict[str, Any]:
    kind = "group" if isinstance(value, dict) else "list" if isinstance(value, list) else "value"
    names = list(value)[:MOST_NAMES] if isinstance(value, dict) else []
    return {"kind": kind, "names": names, "error": bool(_filled_errors(value))}


def _filled_errors(value: Value) -> list[str]:
    return [name for name in ERRORS if isinstance(value, dict) and value.get(name)]


def trouble_with(value: Value, last: dict[str, Any] | None, chosen: Sequence[Path]) -> str | None:
    """Some APIs say that something went wrong with status 200. `last` is the shape of the last good answer,
    and `chosen` what the user watches."""
    if last is None:
        return None
    if not last["error"] and any(
        not any(path[:1] == [{"name": name}] for path in chosen) for name in _filled_errors(value)
    ):
        return "api_error"
    shape = shape_of(value)
    if shape["kind"] != last["kind"]:
        return "another_shape"
    if last["names"] and not any(name in value for name in last["names"]):
        return "another_shape"
    return None


# For the screen


def for_screen(value: Value) -> Any:
    """What JSON can't say by itself: numbers with all their digits, and names in their order."""
    match value:
        case dict():
            return {"g": [[name, for_screen(v)] for name, v in value.items()]}
        case list():
            return {"l": [for_screen(entry) for entry in value], "ids": ids_of(value)}
        case Num():
            return {"n": text_of(value)}
        case str():
            number = number_in(value) if re.search(r"\d", value[:LONGEST_NUMBER]) else None
            return {"t": value, "number": number} if number else value
    return value


def from_screen(shown: Any) -> Value:
    """The way back."""
    if not isinstance(shown, dict):
        return shown
    if "g" in shown:
        return {name: from_screen(value) for name, value in shown["g"]}
    if "l" in shown:
        return [from_screen(entry) for entry in shown["l"]]
    return Num(shown["n"]) if "n" in shown else shown["t"]
