"""Plays videos and sounds through the app, and shows pictures while the user is choosing.

Nobody says which address. It's always one that is in a saved value or in an answer that was fetched.
"""

import asyncio
import re
from collections.abc import Awaitable, Callable
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Query, Request
from pydantic import TypeAdapter, ValidationError
from sqlalchemy import select
from starlette.responses import Response

from app.db import Db
from app.errors import AppError
from app.fetching.answer import from_screen
from app.fetching.client import ApiError, Playing
from app.fetching.media import address_of
from app.fetching.models import ApiLook
from app.fetching.values import Value, find
from app.watches.models import Area, Watch
from app.watches.schemas import Path

MOST_PLAYING = 4
PAUSED = 600  # seconds in which the viewer may take nothing
PRIVATE = {"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"}
# It comes from another site, so it may do nothing if somebody opens it as a page.
HARMLESS = {"Content-Security-Policy": "sandbox; default-src 'none'", "Content-Disposition": "inline"}
EXPIRED = "The picture doesn't load. Its address may have expired, or the site refuses it."
WHY = {
    "too_large": "The picture is too large. The app takes up to 10 MB and 40 million pixels.",
    "not_a_picture": "There's no picture at this address that the app can read.",
    "own_address": "This address belongs to the app itself.",
    "fetcher_down": "The app's helper for APIs isn't answering.",
}

router = APIRouter()
Player = Annotated[str, Query(max_length=64)]
type End = Callable[[], None]


class Places:
    """Who is playing. A browser asks for a video in several parts. Each new one ends the last."""

    def __init__(self, most: int = MOST_PLAYING):
        self._most = most
        self._taken: dict[str, End] = {}

    def has_room(self, player: str) -> bool:
        return player in self._taken or len(self._taken) < self._most

    def take(self, player: str, end: End) -> bool:
        """`end` is called when the same player asks for another part."""
        if not self.has_room(player):
            return False
        last = self._taken.get(player)
        self._taken[player] = end
        if last:
            last()
        return True

    def leave(self, player: str, end: End) -> None:
        if self._taken.get(player) == end:  # not "is": a method is another object each time
            del self._taken[player]


class Relay(Response):
    """Passes on what comes, until one of the two sides ends it."""

    def __init__(self, playing: Playing, close: Callable[[], Awaitable[None]], paused: float = PAUSED):
        super().__init__(status_code=playing.status, headers=playing.headers | PRIVATE | HARMLESS)
        if "Content-Length" not in playing.headers:
            del self.headers["content-length"]  # Starlette's own, for no content
        self._playing = playing
        self._close = close
        self._paused = paused
        self._ended = asyncio.Event()

    def end(self) -> None:
        self._ended.set()

    async def __call__(self, scope, receive, send) -> None:
        tasks = [asyncio.create_task(work) for work in (self._send(send), _left(receive), self._ended.wait())]
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            await self._close()

    async def _send(self, send) -> None:
        start = {"type": "http.response.start", "status": self.status_code, "headers": self.raw_headers}
        await send(start)
        try:
            async for piece in self._playing.pieces:
                async with asyncio.timeout(self._paused):
                    await send({"type": "http.response.body", "body": piece, "more_body": True})
        except Exception:
            return  # without an end, so that the browser doesn't take it for all of it
        await send({"type": "http.response.body", "body": b"", "more_body": False})


async def _left(receive) -> None:
    while (await receive())["type"] != "http.disconnect":
        pass


def _part(request: Request) -> str | None:
    """Only the simple way, which is all that players use."""
    part = request.headers.get("range", "")
    return part if re.fullmatch(r"bytes=\d{1,15}-\d{0,15}", part) else None


async def _media(db: Db, id: UUID) -> tuple[str, str]:
    """What it's called for the user, and its address."""
    area = await db.get(Area, id)
    if area is None or area.show_as not in ("video", "sound") or not area.address:
        raise AppError(404, "not_found", "This isn't there any more.")
    return area.show_as, area.address


def _busy() -> AppError:
    return AppError(409, "busy", "Four are playing already. Close one first.")


def _not_playable(what: str) -> AppError:
    return AppError(409, "not_playable", f"This {what} can't be played. Its address may have expired.")


@router.get("/media/{id}")
async def play(id: UUID, request: Request, db: Db, player: Player = "") -> Response:
    what, address = await _media(db, id)
    places, player = request.app.state.places, player or uuid4().hex
    if not places.has_room(player):
        raise _busy()
    opening = request.app.state.fetcher.play(address, _part(request))
    try:
        playing = await opening.__aenter__()
    except ApiError:
        raise _not_playable(what) from None

    async def close() -> None:
        places.leave(player, relay.end)
        await opening.__aexit__(None, None, None)

    relay = Relay(playing, close)
    if not places.take(player, relay.end):
        await opening.__aexit__(None, None, None)
        raise _busy()
    return relay


@router.post("/media/{id}/try", status_code=204)
async def try_playing(id: UUID, request: Request, db: Db, player: Player = "") -> None:
    """The player of a browser can't say why something doesn't play, so this comes first."""
    what, address = await _media(db, id)
    if not request.app.state.places.has_room(player):
        raise _busy()
    try:
        async with request.app.state.fetcher.play(address, "bytes=0-1") as playing:
            async for _ in playing.pieces:
                return
    except Exception:
        raise _not_playable(what) from None
    raise _not_playable(what)


# Pictures that aren't saved yet

_path = TypeAdapter(Path)


async def _picture(request: Request, value: Value, base: str) -> Response:
    address = address_of(value, base)
    if address is None:
        raise AppError(409, "not_loaded", "This isn't the address of a picture.")
    try:
        shot = await request.app.state.fetcher.picture(address)
    except ApiError as error:
        raise AppError(409, "not_loaded", WHY.get(error.detail, EXPIRED)) from None
    return Response(shot.image, media_type="image/jpeg", headers=PRIVATE)


@router.get("/fetches/{id}/picture")
async def picture_in_answer(id: UUID, path: str, request: Request, db: Db) -> Response:
    look = await db.get(ApiLook, id)
    if look is None:
        raise AppError(404, "not_found", "This was fetched too long ago. Fetch it again.")
    try:
        parts = _path.validate_json(path)
    except ValidationError:
        raise AppError(422, "invalid_input", "This isn't the way to a value.") from None
    return await _picture(request, find(from_screen(look.answer), parts).value, look.url)


@router.get("/areas/{id}/picture")
async def picture_of_value(id: UUID, request: Request, db: Db) -> Response:
    """For a value that was a text until now, so its text is the address."""
    found = (await db.execute(select(Area, Watch.url).join(Watch).where(Area.id == id))).first()
    if found is None:
        raise AppError(404, "not_found", "This isn't there any more.")
    area, url = found
    return await _picture(request, area.address or area.text, url)
