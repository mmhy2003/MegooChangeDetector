"""Asks the helper to fetch something, see fetcher/server.py."""

import base64
import json
from dataclasses import dataclass, field
from typing import Any

import aiohttp

from app.fetching.request import ApiRequest
from app.pages.loading import PageError

LIMIT = aiohttp.ClientTimeout(total=35, sock_connect=5)  # the helper itself stops after 30 seconds
LONGEST_EXCERPT = 500  # characters

# What the helper calls it
CODES = {
    "own_address": "own_address",
    "no_answer": "no_answer",
    "too_slow": "api_too_slow",
    "too_large": "answer_too_large",
    "not_accepted": "api_not_accepted",
}


class ApiError(PageError):
    def __init__(self, code: str, detail: str = "", excerpt: str = "", *, is_page: bool = False):
        super().__init__(code, detail)
        self.excerpt = excerpt  # the start of what the API said. It can contain a key
        self.is_page = is_page


@dataclass(frozen=True)
class Raw:
    """An answer that isn't an error, as it came."""

    body: bytes = field(repr=False)
    charset: str | None = None
    is_page: bool = False

    @property
    def text(self) -> str:
        """As good as it can be read. Characters that aren't right are replaced."""
        for encoding in (self.charset, "utf-8-sig"):
            try:
                return self.body.decode(encoding or "utf-8-sig", errors="replace").removeprefix("\ufeff")
            except (LookupError, ValueError):
                pass  # there's no such encoding
        raise AssertionError


class Fetcher:
    def __init__(self, address: str):
        self._address = address

    async def fetch(self, request: ApiRequest) -> Raw:
        """Raises ApiError."""
        question = {
            "url": request.url,
            "method": request.method,
            "headers": request.headers,
            "params": request.params,
            "body": request.body if request.method == "POST" else None,
        }
        try:
            async with (
                aiohttp.ClientSession(timeout=LIMIT) as http,
                http.post(f"{self._address}/fetch", json=question) as response,
            ):
                answer = json.loads(await response.read())
            if "error" in answer:
                raise ApiError(CODES.get(answer["error"], "fetcher_down"), answer.get("detail", ""))
            is_page = answer["type"] in ("text/html", "application/xhtml+xml")
            raw = Raw(base64.b64decode(answer["body"], validate=True), answer["charset"], is_page)
            status, challenge = int(answer["status"]), answer["challenge"]
        except (aiohttp.ClientError, TimeoutError, OSError, ValueError, KeyError, TypeError):
            raise ApiError("fetcher_down") from None  # not the error itself, which could contain a key
        if code := "api_cloudflare" if challenge else _code(status):
            raise ApiError(code, str(status), raw.text[:LONGEST_EXCERPT], is_page=is_page)
        return raw


def _code(status: int) -> str | None:
    if 200 <= status < 300:
        return None
    if status >= 500:
        return "site_error"
    known: dict[Any, str] = {401: "api_refused", 403: "api_refused", 429: "api_too_often"}
    known |= {404: "api_not_there", 410: "api_not_there"}
    return known.get(status, "api_not_accepted")
