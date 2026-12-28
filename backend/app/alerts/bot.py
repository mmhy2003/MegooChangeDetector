"""Listens to what's written to the user's Telegram bot, and to its buttons. Part of the checker."""

import asyncio
import logging
from collections.abc import Awaitable
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, AsyncSession, async_sessionmaker

from app.alerts.channel import GaveUp, TryLater, set_problem
from app.alerts.models import ChannelProblem, TelegramBot
from app.alerts.telegram import BAD_TOKEN, Refused, Telegram, ask, read_token
from app.changes import service as changes
from app.changes.models import Change
from app.clock import Clock
from app.errors import AppError
from app.events import tell
from app.watches import service as watches
from app.watches.models import Watch

log = logging.getLogger("checker")

LOCK = 0x4D65676F  # of the database. Only one checker may listen
WAIT_FOR_NEWS = 50  # seconds that Telegram keeps a question open
AFTER_A_PROBLEM = 5 * 60
AFTER_A_HICCUP = 10

USED_ELSEWHERE = "This bot is used by another program. Make a new one for Change Detector."
# As it was stored before the app was renamed.
USED_ELSEWHERE_BEFORE = "This bot is used by another program. Make a new one for Megoo."


class Bot:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        clock: Clock,
        telegram: Telegram,
        engine: AsyncEngine,
        pause: float = 2,
    ):
        self._sessions = sessions
        self._clock = clock
        self._telegram = telegram
        self._engine = engine
        self._pause = pause

    async def run(self) -> None:
        while True:
            try:
                await self._listen_alone()
            except Exception as error:
                # Not its message, which can contain a token.
                log.warning("Listening to the Telegram bot failed (%s)", type(error).__name__)
            await asyncio.sleep(self._pause)

    async def _listen_alone(self) -> None:
        engine = self._engine.execution_options(isolation_level="AUTOCOMMIT")
        async with engine.connect() as connection:
            if not await connection.scalar(select(func.pg_try_advisory_lock(LOCK))):
                return
            try:
                while True:
                    await self._listen_once(connection)
            finally:
                # The lock belongs to the connection, which would otherwise be used again.
                await connection.invalidate()

    async def _listen_once(self, connection: AsyncConnection) -> None:
        async with self._sessions() as db:
            bot = await db.get(TelegramBot, 1)
        if bot is None:
            await self._while_set_up(connection, None, asyncio.sleep(self._pause))
            return
        try:
            asking = self._get_updates(bot)
            updates = await self._while_set_up(connection, bot.setup, asking)
        except TryLater as error:
            wait = error.after.total_seconds() if error.after else AFTER_A_HICCUP
        except GaveUp as error:
            await self._save_problem(bot.setup, error.reason)
            wait = AFTER_A_PROBLEM
        else:
            await self._save_problem(bot.setup, None)
            for update in updates or []:
                if not await self._handle(bot.setup, update):
                    return
            return
        await self._while_set_up(connection, bot.setup, asyncio.sleep(wait))

    async def _get_updates(self, bot: TelegramBot) -> list[dict]:
        fields = {"timeout": WAIT_FOR_NEWS, "allowed_updates": ["message", "callback_query"]}
        if bot.last_update is not None:
            fields["offset"] = bot.last_update + 1
        try:
            return await self._telegram.call(read_token(bot), "getUpdates", fields, WAIT_FOR_NEWS + 10)
        except Refused as error:
            if error.status == 409:
                raise GaveUp(USED_ELSEWHERE) from None
            if error.status in (401, 404):
                raise GaveUp(BAD_TOKEN) from None
            raise TryLater from None

    async def _while_set_up(self, connection: AsyncConnection, setup: UUID | None, waiting: Awaitable):
        """Waits, but not any longer once the user changes the bot. Then gives back None.

        Asking the database also shows whether the connection, and with it the lock, is still there.
        """
        task = asyncio.ensure_future(waiting)
        try:
            while True:
                done, _ = await asyncio.wait({task}, timeout=self._pause)
                if done:
                    return task.result()
                if await connection.scalar(select(TelegramBot.setup)) != setup:
                    return None
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    async def _save_problem(self, setup: UUID, problem: str | None) -> None:
        async with self._sessions.begin() as db:
            if problem is None:
                # Only what listening can find out. That the user blocked the bot shows when sending.
                solved = ChannelProblem.problem.in_([USED_ELSEWHERE, USED_ELSEWHERE_BEFORE, BAD_TOKEN])
                await db.execute(delete(ChannelProblem).where(ChannelProblem.channel == "telegram", solved))
            elif await db.scalar(select(TelegramBot.setup)) == setup:
                await set_problem(db, "telegram", problem, self._clock())
                await tell(db, "telegram", None)

    # What people do

    async def _handle(self, setup: UUID, update: dict) -> bool:
        """Once and never again, even if it goes wrong. False if the user has changed the bot."""
        answer = None
        try:
            async with self._sessions.begin() as db:
                bot = await db.get(TelegramBot, 1, with_for_update=True)
                if bot is None or bot.setup != setup:
                    return False
                bot.last_update = update["update_id"]
                if "callback_query" in update:
                    answer = await self._tapped(db, bot, update["callback_query"])
                else:
                    await self._written(db, bot, update.get("message") or {})
        except Exception as error:
            log.error("Something sent to the Telegram bot couldn't be handled (%s)", type(error).__name__)
            async with self._sessions.begin() as db:
                bot = await db.get(TelegramBot, 1, with_for_update=True)
                if bot is not None and bot.setup == setup:
                    bot.last_update = update["update_id"]
            return True
        if answer is not None:
            await self._answer(read_token(bot), bot.chat, *answer)
        return True

    async def _written(self, db: AsyncSession, bot: TelegramBot, message: dict) -> None:
        chat, text = message.get("chat") or {}, message.get("text") or ""
        if chat.get("type") == "private" and text.startswith("/start "):
            code = text.removeprefix("/start ").strip()
            if ask(bot, code, chat["id"], _name(message.get("from") or chat), self._clock()):
                await tell(db, "telegram", None)
                return
        log.info("The Telegram bot ignored a message")

    async def _tapped(self, db: AsyncSession, bot: TelegramBot, query: dict):
        """Does what the button says. Gives back what to answer, or nothing to strangers."""
        message = query.get("message") or {}
        chat, person = (message.get("chat") or {}).get("id"), (query.get("from") or {}).get("id")
        if bot.chat is None or chat != bot.chat or person != bot.chat:
            log.info("The Telegram bot ignored a button")
            return None
        action, _, id = (query.get("data") or "").partition(":")
        try:
            if action == "p":
                watch, text = await watches.pause(db, UUID(id)), "Paused"
            elif action == "r":
                watch, text = await watches.resume(db, UUID(id), self._clock()), "Resumed"
            elif action == "n":
                about = await changes.correct(db, UUID(id), "not_useful", self._clock())
                watch, text = await watches.get(db, about.watch_id), "Thanks. AI will remember that."
            else:
                return query["id"], "", None, None, None
        except ValueError:
            return query["id"], "", None, None, None
        except AppError as error:  # it was deleted
            return query["id"], error.message, None, None, None
        return query["id"], text, message["message_id"], watch, await _change_in(db, message)

    async def _answer(
        self,
        token: str,
        chat: int,
        query: str,
        text: str,
        message: int | None,
        watch: Watch | None,
        about: Change | None,
    ) -> None:
        try:
            more = {"text": text} if text else {}
            await self._telegram.call(token, "answerCallbackQuery", {"callback_query_id": query, **more})
        except (Refused, TryLater):
            pass  # too late to answer. What the button does was done
        if watch is None:
            return
        try:
            await self._telegram.change_buttons(token, chat, message, watch, about)
        except (Refused, TryLater):
            pass


async def _change_in(db: AsyncSession, message: dict) -> Change | None:
    """The change that a message is about, if it has a button for that."""
    for row in (message.get("reply_markup") or {}).get("inline_keyboard") or []:
        for button in row:
            action, _, id = (button.get("callback_data") or "").partition(":")
            if action == "n":
                return await db.get(Change, UUID(id))
    return None


def _name(person: dict) -> str:
    name = " ".join(person[part] for part in ("first_name", "last_name") if person.get(part))
    return f"{name} (@{person['username']})" if person.get("username") else name
