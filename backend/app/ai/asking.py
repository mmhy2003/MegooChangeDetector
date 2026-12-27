"""Asks a model through the container "ai", the only place where LiteLLM runs."""

import asyncio
import json
import time
from collections import deque
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

import aiohttp
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.account.service import get_account
from app.ai.models import AiModel, AiUsage
from app.ai.problems import is_local
from app.clock import Clock
from app.config import get_settings
from app.events import tell
from app.jobs.lane import step_aside
from app.vault import VaultError, unseal

LIMITS = {True: 180, False: 60}  # seconds, for local models and for the others
TO_LOAD = 60  # seconds more: with the first question, LiteLLM has to be loaded
AT_ONCE = {True: 1, False: 2}  # questions to one model
PAUSE = 5  # seconds before the second try
# What may be better in a moment. An answer that doesn't fit is asked for again at once.
PASSES = ("too_many", "unreachable", "failed")


@dataclass(frozen=True)
class Question:
    system: str = field(repr=False)
    user: str = field(repr=False)
    schema: dict[str, Any] = field(repr=False)  # of the answer
    longest_answer: int  # tokens


class AiFailed(Exception):
    """No answer. The codes are in problems.py."""

    def __init__(self, code: str, detail: str | None = None):
        super().__init__(code)
        self.code = code
        self.detail = detail


class Line:
    """Who may ask a model next. What someone is waiting for on the screen goes first."""

    def __init__(self, at_once: int):
        self._free = at_once
        self._urgent: deque[asyncio.Future] = deque()
        self._others: deque[asyncio.Future] = deque()

    @asynccontextmanager
    async def turn(self, urgent: bool) -> AsyncIterator[None]:
        if self._free > 0:
            self._free -= 1
        else:
            mine = asyncio.get_running_loop().create_future()
            (self._urgent if urgent else self._others).append(mine)
            try:
                await mine
            except asyncio.CancelledError:
                if mine.done() and not mine.cancelled():
                    self._next()  # it was its turn just now
                raise
        try:
            yield
        finally:
            self._next()

    def _next(self) -> None:
        for waiting in (self._urgent, self._others):
            while waiting:
                next_one = waiting.popleft()
                if not next_one.done():  # or else it has given up
                    next_one.set_result(None)
                    return
        self._free += 1


class Asker:
    def __init__(
        self, sessions: async_sessionmaker[AsyncSession], clock: Clock, address: str, pause: float = PAUSE
    ):
        self._sessions = sessions
        self._clock = clock
        self._address = address
        self._pause = pause
        self._lines: dict[UUID, Line] = {}  # one for each model, so that a slow one holds up nobody else

    async def ask(
        self,
        model: AiModel,
        question: Question,
        limit: float | None = None,
        *,
        wait: float | None = None,
        urgent: bool = False,
    ) -> dict[str, Any]:
        """The answer, which fits the question's schema. Raises AiFailed.

        `limit` is in seconds, and for both tries together. `wait` is how long it may wait for its turn.
        """
        local = is_local(model.provider, model.model)
        line = self._lines.setdefault(model.id, Line(AT_ONCE[local]))
        turn = line.turn(urgent)
        try:
            async with step_aside():
                try:
                    async with asyncio.timeout(wait):
                        await turn.__aenter__()
                except TimeoutError:
                    raise AiFailed("too_slow") from None
                try:
                    answer = await self._ask_twice(model, question, limit or LIMITS[local])
                finally:
                    await turn.__aexit__(None, None, None)
        except AiFailed as failed:
            await self._save_problem(model.id, failed)
            raise
        if model.problem is not None:
            await self._save_problem(model.id, None)
        return answer

    async def _ask_twice(self, model: AiModel, question: Question, limit: float) -> dict[str, Any]:
        until = time.monotonic() + limit
        try:
            return await self._ask_once(model, question, until)
        except AiFailed as failed:
            if failed.code != "bad_answer" and failed.code not in PASSES:
                raise
            await asyncio.sleep(self._pause if failed.code in PASSES else 0)
            if time.monotonic() >= until:
                raise
        return await self._ask_once(model, question, until)

    async def _ask_once(self, model: AiModel, question: Question, until: float) -> dict[str, Any]:
        seconds = max(1.0, until - time.monotonic())
        try:
            key = unseal(model.key) if model.key else None
        except VaultError:
            raise AiFailed("refused_key") from None
        body = {
            "provider": model.provider,
            "model": model.model,
            "key": key,
            "address": model.address,
            "system": question.system,
            "user": question.user,
            "schema": question.schema,
            "seconds": seconds,
            "longest_answer": question.longest_answer,
        }
        limit = aiohttp.ClientTimeout(total=seconds + TO_LOAD, sock_connect=5)
        try:
            async with (
                aiohttp.ClientSession(timeout=limit) as http,
                http.post(f"{self._address}/ask", json=body) as response,
            ):
                result = json.loads(await response.read())
        except TimeoutError:
            raise AiFailed("too_slow") from None
        except (aiohttp.ClientError, OSError, ValueError):
            raise AiFailed("helper_down") from None  # not the error itself, which could contain the question
        await self._count(model.id, result.get("tokens_in", 0), result.get("tokens_out", 0))
        if "answer" not in result:
            raise AiFailed(result.get("error", "failed"), ", ".join(result.get("has", [])) or None)
        return result["answer"]

    async def _count(self, id: UUID, tokens_in: int, tokens_out: int) -> None:
        async with self._sessions.begin() as db:
            if await db.get(AiModel, id, with_for_update={"key_share": True}) is None:
                return  # deleted meanwhile
            new = {"requests": 1, "tokens_in": tokens_in, "tokens_out": tokens_out}
            month = await this_month(db, self._clock)
            row = insert(AiUsage).values(model_id=id, month=month, **new)
            added = {name: getattr(AiUsage, name) + row.excluded[name] for name in new}
            await db.execute(row.on_conflict_do_update(index_elements=["model_id", "month"], set_=added))

    async def _save_problem(self, id: UUID, failed: AiFailed | None) -> None:
        async with self._sessions.begin() as db:
            model = await db.get(AiModel, id, with_for_update=True)
            if model is None or (failed is None and model.problem is None):
                return
            if failed is None:
                model.problem = model.problem_detail = model.problem_since = None
            else:
                model.problem_since = model.problem_since or self._clock()
                model.problem, model.problem_detail = failed.code, failed.detail
            await tell(db, "ai", id)


async def this_month(db: AsyncSession, clock: Clock):
    account = await get_account(db)
    return clock().astimezone(ZoneInfo(account.timezone if account else "UTC")).date().replace(day=1)


def make_asker(sessions: async_sessionmaker[AsyncSession], clock: Clock) -> Asker:
    return Asker(sessions, clock, get_settings().ai_address)
