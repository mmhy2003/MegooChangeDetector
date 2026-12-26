import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.alerts.models import Alert, Delivery
from app.alerts.sending import Deliveries
from app.alerts.service import alert_about_change, alert_about_problem
from app.changes.models import Change, ChangedText
from app.jobs import queue
from app.jobs.models import Job
from app.watches import service
from app.watches.schemas import WatchIn


class PretendChannel:
    """Does what the test says, and remembers what it was asked to send."""

    def __init__(self):
        self.ready = True
        self.answers = []  # exceptions to raise, one per try. Afterwards it works
        self.sent = []

    async def is_ready(self, db):
        return self.ready

    async def send(self, alert):
        if self.answers:
            raise self.answers.pop(0)
        self.sent.append(alert)


@pytest.fixture
def sessions(db):
    return async_sessionmaker(db.bind, expire_on_commit=False)


@pytest.fixture
def push():
    return PretendChannel()


@pytest.fixture
def telegram():
    return PretendChannel()


@pytest.fixture
def channels(push, telegram):
    return {"push": push, "telegram": telegram}


@pytest.fixture
async def watch(db, signed_in, clock):
    watch = await service.create(
        db,
        WatchIn(url="https://x.com", name="Order 4821", areas=[{"name": "Date", "selector": "#d"}]),
        clock(),
    )
    await db.commit()
    return watch


@pytest.fixture
def change(db, watch, channels, clock):
    """Saves a change of the watch, and alerts about it."""

    async def change(description="Date: 1 → 2"):
        text = ChangedText(position=0, name="Date", before="1", after="2")
        change = Change(watch_id=watch.id, found_at=clock(), texts=[text], description=description)
        db.add(change)
        await db.flush()
        await alert_about_change(db, watch, change, clock(), channels)
        await db.commit()
        return change

    return change


@pytest.fixture
def problem(db, watch, channels, clock):
    async def problem(failures, code="not_there"):
        if failures == 1:
            watch.problem_since = clock()
        watch.problem, watch.failures = code, failures
        await alert_about_problem(db, watch, clock(), channels)
        await db.commit()

    return problem


@pytest.fixture
def deliver(db, sessions, channels, clock):
    """Does all deliveries that are due, the way the checker does. Gives back how many."""

    async def deliver():
        done = 0
        while True:
            async with sessions.begin() as session:
                job = await queue.take(session, clock(), ["deliver"])
            if job is None:
                return done
            await Deliveries(sessions, channels, clock).run(job)
            done += 1

    return deliver


@pytest.fixture
def deliveries(sessions):
    async def deliveries():
        async with sessions() as db:
            found = await db.scalars(
                select(Delivery).join(Alert).order_by(Alert.created_at, Delivery.channel)
            )
            return [(d.channel, d.state) for d in found]

    return deliveries


@pytest.fixture
def alerts(sessions):
    async def alerts():
        async with sessions() as db:
            return list(await db.scalars(select(Alert).order_by(Alert.created_at)))

    return alerts


@pytest.fixture
def next_try(db, clock):
    async def next_try():
        db.expire_all()
        run_at = await db.scalar(select(Job.run_at).where(Job.kind == "deliver"))
        return run_at and run_at - clock()

    return next_try
