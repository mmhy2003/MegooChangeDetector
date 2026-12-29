"""What is sent to an API. All values of headers and address parameters are secret, whatever their name is."""

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.errors import AppError
from app.pages.loading import PageError
from app.vault import VaultError, seal, unseal

MOST_VALUES = 20
LONGEST_VALUE = 8000
LONGEST_NAME = 200
LONGEST_BODY = 10_000
PORTS = {"http": 80, "https": 443}
# The connection needs these itself.
NOT_ALLOWED = {
    "accept-encoding", "connection", "content-length", "expect", "host", "keep-alive", "proxy-authorization",
    "proxy-connection", "te", "trailer", "transfer-encoding", "upgrade",
}  # fmt: skip
# They say nothing that has to be hidden, and their values can be anywhere in an answer.
HARMLESS = {"accept", "accept-language", "content-type", "user-agent"}


class Pair(BaseModel):
    """A header, or a parameter of the address."""

    model_config = ConfigDict(str_strip_whitespace=True)

    name: str
    value: str | None = Field(repr=False)  # None: the one that is saved


class RequestIn(BaseModel):
    method: Literal["GET", "POST"] = "GET"
    body: str = Field(default="", repr=False)
    headers: list[Pair] = []
    params: list[Pair] = []

    @model_validator(mode="after")
    def _can_be_sent(self):
        if self.method == "GET":
            self.body = ""
        if len(self.body) > LONGEST_BODY:
            raise AppError(422, "too_long_to_send", f"Send at most {LONGEST_BODY:,} characters.")
        if len(self.headers) + len(self.params) > MOST_VALUES:
            advice = f"Use at most {MOST_VALUES} headers and address parameters."
            raise AppError(422, "too_many_values", advice)
        names = [header.name.lower() for header in self.headers]
        for header in self.headers:
            if not re.fullmatch(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+", header.name):
                advice = "The name of a header can only have letters, digits and signs such as “-”."
                raise AppError(422, "unusable_header", advice)
            if header.name.lower() in NOT_ALLOWED:
                advice = f"The app sets the header “{header.name}” by itself. Remove it."
                raise AppError(422, "header_not_allowed", advice)
        if len(set(names)) < len(names):
            raise AppError(422, "unusable_header", "Each header can only be there once.")
        for pair in (*self.headers, *self.params):
            if not pair.name or len(pair.name) > LONGEST_NAME or re.search(r"[\x00-\x1f\x7f]", pair.name):
                raise AppError(422, "unusable_header", "A header or address parameter needs a name.")
            if len(pair.value or "") > LONGEST_VALUE or re.search(r"[\x00-\x1f\x7f]", pair.value or ""):
                advice = f"The value of “{pair.name}” is too long, or has more than one line."
                raise AppError(422, "unusable_header", advice)
        return self


@dataclass(frozen=True)
class Saved:
    """As it's stored."""

    request: dict[str, Any] = field(repr=False)  # method, body, and the names of headers and params
    values: bytes | None = field(repr=False)  # sealed, in the same order


@dataclass(frozen=True)
class ApiRequest:
    url: str = field(repr=False)
    method: str
    body: str = field(repr=False)
    headers: list[tuple[str, str]] = field(repr=False)
    params: list[tuple[str, str]] = field(repr=False)

    @property
    def secrets(self) -> list[str]:
        """What mustn't be shown, wherever it turns up."""
        return [value for name, value in self.headers if name.lower() not in HARMLESS] + [
            value for _, value in self.params
        ]


def same_site(old: str, new: str) -> bool:
    """Whether what was entered for one address may be sent to the other."""
    (old_scheme, *old_place), (scheme, *place) = _site(old), _site(new)
    if old_scheme == scheme:
        return old_place == place
    return scheme == "https" and old_place == [place[0], 80] and place[1] == 443


def _site(url: str) -> tuple[str, str, int]:
    parts = urlsplit(url)
    scheme = parts.scheme.lower()
    return scheme, (parts.hostname or "").lower().rstrip("."), parts.port or PORTS.get(scheme, 0)


def to_save(new: RequestIn, saved: Saved | None) -> Saved:
    """`saved` is where values come from that weren't sent again."""
    headers, params = [], []
    if saved and any(pair.value is None for pair in (*new.headers, *new.params)):
        try:
            headers, params = _open(saved)
        except PageError:
            pass  # then they have to be entered again
    values = [_value(pair, headers, str.lower) for pair in new.headers]
    values += [_value(pair, params, str) for pair in new.params]
    names = {"headers": [pair.name for pair in new.headers], "params": [pair.name for pair in new.params]}
    request = {"method": new.method, "body": new.body, **names}
    return Saved(request, seal(json.dumps(values)) if values else None)


def take_over(new: RequestIn, saved: Saved, old_url: str, url: str) -> Saved:
    """As `to_save`. What was entered for one site isn't sent to another."""
    is_kept = any(pair.value is None for pair in (*new.headers, *new.params))
    if is_kept and not same_site(old_url, url):
        advice = "Enter the values of the headers again. They belonged to another site."
        raise AppError(422, "secret_missing", advice)
    return to_save(new, saved)


def is_same(one: Saved, other: Saved) -> bool:
    """Whether they ask for the same. Sealing gives something else each time."""
    try:
        return one.request == other.request and _open(one) == _open(other)
    except PageError:
        return False


def _value(pair: Pair, known: Sequence[tuple[str, str]], alike) -> str:
    if pair.value is not None:
        return pair.value
    for name, value in known:
        if alike(name) == alike(pair.name):
            return value
    raise AppError(422, "secret_missing", f"Enter the value of “{pair.name}”.")


def open_saved(url: str, saved: Saved) -> ApiRequest:
    headers, params = _open(saved)
    return ApiRequest(url, saved.request["method"], saved.request["body"], headers, params)


def _open(saved: Saved) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    try:
        values = json.loads(unseal(saved.values)) if saved.values else []
    except VaultError:
        raise PageError("key_unreadable") from None
    headers = saved.request["headers"]
    split = len(headers)
    return list(zip(headers, values[:split], strict=True)), list(
        zip(saved.request["params"], values[split:], strict=True)
    )
