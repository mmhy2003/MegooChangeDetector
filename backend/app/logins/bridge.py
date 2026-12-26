"""Passes messages between the user's screen and the login browser.

The checker runs the login browser and connects to here. It's never the other way round: everything on
the checker's network can be reached by the pages that are being watched.
"""

import asyncio
import hmac
import json
import logging
from contextlib import suppress
from dataclasses import dataclass
from hashlib import sha256
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.account.routes import COOKIE
from app.account.service import find_sign_in, get_account
from app.jobs import queue
from app.vault import derive

log = logging.getLogger("uvicorn.error")

# At level DEBUG, the WebSocket library writes every message to uvicorn's log, with what the user types.
log.addFilter(lambda record: record.levelno > logging.DEBUG)

INTERNAL = "/internal/login-browser/"  # Caddy only passes /api/* on, so this can't be reached from outside
TAKEN_OVER = 4001
SIGNED_OUT = 4002
LOOK_EVERY = 20  # seconds

CLOSED = {"t": "closed", "code": "closed", "message": "This sign-in was closed."}
INTERRUPTED = {"t": "closed", "code": "interrupted", "message": "The sign-in was interrupted. Start again."}

sockets = APIRouter()


def door_key(login: UUID | str) -> str:
    """Shows that it's the checker that connects."""
    return hmac.new(derive("login browser"), str(login).encode(), sha256).hexdigest()


@dataclass
class Room:
    """The two ends of one login browser. Each can leave and come back."""

    screen: WebSocket | None = None
    browser: WebSocket | None = None
    size: str | None = None  # the screen says it when it connects, which can be before the browser is there
    ended: bool = False  # the browser has said why


class Bridge:
    def __init__(self):
        self._rooms: dict[UUID, Room] = {}

    def room(self, login: UUID) -> Room:
        return self._rooms.setdefault(login, Room())

    def is_open(self, login: UUID) -> bool:
        return login in self._rooms and self._rooms[login].browser is not None

    def leave(self, login: UUID) -> None:
        room = self._rooms.get(login)
        if room and room.screen is None and room.browser is None:
            del self._rooms[login]

    async def close(self, login: UUID) -> None:
        """The user doesn't want it any more."""
        if room := self._rooms.get(login):
            browser, room.browser = room.browser, None  # a new one can come right away
            if browser:
                if room.screen:
                    await _send(room.screen, json.dumps(CLOSED))
                await _close(browser)


@sockets.websocket("/api/logins/{id}/browser")
async def screen(socket: WebSocket, id: UUID) -> None:
    app = socket.app
    if not await _is_ours(socket) or not await _is_signed_in(socket):
        await socket.close()  # before accepting, so it's answered with 403
        return
    await socket.accept()
    room = app.state.bridge.room(id)
    before, room.screen, room.ended = room.screen, socket, False
    if before:
        await _close(before, TAKEN_OVER)
    watching = asyncio.create_task(_until_signed_out(socket))
    try:
        while True:
            text = await socket.receive_text()
            if _kind(text) == "size":
                room.size = text
            if room.browser:
                await _send(room.browser, text)
    except (WebSocketDisconnect, RuntimeError, KeyError):
        pass  # KeyError: it sent something that isn't text
    finally:
        watching.cancel()
        if room.screen is socket:
            room.screen = room.size = None
        app.state.bridge.leave(id)


@sockets.websocket(INTERNAL + "{id}")
async def browser(socket: WebSocket, id: UUID) -> None:
    app = socket.app
    given = socket.headers.get("authorization", "").removeprefix("Bearer ")
    if not hmac.compare_digest(given.encode(), door_key(id).encode()):
        await socket.close()
        return
    await socket.accept()
    room = app.state.bridge.room(id)
    room.browser, room.ended = socket, False
    try:
        if room.size:
            await _send(socket, room.size)
        while True:
            message = await socket.receive()
            if message["type"] == "websocket.disconnect":
                break
            if (text := message.get("text")) is not None:
                room.ended |= _kind(text) in ("closed", "saved")
                if room.screen:
                    await _send(room.screen, text)
            elif room.screen:
                await _send(room.screen, message["bytes"])
    finally:
        if room.browser is socket:  # or else it was closed, and another one may have come
            room.browser = None
            if not room.ended and room.screen:
                await _send(room.screen, json.dumps(INTERRUPTED))
            # If the checker stopped, another one would open the browser again, for nobody.
            async with app.state.sessions.begin() as db:
                await queue.remove(db, "sign_in", id)
        app.state.bridge.leave(id)


def _kind(text: str) -> str | None:
    try:
        return json.loads(text).get("t")
    except (ValueError, AttributeError):
        return None


async def _send(socket: WebSocket, data: str | bytes) -> None:
    with suppress(WebSocketDisconnect, RuntimeError):  # it has just gone
        await (socket.send_text(data) if isinstance(data, str) else socket.send_bytes(data))


async def _close(socket: WebSocket, code: int = 1000) -> None:
    with suppress(WebSocketDisconnect, RuntimeError):
        await socket.close(code)


async def _is_ours(socket: WebSocket) -> bool:
    """Whether a page of this app connects. Browsers allow any website to open a WebSocket to any address."""
    origin = urlsplit(socket.headers.get("origin", "")).netloc
    if not origin:
        return False
    if origin in (socket.headers.get("host"), socket.headers.get("x-forwarded-host")):
        return True
    # Behind another proxy, the app may only know its address from the settings.
    async with socket.app.state.sessions() as db:
        account = await get_account(db)
    return bool(account and account.app_address and urlsplit(account.app_address).netloc == origin)


async def _is_signed_in(socket: WebSocket) -> bool:
    async with socket.app.state.sessions() as db:
        now = socket.app.state.clock()
        return await find_sign_in(db, socket.cookies.get(COOKIE), now) is not None


async def _until_signed_out(socket: WebSocket) -> None:
    while await _is_signed_in(socket):
        await asyncio.sleep(LOOK_EVERY)
    await _close(socket, SIGNED_OUT)
