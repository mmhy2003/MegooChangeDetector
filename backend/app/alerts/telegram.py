"""Alerts in Telegram, sent by a bot that the user made.

The bot's token is part of every address at Telegram. So no address, and no error that could contain
one, may end up in a log or an answer.
"""

import json
import re
import secrets
from datetime import datetime, timedelta
from html import escape
from uuid import uuid4

import aiohttp
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.account.service import get_account
from app.alerts.channel import GaveUp, TryLater, problem_solved
from app.alerts.models import Alert, TelegramBot
from app.alerts.text import shorten
from app.changes.models import Change
from app.changes.service import correction_for
from app.clock import Clock
from app.errors import AppError
from app.events import tell
from app.vault import VaultError, seal, unseal
from app.watches.models import Watch

LONGEST = 4000  # Telegram takes 4096
LONGEST_TITLE = 300
TIMEOUT = 10  # seconds
CODE_WORKS_FOR = timedelta(minutes=15)

BAD_TOKEN = "Telegram doesn't accept the bot's token any more."  # noqa: S105
BLOCKED = "The bot can't write to you. Unblock it in Telegram."
NO_CHAT = "The bot can't write to you. Connect Telegram again."
NOT_CONNECTED = "Telegram isn't connected."
UNREADABLE = "The bot's token can't be read any more. Connect Telegram again."

_TOKEN = re.compile(r"[0-9]{1,20}:[A-Za-z0-9_-]{30,100}")

Keyboard = list[list[dict[str, str]]]


class Refused(Exception):
    """Telegram understood, and said no."""

    def __init__(self, status: int, description: str):
        super().__init__(status)  # not the description, which can repeat what we sent
        self.status = status
        self.description = description.lower()


class Telegram:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], clock: Clock, address: str):
        self._sessions = sessions
        self._clock = clock
        self._address = address

    async def is_ready(self, db: AsyncSession) -> bool:
        bot = await db.get(TelegramBot, 1)
        return bot is not None and bot.chat is not None

    async def call(self, token: str, method: str, fields: dict, patience: float = TIMEOUT):
        """Asks Telegram for something. Raises Refused, or TryLater if it's not about what we asked."""
        limit = aiohttp.ClientTimeout(total=patience)
        address = f"{self._address}/bot{token}/{method}"
        try:
            async with (
                aiohttp.ClientSession(timeout=limit) as http,
                http.post(address, json=fields, allow_redirects=False) as response,
            ):
                status, answer = response.status, json.loads(await response.read())
        except (aiohttp.ClientError, TimeoutError, OSError, ValueError):
            raise TryLater from None  # the error itself can contain the address
        if not isinstance(answer, dict):
            raise TryLater
        if status == 200 and answer.get("ok"):
            return answer.get("result")
        if status == 429:
            seconds = (answer.get("parameters") or {}).get("retry_after")
            raise TryLater(timedelta(seconds=seconds) if isinstance(seconds, int) else None)
        if 400 <= status < 500:
            raise Refused(status, str(answer.get("description")))
        raise TryLater

    async def send(self, alert: Alert) -> None:
        async with self._sessions() as db:
            bot, account = await db.get(TelegramBot, 1), await get_account(db)
            watch = await db.get(Watch, alert.watch_id) if alert.watch_id else None
            change = await db.get(Change, alert.change_id) if alert.change_id else None
        if bot is None or bot.chat is None:
            raise GaveUp(NOT_CONNECTED, by_user=True)
        token = read_token(bot)
        address = _address(alert, watch, account.app_address if account else None)
        buttons = keyboard(watch, change) if alert.kind == "change" and watch else _open(address, alert.kind)
        try:
            await self._write(token, bot.chat, _text(alert), buttons)
        except Refused as error:
            if not (address and _is_about_a_button(error)):
                raise _give_up(error) from None
            try:
                await self._write(token, bot.chat, _text(alert, address), without_addresses(buttons))
            except Refused as again:
                raise _give_up(again) from None

    async def _write(self, token: str, chat: int, text: str, buttons: Keyboard | None = None) -> None:
        more = {"reply_markup": {"inline_keyboard": buttons}} if buttons else {}
        await self.call(
            token,
            "sendMessage",
            {
                "chat_id": chat,
                "text": text,
                "parse_mode": "HTML",
                "link_preview_options": {"is_disabled": True},
                **more,
            },
        )

    async def change_buttons(
        self, token: str, chat: int, message: int, watch: Watch, about: Change | None
    ) -> None:
        """`about`: the change that can still be called not useful."""

        async def change(buttons: Keyboard) -> None:
            markup = {"inline_keyboard": buttons}
            fields = {"chat_id": chat, "message_id": message, "reply_markup": markup}
            await self.call(token, "editMessageReplyMarkup", fields)

        try:
            await change(keyboard(watch, about))
        except Refused as error:
            if _is_about_a_button(error):
                await change(without_addresses(keyboard(watch, about)))

    async def send_test(self) -> None:
        body = "This is a test. Alerts arrive here."
        test = Alert(id=uuid4(), kind="test", title="Change Detector", body=body)
        try:
            await self.send(test)
        except GaveUp as error:
            raise AppError(409, "not_delivered", error.reason) from None
        except TryLater:
            message = "Telegram isn't answering at the moment. Try again in a minute."
            raise AppError(409, "not_delivered", message) from None
        async with self._sessions.begin() as db:
            await problem_solved(db, "telegram")

    async def say_hello(self) -> None:
        async with self._sessions() as db:
            bot = await db.get(TelegramBot, 1)
        if bot is None or bot.chat is None:
            return
        try:
            hello = "Connected. Alerts from Change Detector will arrive here."
            await self._write(read_token(bot), bot.chat, hello)
        except (Refused, GaveUp, TryLater):
            pass  # it's connected all the same, and Settings can send a test

    async def name_of(self, token: str) -> str:
        """The bot's username. Raises AppError if there's no such bot."""
        unknown = AppError(422, "unknown_token", "Telegram doesn't know this token.")
        if not _TOKEN.fullmatch(token):
            raise unknown
        try:
            return (await self.call(token, "getMe", {}))["username"]
        except Refused:
            raise unknown from None
        except TryLater:
            message = "Telegram can't be reached at the moment. Try again in a minute."
            raise AppError(503, "telegram_unreachable", message) from None


def read_token(bot: TelegramBot) -> str:
    try:
        return unseal(bot.token)
    except VaultError:
        raise GaveUp(UNREADABLE) from None


def _give_up(error: Refused) -> GaveUp:
    if error.status in (401, 404):  # 404: not even a possible token
        return GaveUp(BAD_TOKEN)
    if error.status == 403:
        return GaveUp(BLOCKED)
    if "chat not found" in error.description:
        return GaveUp(NO_CHAT)
    return GaveUp("Telegram refused an alert.")


def _is_about_a_button(error: Refused) -> bool:
    return error.status == 400 and "button" in error.description


# What a message looks like


def keyboard(watch: Watch, change: Change | None = None) -> Keyboard:
    """Under an alert about a change. AI can be corrected if it has decided about this one."""
    action, label = ("r", "Resume") if watch.paused else ("p", "Pause")
    open_text = "Open page" if watch.kind == "page" else "Open address"
    can_be_opened = [{"text": open_text, "url": watch.url}] if watch.can_be_opened else []
    rows = [[*can_be_opened, {"text": label, "callback_data": f"{action}:{watch.id}"}]]
    if change and not change.feedback and correction_for(change) == "not_useful":
        rows.append([{"text": "Not useful", "callback_data": f"n:{change.id}"}])
    return rows


def without_addresses(buttons: Keyboard | None) -> Keyboard:
    rows = [[button for button in row if "url" not in button] for row in buttons or []]
    return [row for row in rows if row]


def _open(address: str | None, kind: str) -> Keyboard | None:
    label = "Sign in" if kind == "sign_in" else "See the watch"
    return [[{"text": label, "url": address}]] if address else None


def _address(alert: Alert, watch: Watch | None, app_address: str | None) -> str | None:
    if alert.kind == "change":
        return watch.url if watch and watch.can_be_opened else None
    return f"{app_address}{alert.path}" if alert.kind in ("problem", "sign_in") and app_address else None


def _text(alert: Alert, address: str | None = None) -> str:
    title = shorten(alert.title, lambda text: _length(text) <= LONGEST_TITLE)
    end = f"\n\n{address}" if address else ""
    room = LONGEST - _length(f"{title}\n{end}")
    body = shorten(alert.body, lambda text: _length(text) <= room)
    return f"<b>{escape(title, quote=False)}</b>\n{escape(body + end, quote=False)}"


def _length(text: str) -> int:
    """The way Telegram counts: most emoji are two."""
    return len(text.encode("utf-16-le")) // 2


# Connecting


async def waiting_bot(db: AsyncSession, now: datetime) -> TelegramBot | None:
    """The bot, with a code that still works if it's waiting for one."""
    bot = await db.get(TelegramBot, 1, with_for_update=True)
    waits = bot is not None and bot.chat is None and bot.asking_chat is None
    if waits and not (bot.code and now - bot.code_made_at < CODE_WORKS_FOR):
        _new_code(bot, now)
        await db.flush()
    return bot


def _new_code(bot: TelegramBot, now: datetime) -> None:
    bot.code, bot.code_made_at = secrets.token_urlsafe(24), now


async def set_up(db: AsyncSession, token: str, username: str, now: datetime) -> None:
    await forget(db)
    bot = TelegramBot(id=1, token=seal(token), username=username)
    _new_code(bot, now)
    db.add(bot)
    await db.flush()


async def forget(db: AsyncSession) -> None:
    await db.execute(delete(TelegramBot))
    await problem_solved(db, "telegram")
    db.expire_all()
    await tell(db, "telegram", None)


def ask(bot: TelegramBot, code: str, chat: int, who: str, now: datetime) -> bool:
    """Someone sent this code. Whether it was the right one: then the app asks who it is."""
    if bot.code is None or now - bot.code_made_at >= CODE_WORKS_FOR:
        return False
    if not secrets.compare_digest(code.encode(), bot.code.encode()):
        return False
    bot.asking_chat, bot.asking_who, bot.code, bot.code_made_at = chat, who, None, None
    return True


async def confirm(db: AsyncSession, yes: bool, now: datetime) -> None:
    bot = await db.get(TelegramBot, 1, with_for_update=True)
    if bot is None or bot.asking_chat is None:
        raise AppError(409, "nobody_asks", "Nobody is waiting to be connected. Open the link again.")
    if yes:
        bot.chat = bot.asking_chat
    else:
        _new_code(bot, now)
    bot.asking_chat = bot.asking_who = None
    await tell(db, "telegram", None)
