"""Asks the helper to fetch something, see fetcher/server.py."""

import asyncio
import base64
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

import aiohttp

from app.fetching.media import ending_of
from app.fetching.request import ApiRequest
from app.pages.loading import PageError
from app.pages.shots import Shot
from app.pictures.compare import Unusable, check

LIMIT = aiohttp.ClientTimeout(total=35, sock_connect=5)  # the helper itself stops after 30 seconds
PICTURE_LIMIT = aiohttp.ClientTimeout(total=90, sock_connect=5)  # it may have to wait for others
LARGEST_SIDE = 1600  # pixels
PIECE = 65_536  # bytes
PASSED_ON = ("Content-Type", "Content-Length", "Content-Range", "Accept-Ranges")

# What the helper calls it
CODES = {
    "own_address": "own_address",
    "no_answer": "no_answer",
    "too_slow": "api_too_slow",
    "too_large": "answer_too_large",
    "not_accepted": "api_not_accepted",
}


class ApiError(PageError):
    def __init__(self, code: str, detail: str = "", said: str = "", *, is_page: bool = False):
        super().__init__(code, detail)
        self.said = said  # by the API. It can contain a key, see excerpt_of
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


@dataclass(frozen=True)
class Playing:
    """A video or a sound on its way."""

    status: int  # 200, or 206 for a part of it
    headers: dict[str, str]
    pieces: AsyncIterator[bytes] = field(repr=False)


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
            raise ApiError(code, str(status), raw.text, is_page=is_page)
        return raw

    async def picture(self, url: str) -> Shot:
        """As a small JPEG. Raises ApiError with the code not_loaded, and why as its detail."""
        try:
            async with (
                aiohttp.ClientSession(timeout=PICTURE_LIMIT) as http,
                http.post(f"{self._address}/picture", json={"url": url}) as response,
            ):
                answer = json.loads(await response.read())
            if "error" in answer:
                raise ApiError("not_loaded", str(answer["error"]))
            jpeg, size = base64.b64decode(answer["jpeg"]), (int(answer["width"]), int(answer["height"]))
        except (aiohttp.ClientError, TimeoutError, OSError, ValueError, KeyError, TypeError):
            raise ApiError("not_loaded", "fetcher_down") from None
        try:
            if max(size) > LARGEST_SIDE:
                raise Unusable
            await asyncio.to_thread(check, jpeg, size)
        except Unusable:
            raise ApiError("not_loaded", "not_a_picture") from None
        return Shot(jpeg, size)

    @asynccontextmanager
    async def play(self, url: str, part: str | None) -> AsyncIterator[Playing]:
        """`part` is as a browser asks for it, "bytes=1000-". Raises ApiError, not_playable."""
        question = {"url": url, "range": part, "ending": ending_of(url)}
        # The helper has limits for how long nothing may happen.
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=None, sock_connect=5)) as http:
            try:
                async with asyncio.timeout(LIMIT.total):
                    response = await http.post(f"{self._address}/play", json=question)
                    if response.status not in (200, 206):
                        answer = json.loads(await response.read())
                        raise ApiError("not_playable", str(answer["error"]))
            except (aiohttp.ClientError, TimeoutError, OSError, ValueError, KeyError, TypeError):
                raise ApiError("not_playable", "fetcher_down") from None
            headers = {name: response.headers[name] for name in PASSED_ON if name in response.headers}
            try:
                yield Playing(response.status, headers, response.content.iter_chunked(PIECE))
            finally:
                response.close()  # or the rest of it would still be read


def _code(status: int) -> str | None:
    if 200 <= status < 300:
        return None
    if status >= 500:
        return "site_error"
    known: dict[Any, str] = {401: "api_refused", 403: "api_refused", 429: "api_too_often"}
    known |= {404: "api_not_there", 410: "api_not_there"}
    return known.get(status, "api_not_accepted")
