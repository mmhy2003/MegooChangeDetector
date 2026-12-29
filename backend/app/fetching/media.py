"""What the address of a picture, a video or a sound says about it."""

import re
from urllib.parse import parse_qsl, unquote, urljoin, urlsplit

from app.fetching.values import Num, Value
from app.pages.reading import normal

LONGEST_ADDRESS = 4000
LONGEST_NAME = 80
PICTURES = {"jpg", "jpeg", "png", "webp", "gif", "avif", "bmp"}
VIDEOS = {"mp4", "m4v", "webm", "mov", "ogv"}
SOUNDS = {"mp3", "m4a", "aac", "ogg", "oga", "opus", "wav", "flac"}
ENDINGS = PICTURES | VIDEOS | SOUNDS
# What sites add to an address so that it works only for a while. It says nothing about the file.
SIGNATURES = {
    "exp", "expires", "expiry", "hash", "hmac", "key-pair-id", "nonce", "policy", "sig", "signature",
    "timestamp", "token",
}  # fmt: skip
SIGNED_BY = ("x-amz-", "x-goog-", "_nc_")


def address_of(value: Value, base: str) -> str | None:
    """None if it isn't one. `base` is the address of the API, for addresses that leave out the site."""
    if not isinstance(value, str) or isinstance(value, Num):
        return None
    text = value.strip()
    if not text or len(text) > LONGEST_ADDRESS or re.search(r"\s", text):
        return None
    if text.startswith("//") or (text.startswith("/") and ending_of(text)):
        text = urljoin(base, text)
    try:
        parts = urlsplit(text)
        _ = parts.port  # raises if it isn't a number
    except ValueError:
        return None
    if parts.scheme.lower() not in ("http", "https") or not parts.hostname or "@" in parts.netloc:
        return None
    return text


def _path(url: str) -> str:
    return unquote(url.split("?")[0].split("#")[0], errors="replace")


def ending_of(url: str) -> str:
    """Such as "jpg". "" if it isn't one of a media file."""
    ending = _path(url).rpartition("/")[2].rpartition(".")[2].lower()
    return ending if ending in ENDINGS else ""


def file_of(url: str) -> str:
    """The same for all addresses of one file, however they're signed, and whichever server they name."""
    parts = urlsplit(url)
    if ending_of(url):
        return unquote(parts.path, errors="replace")
    # The file may be named after the "?".
    rest = [pair for pair in parse_qsl(parts.query, keep_blank_values=True) if not _is_signature(pair[0])]
    return f"{(parts.hostname or '').lower()}:{parts.port or ''}{unquote(parts.path)}?{sorted(rest)}"


def _is_signature(name: str) -> bool:
    return name.lower() in SIGNATURES or name.lower().startswith(SIGNED_BY)


def name_of(url: str) -> str:
    """For the user."""
    path = _path(url)
    name = path.rpartition("/")[2] if ending_of(url) else path.partition("//")[2].rstrip("/")
    return normal(name)[:LONGEST_NAME]
