"""Questions wait for their own model, and not for others."""

import asyncio
from datetime import timedelta

import pytest

from app.ai.asking import AiFailed, Asker, Line, Question
from app.ai.jobs import Judging
from app.changes.models import Change, ChangedText
from app.checker import Checker
from app.jobs import queue
from app.watches import service
from app.watches.schemas import WatchIn
from tests.ai.conftest import judged

QUESTION = Question("rules", "page", {"type": "object"}, 300)
LOCAL = {"provider": "ollama", "address": "http://ollama:11434", "key": None}


class SlowAsker(Asker):
    """The model "slow" takes until the test says so. Notes who was asked."""

    def __init__(self, *args, **more):
        super().__init__(*args, **more)
        self.asked, self.go_on = [], asyncio.Event()

    async def _ask_once(self, model, question, until):
        self.asked.append(model.name)
        if model.name == "slow":
            await self.go_on.wait()
        return judged()["answer"]


@pytest.fixture
def slow_asker(sessions, clock, container):
    return SlowAsker(sessions, clock, container.address, pause=0)


async def until(condition):
    async with asyncio.timeout(10):
        while not condition():
            await asyncio.sleep(0.01)


async def test_a_slow_model_holds_up_nobody_else(add_model, slow_asker, sessions, clock, db, tmp_path):
    slow = await add_model(name="slow", model="slow", **LOCAL)
    quick = await add_model(name="quick")
    areas = [{"name": "Price", "selector": "#p"}]
    for model in [slow] * 8 + [quick] * 3:
        new = WatchIn(url="https://x.com", areas=areas, ai_model_id=model.id)
        watch = await service.create(db, new, clock())
        text = ChangedText(position=0, name="Price", before="1", after="2")
        change = Change(watch_id=watch.id, found_at=clock(), description="d", texts=[text], verdict="waiting")
        db.add(change)
        await db.flush()
        await queue.put(db, "judge", change.id, clock(), group=watch.id)
        await queue.remove(db, "check", watch.id)
        clock.advance(seconds=1)
    await db.commit()
    work = {"judge": Judging(sessions, slow_asker, clock).run}
    checker = Checker(sessions, clock, work, tmp_path / "alive", pause=0.02, patience=1)
    async with asyncio.TaskGroup() as group:
        group.create_task(checker.run())
        await until(lambda: slow_asker.asked.count("quick") == 3)
        assert slow_asker.asked.count("slow") == 1  # a local model does one at a time
        slow_asker.go_on.set()
        await until(lambda: slow_asker.asked.count("slow") == 8)
        checker.stop()


async def test_a_hosted_model_does_two_at_a_time(add_model, slow_asker):
    model = await add_model(name="slow")
    asking = [asyncio.create_task(slow_asker.ask(model, QUESTION)) for _ in range(5)]
    await until(lambda: len(slow_asker.asked) == 2)
    await asyncio.sleep(0.1)
    assert len(slow_asker.asked) == 2
    slow_asker.go_on.set()
    assert len(await asyncio.gather(*asking)) == 5


async def test_a_question_that_waited_too_long_is_given_up(add_model, slow_asker, db):
    model = await add_model(name="slow", model="slow", **LOCAL)
    first = asyncio.create_task(slow_asker.ask(model, QUESTION))
    await until(lambda: slow_asker.asked)
    with pytest.raises(AiFailed) as error:
        await slow_asker.ask(model, QUESTION, wait=0.05)
    assert error.value.code == "too_slow"
    slow_asker.go_on.set()
    await first
    assert await slow_asker.ask(model, QUESTION, wait=0.05)  # the line isn't blocked


async def test_judging_waits_only_as_long_as_the_alert_can(change, model, sessions, clock):
    seen = {}

    class Asks:
        async def ask(self, model, question, limit=None, **more):
            seen.update(more)
            raise AiFailed("failed")

    await change("$490")
    clock.advance(minutes=4)
    async with sessions.begin() as db:
        job = await queue.take(db, clock(), ["judge"])
    await Judging(sessions, Asks(), clock).run(job)
    assert timedelta(seconds=seen["wait"]) == timedelta(minutes=6) - timedelta(seconds=1)


async def test_who_someone_is_waiting_for_goes_first():
    line, order = Line(1), []

    async def go(name, urgent=False):
        async with line.turn(urgent):
            order.append(name)
            await asyncio.sleep(0.01)

    tasks = [asyncio.create_task(go("a"))]
    await asyncio.sleep(0)
    tasks += [asyncio.create_task(go(name, name.isupper())) for name in ("b", "c", "D")]
    await asyncio.sleep(0)
    tasks[1].cancel()  # one that gives up doesn't stop the line
    await asyncio.gather(*tasks, return_exceptions=True)
    assert order == ["a", "D", "c"]


async def test_giving_up_at_the_moment_it_would_be_its_turn():
    line = Line(1)
    entered = asyncio.Event()

    async def hold():
        async with line.turn(False):
            await entered.wait()

    async def wait():
        async with line.turn(False):
            pass

    first = asyncio.create_task(hold())
    await asyncio.sleep(0)
    second = asyncio.create_task(wait())
    await asyncio.sleep(0)
    entered.set()
    await first  # gives the turn to the second one…
    second.cancel()  # …which has just given up
    await asyncio.gather(second, return_exceptions=True)
    async with asyncio.timeout(1):
        await wait()
