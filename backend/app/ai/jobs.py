"""What the checker does with AI."""

import asyncio
from collections.abc import Sequence
from datetime import datetime, timedelta
from time import monotonic

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import selectinload

from app.ai.asking import AiFailed, Asker
from app.ai.judging import Changed, Judgement, question, understand
from app.ai.models import AiModel
from app.ai.service import model_for
from app.alerts.channel import Channels
from app.alerts.service import alert_about_change
from app.changes.models import Change
from app.clock import Clock
from app.events import tell
from app.jobs import queue
from app.jobs.models import Job
from app.watches.models import Watch

MOST_TRIES = 2
SLOW = 20  # seconds
TOO_LATE = timedelta(minutes=10)  # after the change was found. Then the alert goes out without AI
# What a model is tried out with: the wish, the change, and whether it matters.
TRIAL = [
    ("the price falls below 500", Changed("Price", "$620", "$480", None), True),
    ("a slot opens", Changed("Appointments", "Updated at 10:01", "Updated at 10:06", None), False),
]


class Trials:
    """Does jobs of the kind "try_model": finds out whether a model answers."""

    def __init__(self, sessions: async_sessionmaker[AsyncSession], asker: Asker, clock: Clock):
        self.sessions = sessions
        self.asker = asker
        self.clock = clock

    async def run(self, job: Job) -> None:
        async with self.sessions.begin() as db:
            model = await db.get(AiModel, job.subject)
            if model is None:
                await queue.finish(db, job)
                return
        works, note = False, None
        if job.tries <= MOST_TRIES:
            try:
                note = await self._try(model)
                works = True
            except AiFailed:
                pass  # the asker has written down why
        async with self.sessions.begin() as db:
            if not await queue.finish(db, job):
                return  # it was changed meanwhile, and is tried again
            model = await db.get(AiModel, model.id, with_for_update=True)
            if model is None:
                return
            model.trying = False
            model.works = model.works or works
            model.note = note if works else model.note
            if not works and model.problem is None:
                model.problem, model.problem_since = "failed", self.clock()
            await tell(db, "ai", model.id)

    async def _try(self, model: AiModel) -> str | None:
        """What the user should know about it."""
        right, longest = True, 0
        for wish, changed, matters in TRIAL:
            start = monotonic()
            asked, shortened = question(wish, [changed], [])
            answer = await self.asker.ask(model, asked)
            longest = max(longest, round(monotonic() - start))
            right &= understand(answer, wish, [changed], shortened).alert is matters
        notes = [] if right else ["It answered, but got a simple example wrong."]
        if longest >= SLOW:
            notes.append(f"It took {longest} seconds to answer. Alerts will be that much later.")
        return " ".join(notes) or None


async def judge_or_alert(
    db: AsyncSession, watch: Watch, change: Change, now: datetime, channels: Channels
) -> None:
    """Call when a change is saved. If AI is to look at it, the alert waits for that."""
    change.wish = watch.wish
    if await model_for(db, watch) is None:
        await alert_about_change(db, watch, change, now, channels)
        return
    change.verdict = "waiting"
    # One group for each watch, so that its changes are judged one by one.
    await queue.put(db, "judge", change.id, now, group=watch.id)


class Judging:
    """Does jobs of the kind "judge": has AI look at a change, and then alerts or doesn't."""

    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        asker: Asker,
        clock: Clock,
        channels: Channels | None = None,
    ):
        self.sessions = sessions
        self.asker = asker
        self.clock = clock
        self.channels = channels or {}

    async def run(self, job: Job) -> None:
        with_texts = [selectinload(Change.texts)]
        async with self.sessions.begin() as db:
            change = await db.get(Change, job.subject, options=with_texts)
            if change is None or change.verdict != "waiting":
                await queue.finish(db, job)
                return
            watch = await db.get(Watch, change.watch_id)
            model = await model_for(db, watch)
            told = {area.id: area.told for area in watch.areas}
            changed = [Changed(t.name, t.before, t.after, told.get(t.area_id)) for t in change.texts]

        judgement = None
        in_time = self.clock() - change.found_at <= TOO_LATE
        if model is not None and in_time and job.tries <= MOST_TRIES:
            judgement = await self._judge(model, change.wish, changed)

        async with self.sessions.begin() as db:
            if not await queue.finish(db, job):
                return
            lock = {"with_for_update": True, "populate_existing": True}
            watch = await db.get(Watch, change.watch_id, **lock)
            change = await db.get(Change, change.id, options=with_texts, **lock)
            if watch is None or change is None or change.verdict != "waiting":
                return
            now = self.clock()
            change.verdict = "failed"
            if judgement:
                change.verdict = "alert" if judgement.alert else "ignored"
                change.reason, change.model_name = judgement.reason, model.name
                change.summary, change.highlight = judgement.summary, judgement.highlight
            if change.verdict == "ignored":
                change.read_at = now  # nothing the user has to look at
            else:
                await alert_about_change(db, watch, change, now, self.channels)
            await tell(db, "change", change.id)

    async def _judge(self, model: AiModel, wish: str, changed: Sequence[Changed]) -> Judgement | None:
        """None if AI couldn't."""
        # In a thread, because comparing long texts takes a while.
        asked, shortened = await asyncio.to_thread(question, wish, changed, [])
        try:
            answer = await self.asker.ask(model, asked)
        except AiFailed:
            return None  # the asker has written down why
        return await asyncio.to_thread(understand, answer, wish, changed, shortened)
