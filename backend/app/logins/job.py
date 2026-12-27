"""Runs the login browser for a user who is signing in. Part of the checker."""

import asyncio
import json
import logging
from contextlib import suppress
from uuid import UUID

import aiohttp
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.checks.problems import explain
from app.clock import Clock
from app.cloudflare.ways import Doors, make_doors
from app.jobs import queue
from app.jobs.models import Job
from app.logins import service
from app.logins.automatic import REASONS, DidNotWork, sign_in
from app.logins.bridge import INTERNAL, door_key
from app.logins.browser import IDLE, LoginBrowser, Result
from app.logins.sessions import Session, SessionTooLarge
from app.logins.visits import access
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
        look_every: float = 5,
        doors: Doors | None = None,
    ):
        self._doors = doors or make_doors(sessions, clock)
        self._sessions = sessions
        self._chrome = chrome
        self._clock = clock
        self._api = api_address
        self._idle = idle
        self._look_every = look_every
        self.open: LoginBrowser | None = None

    async def run(self, job: Job) -> None:
        try:
            await self._run(job)
        except (aiohttp.ClientError, OSError) as error:
            log.warning("The login browser lost the API (%s)", type(error).__name__)
        finally:
            # Whatever happened, it's over. The user starts again if they want to.
            async with self._sessions.begin() as db:
                await queue.finish(db, job)

    async def _run(self, job: Job) -> None:
        id: UUID = job.subject
        if job.tries > 1:
            return  # it was interrupted, and nobody is looking at it any more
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
                chrome,
                login.sign_in_url,
                login.test_url,
                _old_session(login),
                send,
                save,
                self._doors,
                self._idle,
            )
            try:
                reading = asyncio.create_task(self._read(socket, self.open))
                over = asyncio.create_task(self.open.over.wait())
                gone = asyncio.create_task(self._until_gone(job))
                tasks = {reading, over, gone}
                await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
            finally:
                await self.open.close()
                self.open = None

    async def _until_gone(self, job: Job) -> None:
        """Nobody else can sign in while this one is open, so it ends when nobody wants it any more."""
        while True:
            await asyncio.sleep(self._look_every)
            with suppress(SQLAlchemyError, OSError):  # the database is away for a moment
                async with self._sessions.begin() as db:
                    if not await queue.keep(db, job, self._clock()):
                        return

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


class Tries:
    """Does jobs of the kind "try_sign_in": the first time that the app signs in for the user."""

    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        chrome: Chrome,
        clock: Clock,
        doors: Doors | None = None,
    ):
        self._doors = doors or make_doors(sessions, clock)
        self._sessions = sessions
        self._chrome = chrome
        self._clock = clock

    async def run(self, job: Job) -> None:
        async with self._sessions.begin() as db:
            row = await service.get(db, job.subject, session=True)
            login = await access(db, row.id, any_state=True)
            credentials = service.read_credentials(row)
        message = None
        try:
            if job.tries > 1:
                raise DidNotWork("stopped")  # it may have typed the password already
            if login.marks is None:
                raise DidNotWork("sign_in_first")  # ENCRYPTION_KEY has changed
            session, origin = await sign_in(await self._chrome.browser(), login, credentials, self._doors)
        except DidNotWork as error:
            message = error.message
        except PageError as error:
            message = f"{explain(error.code, error.detail).title}."
        async with self._sessions.begin() as db:
            if not await queue.finish(db, job):
                return  # the user has turned it off, or on again
            if message is None:
                try:
                    row = await service.signed_in(db, job.subject, session, None, None, self._clock())
                    row.automatic, row.password_origin = "on", origin
                    return
                except SessionTooLarge:
                    message = REASONS["not_signed_in"]
            await service.forget_automatic(db, job.subject, message)
