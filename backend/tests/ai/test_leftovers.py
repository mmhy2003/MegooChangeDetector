"""What the review of milestone 7 had left over."""

import asyncio

import pytest
from sqlalchemy import select, update

from app.ai import service as models
from app.ai.asking import AiFailed, Asker, Question
from app.ai.jobs import Finding, Trials
from app.ai.models import AiModel
from app.jobs import queue
from app.pages.models import Preview
from app.watches import service
from app.watches.models import Area
from app.watches.schemas import WatchChange
from tests.ai.conftest import failed, judged

QUESTION = Question("rules", "page", {"type": "object"}, 300)


class HoldingAsker(Asker):
    """Answers only when the test says so."""

    def __init__(self, *args, **more):
        super().__init__(*args, **more)
        self.asked, self.stopped, self.go_on = 0, 0, asyncio.Event()

    async def _ask_once(self, model, question, until):
        self.asked += 1
        try:
            await self.go_on.wait()
        except asyncio.CancelledError:
            self.stopped += 1
            raise
        return judged()["answer"]


@pytest.fixture
def holding(sessions, clock, container):
    return HoldingAsker(sessions, clock, container.address, pause=0)


async def until(condition):
    async with asyncio.timeout(10):
        while not condition():
            await asyncio.sleep(0.01)


async def fresh(db, model):
    return await db.scalar(select(AiModel).filter_by(id=model.id).execution_options(populate_existing=True))


@pytest.mark.parametrize("first", ["trial", "user"])
async def test_trying_and_editing_a_model_at_once(first, add_model, sessions, clock, signed_in, db, asker):
    model = await add_model()

    async def user():
        async with sessions.begin() as session:
            found = await models.get(session, model.id, lock=True)
            await asyncio.sleep(0.02)
            await models.try_it(session, found, clock())

    for _ in range(12):
        await signed_in.post(f"/api/ai/models/{model.id}/try")
        async with sessions.begin() as session:
            job = await queue.take(session, clock(), ("try_model",))
        trial = Trials(sessions, asker, clock).run(job)
        async with asyncio.timeout(5):  # a deadlock ends with an error after a second
            await asyncio.gather(*([trial, user()] if first == "trial" else [user(), trial]))


async def test_a_new_question_at_the_moment_the_old_one_ends(
    add_model, sessions, clock, signed_in, db, asker, says
):
    await add_model()
    preview = Preview(url="https://x.com", state="ready", created_at=clock(), elements=[], empty_places=[])
    db.add(preview)
    await db.commit()
    says({"answer": {"areas": []}, "tokens_in": 1, "tokens_out": 1})
    for _ in range(12):
        path = f"/api/previews/{preview.id}/suggest"
        await signed_in.post(path, json={"wish": "a"})
        async with sessions.begin() as session:
            job = await queue.take(session, clock(), ("suggest",))
        _, again = await asyncio.gather(
            Finding(sessions, asker, clock).run(job), signed_in.post(path, json={"wish": "b"})
        )
        assert again.status_code == 202


async def test_an_answer_clears_a_problem_that_came_meanwhile(add_model, asker, db):
    model = await add_model()
    another = update(AiModel).values(problem="too_many")  # by another question, so this copy doesn't know
    await db.execute(another.execution_options(synchronize_session=False))
    await db.commit()
    assert model.problem is None
    await asker.ask(model, QUESTION)
    assert (await fresh(db, model)).problem is None


async def test_waiting_for_a_turn_is_not_the_models_problem(add_model, holding, db):
    model = await add_model()
    asking = [asyncio.create_task(holding.ask(model, QUESTION)) for _ in range(2)]
    await until(lambda: holding.asked == 2)
    with pytest.raises(AiFailed):
        await holding.ask(model, QUESTION, wait=0.05)
    assert (await fresh(db, model)).problem is None
    holding.go_on.set()
    await asyncio.gather(*asking)


async def test_a_change_that_waited_too_long_alerts_as_before(
    change, model, judge, says, alerts, asker, monkeypatch
):
    async def busy(*_, **__):
        raise AiFailed("busy")

    monkeypatch.setattr(asker, "ask", busy)
    await change("$490")
    await judge()
    assert await alerts() == ["Price: $500 → $490"]


async def test_an_edited_area_is_not_told_the_old_text(change, model, judge, says, db, watch, clock):
    await change("$490")
    areas = [{"id": watch.areas[0].id, "name": "Price", "selector": "#another"}]
    await service.change(db, watch.id, WatchChange(areas=areas), clock())
    await db.commit()
    says(judged("yes"))
    await judge()
    assert await db.scalar(select(Area.told).execution_options(populate_existing=True)) is None


async def test_a_replaced_question_is_stopped(add_model, holding, monkeypatch):
    monkeypatch.setattr("app.ai.asking.LOOK_EVERY", 0.05)
    model = await add_model()
    still = True

    async def wanted(_):
        return still

    asking = asyncio.create_task(holding.ask(model, QUESTION, wanted=wanted))
    await until(lambda: holding.asked == 1)
    await asyncio.sleep(0.2)
    assert not asking.done()
    still = False
    with pytest.raises(AiFailed) as error:
        await asyncio.wait_for(asking, 2)
    assert (error.value.code, holding.stopped) == ("not_wanted", 1)
    holding.go_on.set()
    assert await holding.ask(model, QUESTION)  # the line is free


async def test_stopping_the_checker_stops_the_question(add_model, holding):
    model = await add_model()
    asking = asyncio.create_task(holding.ask(model, QUESTION))
    await until(lambda: holding.asked == 1)
    asking.cancel()
    await asyncio.gather(asking, return_exceptions=True)
    assert holding.stopped == 1


async def test_a_model_that_becomes_hosted_does_two_at_a_time(add_model, holding, db):
    local = {"provider": "ollama", "address": "http://ollama:11434", "key": None}
    model = await add_model(model="a", **local)
    holding.go_on.set()
    await holding.ask(model, QUESTION)
    holding.go_on.clear()
    await db.execute(update(AiModel).values(provider="openai", address=None))
    await db.commit()
    model = await fresh(db, model)
    asking = [asyncio.create_task(holding.ask(model, QUESTION)) for _ in range(2)]
    await until(lambda: holding.asked == 3)
    holding.go_on.set()
    await asyncio.gather(*asking)


async def test_a_failure_is_still_the_models_problem(add_model, asker, says, db):
    model = await add_model()
    says(failed("no_credit"))
    with pytest.raises(AiFailed):
        await asker.ask(model, QUESTION)
    assert (await fresh(db, model)).problem == "no_credit"
