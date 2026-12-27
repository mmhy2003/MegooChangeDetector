"""What the checker does with AI."""

import asyncio
from collections.abc import Sequence
from dataclasses import asdict
from datetime import datetime, timedelta
from time import monotonic

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import selectinload

from app.ai import outline
from app.ai.asking import AiFailed, Asker, Question, Wanted, same_model
from app.ai.judging import Changed, Judgement, example, question, understand
from app.ai.models import AiModel
from app.ai.problems import explain, is_local
from app.ai.service import model_for
from app.alerts.channel import Channels
from app.alerts.service import alert_about_change
from app.changes.models import Change, ChangedText
from app.changes.service import corrections
from app.clock import Clock
from app.events import tell
from app.jobs import queue
from app.jobs.models import Job
from app.pages.models import Preview
from app.watches.models import Watch

MOST_TRIES = 2
MOST_EXAMPLES = 6  # corrections in one question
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
            # First the model and then the job, as when the user changes it. Or both could wait for ever.
            model = await db.get(AiModel, model.id, with_for_update=True, populate_existing=True)
            if not await queue.finish(db, job) or model is None:
                return  # it was changed meanwhile, and is tried again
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
            answer = await self.asker.ask(model, asked, urgent=True)
            longest = max(longest, round(monotonic() - start))
            right &= understand(answer, wish, [changed], shortened).alert is matters
        notes = [] if right else ["It answered, but got a simple example wrong."]
        if longest >= SLOW:
            notes.append(f"It took {longest} seconds to answer. Alerts will be that much later.")
        return " ".join(notes) or None


async def judge_or_alert(
    db: AsyncSession, watch: Watch, change: Change, now: datetime, channels: Channels
) -> None:
    """Call when a change is saved, with its texts. If AI is to look at it, the alert waits for that."""
    change.wish = watch.wish
    decided = {text.decides for text in change.texts}
    if decided == {"no"}:
        change.verdict, change.reason = "ignored", change.texts[0].reason
        change.read_at = now  # nothing the user has to look at
        return
    # What a rule says is certain, so AI isn't asked about the rest.
    if "yes" in decided or await model_for(db, watch) is None:
        await alert_about_change(db, watch, change, now, channels)
        return
    change.verdict = "waiting"
    # One group for each watch, so that its changes are judged one by one.
    await queue.put(db, "judge", change.id, now, group=watch.id)


def _for_ai(change: Change) -> list[ChangedText]:
    """Without those about which a rule has decided."""
    return [text for text in change.texts if text.decides == "ai"]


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
            # For lists, `told` would only be the entries of the last alert.
            told = {area.id: area.told for area in watch.areas if area.rule == "changes"}
            changed = [Changed(t.name, t.before, t.after, told.get(t.area_id)) for t in _for_ai(change)]
            corrected = [
                (
                    [Changed(t.name, t.before, t.after, None) for t in _for_ai(c)],
                    c.feedback == "should_have_told",
                )
                for c in await corrections(db, change, MOST_EXAMPLES)
            ]

        judgement = None

        async def wanted(db: AsyncSession) -> bool:
            """Whether the user still wants this model to look at it."""
            now = await db.get(Watch, watch.id, populate_existing=True)
            chosen = now and await model_for(db, now)
            return bool(chosen) and chosen.id == model.id and await same_model(db, model)

        left = (change.found_at + TOO_LATE - self.clock()).total_seconds()
        if model is not None and left > 0 and job.tries <= MOST_TRIES:
            judgement = await self._judge(model, change.wish, changed, corrected, left, wanted)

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
            if judgement and await wanted(db):
                change.verdict = "alert" if judgement.alert else "ignored"
                change.reason, change.model_name = judgement.reason, model.name
                change.summary, change.highlight = judgement.summary, judgement.highlight
            if change.verdict == "ignored":
                change.read_at = now  # nothing the user has to look at
            else:
                await alert_about_change(db, watch, change, now, self.channels)
            await tell(db, "change", change.id)

    async def _judge(
        self,
        model: AiModel,
        wish: str,
        changed: Sequence[Changed],
        corrected: Sequence[tuple[Sequence[Changed], bool]],
        wait: float,
        wanted: Wanted,
    ) -> Judgement | None:
        """None if AI couldn't. `wait` is how many seconds it may wait for its turn."""

        def write() -> tuple[Question, bool]:
            return question(wish, changed, [example(*correction) for correction in corrected])

        asked, shortened = await asyncio.to_thread(write)  # comparing long texts takes a while
        try:
            answer = await self.asker.ask(model, asked, wait=wait, wanted=wanted)
        except AiFailed:
            return None  # the asker has written down why
        return await asyncio.to_thread(understand, answer, wish, changed, shortened)


FIND_WITHIN = {True: 300, False: 120}  # seconds, for local models and for the others. Pages are long
LONGEST_LIST = {True: 8_000, False: 40_000}  # characters
PICK_IT = "Pick it yourself."


class Finding:
    """Does jobs of the kind "suggest": has AI find on a page what the user describes."""

    def __init__(self, sessions: async_sessionmaker[AsyncSession], asker: Asker, clock: Clock):
        self.sessions = sessions
        self.asker = asker
        self.clock = clock

    async def run(self, job: Job) -> None:
        async with self.sessions.begin() as db:
            preview = await db.get(Preview, job.subject)
            if preview is None or preview.suggesting != "working":
                await queue.finish(db, job)
                return
            model = await db.get(AiModel, preview.ai_model_id) if preview.ai_model_id else None
        found = None
        if model is not None and job.tries <= MOST_TRIES:
            found = await self._find(preview, model, lambda db: queue.is_ours(db, job))
        async with self.sessions.begin() as db:
            preview = await db.get(Preview, preview.id, with_for_update=True, populate_existing=True)
            if not await queue.finish(db, job) or preview is None:
                return  # the user has asked for something else
            preview.suggesting = "failed" if found is None else "ready"
            preview.suggested = [asdict(area) for area in found or []]
            if found is None:
                model = model and await db.get(AiModel, model.id)
                why = (model and explain(model)) or "AI couldn't look at the page."
                preview.suggestion_message = f"{why} {PICK_IT}"
            elif not found:
                preview.suggestion_message = f"AI didn't find that on the page. {PICK_IT}"
            await tell(db, "preview", preview.id)

    async def _find(self, preview: Preview, model: AiModel, wanted: Wanted) -> list[outline.Suggested] | None:
        """None if AI couldn't look."""
        local = is_local(model.provider, model.model)
        on_page = preview.elements, preview.empty_places
        listed, places = await asyncio.to_thread(outline.outline, *on_page, preview.wish, LONGEST_LIST[local])
        asked = outline.question(preview.wish, preview.find, listed)
        try:
            answer = await self.asker.ask(model, asked, FIND_WITHIN[local], urgent=True, wanted=wanted)
        except AiFailed:
            return None
        return outline.chosen(answer, places)[: 1 if preview.find else None]
