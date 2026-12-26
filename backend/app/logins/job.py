"""Runs the login browser for a user who is signing in. Part of the checker."""

import asyncio
import json
import logging
from contextlib import suppress
from uuid import UUID

import aiohttp
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.clock import Clock
from app.jobs import queue
from app.jobs.models import Job
from app.logins import service
from app.logins.bridge import INTERNAL, door_key
from app.logins.browser import IDLE, LoginBrowser, Result
from app.logins.sessions import Session
from app.pages.browser import Chrome
from app.pages.loading import PageError
from app.vault import VaultError

log = logging.getLogger("checker")


class SignIns:
    """Does jobs of the kind "sign_in"."""

    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        chrome: Chrome,
        clock: Clock,
        api_address: str,
        idle: float = IDLE,
    ):
        self._sessions = sessions
        self._chrome = chrome
        self._clock = clock
        self._api = api_address
        self._idle = idle
        self.open: LoginBrowser | None = None

    async def run(self, job: Job) -> None:
        try:
            await self._run(job.subject)
        except (aiohttp.ClientError, OSError) as error:
            log.warning("The login browser lost the API (%s)", type(error).__name__)
        finally:
            # Whatever happened, it's over. The user starts again if they want to.
            async with self._sessions.begin() as db:
                await queue.finish(db, job)

    async def _run(self, id: UUID) -> None:
        async with self._sessions() as db:
            login = await service.get(db, id, session=True)
        headers = {"Authorization": f"Bearer {door_key(id)}"}
        async with (
            aiohttp.ClientSession() as http,
            http.ws_connect(self._api + INTERNAL + str(id), headers=headers, heartbeat=20) as socket,
        ):

            async def send(message: dict | bytes) -> None:
                with suppress(ConnectionError, RuntimeError):  # the loop below notices as well
                    if isinstance(message, bytes):
                        await socket.send_bytes(message)
                    else:
                        await socket.send_json(message)

            async def save(result: Result) -> int:
                async with self._sessions.begin() as db:
                    args = (id, result.session, result.marks, result.test_url, self._clock())
                    login = await service.signed_in(db, *args)
                    found = (await service.watches_of(db, [login]))[id]
                    return sum(not watch.paused for watch in found)

            try:
                chrome = await self._chrome.browser()
            except PageError:
                message = "The app's browser isn't running at the moment. Try again in a minute."
                await send({"t": "closed", "code": "no_browser", "message": message})
                return
            self.open = LoginBrowser(
                chrome, login.sign_in_url, login.test_url, _old_session(login), send, save, self._idle
            )
            try:
                reading = asyncio.create_task(self._read(socket, self.open))
                over = asyncio.create_task(self.open.over.wait())
                await asyncio.wait({reading, over}, return_when=asyncio.FIRST_COMPLETED)
                for task in (reading, over):
                    task.cancel()
                await asyncio.gather(reading, over, return_exceptions=True)
            finally:
                await self.open.close()
                self.open = None

    async def _read(self, socket: aiohttp.ClientWebSocketResponse, browser: LoginBrowser) -> None:
        async for message in socket:
            if message.type == aiohttp.WSMsgType.TEXT:
                browser.receive(json.loads(message.data))


def _old_session(login) -> Session | None:
    """Like a returning visitor: a site that remembers the browser may not ask for a code again."""
    try:
        return service.read_session(login)
    except VaultError:
        return None
