"""Tells open screens that something is new.

Whoever saves something calls `tell` in the same transaction, in the API or in the checker.
PostgreSQL passes it on once it's saved, and the API sends it to every open screen.
"""

import asyncio
import json
import time
from collections.abc import AsyncIterator
from typing import Literal
from uuid import UUID

import asyncpg
from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.account.routes import COOKIE
from app.account.service import find_sign_in

CHANNEL = "megoo"
HEARTBEAT = 20  # seconds. Often enough for proxies not to end a quiet connection
RECONNECT_AFTER = 2
MOST_WAITING = 100

Kind = Literal["watch", "change", "preview", "telegram", "login", "ai", "everything"]


async def tell(db: AsyncSession, kind: Kind, id: UUID | None) -> None:
    message = json.dumps({"kind": kind, "id": id and str(id)})
    await db.execute(text("SELECT pg_notify(:channel, :message)"), {"channel": CHANNEL, "message": message})


class Events:
    """One listening connection to the database, for all open screens."""

    def __init__(self, database_url: str):
        self._dsn = database_url.replace("+asyncpg", "", 1)
        self._screens: set[asyncio.Queue[str]] = set()

    async def run(self) -> None:
        first = True
        while True:
            try:
                await self._listen(missed_something=not first)
            except (OSError, asyncpg.PostgresError, asyncpg.InterfaceError, TimeoutError):
                pass
            first = False
            await asyncio.sleep(RECONNECT_AFTER)

    async def _listen(self, missed_something: bool) -> None:
        connection = await asyncpg.connect(self._dsn, timeout=10)
        try:
            lost = asyncio.Event()
            connection.add_termination_listener(lambda _: lost.set())
            await connection.add_listener(CHANNEL, lambda _, __, ___, message: self._pass_on(message))
            if missed_something:
                self._pass_on(EVERYTHING)
            await lost.wait()
        finally:
            await connection.close(timeout=5)

    def _pass_on(self, message: str) -> None:
        for screen in self._screens:
            if screen.qsize() >= MOST_WAITING:
                while not screen.empty():
                    screen.get_nowait()
                screen.put_nowait(EVERYTHING)
            else:
                screen.put_nowait(message)

    async def stream(self, request: Request) -> AsyncIterator[str]:
        screen: asyncio.Queue[str] = asyncio.Queue()
        self._screens.add(screen)
        try:
            yield ": connected\n\n"
            check_at = time.monotonic() + HEARTBEAT
            while True:
                try:
                    async with asyncio.timeout(max(0, check_at - time.monotonic())):
                        message = await screen.get()
                    yield f"data: {message}\n\n"
                    continue
                except TimeoutError:
                    pass
                if not await _is_signed_in(request):
                    return
                yield ": still here\n\n"
                check_at = time.monotonic() + HEARTBEAT
        finally:
            self._screens.discard(screen)


EVERYTHING = json.dumps({"kind": "everything", "id": None})


async def _is_signed_in(request: Request) -> bool:
    async with request.app.state.sessions() as db:
        return await find_sign_in(db, request.cookies.get(COOKIE), request.app.state.clock()) is not None


router = APIRouter()


@router.get("/events")
async def listen(request: Request) -> StreamingResponse:
    return StreamingResponse(
        request.app.state.events.stream(request),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )
