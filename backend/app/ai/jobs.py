"""What the checker does with AI."""

from time import monotonic

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai.asking import AiFailed, Asker, Question
from app.ai.models import AiModel
from app.clock import Clock
from app.events import tell
from app.jobs import queue
from app.jobs.models import Job

MOST_TRIES = 2
SLOW = 20  # seconds
TRIAL = Question(
    system="You are being tried out. Answer that you work.",
    user="Do you work?",
    schema={
        "type": "object",
        "properties": {"works": {"type": "boolean"}},
        "required": ["works"],
        "additionalProperties": False,
    },
    longest_answer=100,
)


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
            start = monotonic()
            try:
                await self.asker.ask(model, TRIAL)
                works, took = True, round(monotonic() - start)
                if took >= SLOW:
                    note = f"It took {took} seconds to answer. Alerts will be that much later."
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
