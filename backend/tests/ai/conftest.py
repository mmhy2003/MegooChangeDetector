import json

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.ai.asking import Asker
from app.ai.jobs import Judging, Trials, judge_or_alert
from app.ai.models import AiModel
from app.alerts.models import Alert
from app.changes.describe import describe
from app.changes.models import Change, ChangedText
from app.jobs import queue
from app.watches import service
from app.watches.models import Watch
from app.watches.schemas import WatchIn
from tests.alerts.pretend import PretendService


def judged(matters="yes", summary="", highlight="", reason="Because"):
    answer = {"reason": reason, "matters": matters, "summary": summary, "highlight": highlight}
    return {"answer": answer, "tokens_in": 70, "tokens_out": 30}


OK = judged()


def failed(code, **more):
    return {"error": code, "after": None, "has": [], "tokens_in": 0, "tokens_out": 0} | more


@pytest.fixture
def container():
    """The container "ai", which gives the answers of the test, and the last one again and again.

    Without any, it gets the examples right with which models are tried out.
    """
    answers = []

    def answer(request):
        if answers:
            body = answers.pop(0) if len(answers) > 1 else answers[0]
            body = body(request) if callable(body) else body
        else:
            body = judged("no" if "Updated at" in request.json["user"] else "yes")
        return 200, {"Content-Type": "application/json"}, json.dumps(body).encode()

    service = PretendService(answer)
    service.answers = answers
    yield service
    service.stop()


@pytest.fixture
def says(container):
    def says(*answers):
        container.answers[:] = answers

    return says


@pytest.fixture
def asked(container):
    return lambda: [request.json for request in container.requests]


@pytest.fixture
def sessions(db):
    return async_sessionmaker(db.bind, expire_on_commit=False)


@pytest.fixture
def asker(sessions, clock, container):
    return Asker(sessions, clock, container.address, pause=0)


@pytest.fixture
def try_models(db, sessions, clock, asker):
    """Does what the checker does with new models."""

    async def try_models():
        while (job := await queue.take(db, clock(), ("try_model",))) is not None:
            await db.commit()
            await Trials(sessions, asker, clock).run(job)
        await db.commit()

    return try_models


@pytest.fixture
def add_model(signed_in, try_models, db):
    async def add_model(**fields):
        body = {"provider": "openai", "model": "gpt-6-luna", "key": "sk-SECRET", "understood": True} | fields
        answer = await signed_in.post("/api/ai/models", json=body)
        assert answer.status_code == 201, answer.text
        await try_models()
        return await db.scalar(
            select(AiModel).filter_by(id=answer.json()["id"]).execution_options(populate_existing=True)
        )

    return add_model


# From a change to its alert


@pytest.fixture
async def model(add_model, container, says):
    model = await add_model(name="Luna")
    container.requests.clear()
    says(judged("yes"))
    return model


@pytest.fixture
async def watch(db, signed_in, clock):
    areas = [{"name": "Price", "selector": "#p"}]
    new = WatchIn(
        url="https://shop.example/secret-path?token=1", name="Shoes", areas=areas, wish="it gets cheaper"
    )
    watch = await service.create(db, new, clock())
    watch.areas[0].text = watch.areas[0].told = "$500"
    await db.commit()
    return watch


@pytest.fixture
def change(sessions, watch, clock):
    """What a check does that finds another price."""

    async def change(after):
        async with sessions.begin() as db:
            found = await db.get(Watch, watch.id)
            area = found.areas[0]
            texts = [ChangedText(position=0, area_id=area.id, name="Price", before=area.text, after=after)]
            area.text = after
            change = Change(watch_id=found.id, found_at=clock(), texts=texts, description=describe(texts))
            db.add(change)
            await db.flush()
            await judge_or_alert(db, found, change, clock(), {})
        clock.advance(seconds=1)
        return change.id

    return change


@pytest.fixture
def judge(sessions, asker, clock):
    """Does what's to be judged. Gives back how many."""

    async def judge():
        done = 0
        while True:
            async with sessions.begin() as db:
                job = await queue.take(db, clock(), ["judge"])
            if job is None:
                return done
            await Judging(sessions, asker, clock).run(job)
            done += 1

    return judge


@pytest.fixture
def alerts(sessions):
    async def alerts():
        async with sessions() as db:
            return list(await db.scalars(select(Alert.body).order_by(Alert.created_at)))

    return alerts


@pytest.fixture
def change_with(sessions, watch, clock):
    """A change with one text for each of these: ai, yes or no."""

    async def change_with(*decides):
        async with sessions.begin() as db:
            found = await db.get(Watch, watch.id)
            texts = [
                ChangedText(
                    position=i,
                    name=f"Part {i}",
                    before="$500",
                    after=f"$49{i}",
                    decides=who,
                    said=f"It says {who}" if who == "yes" else None,
                    reason=f"$49{i} isn't below 45" if who == "no" else None,
                )
                for i, who in enumerate(decides)
            ]
            change = Change(watch_id=found.id, found_at=clock(), texts=texts, description=describe(texts))
            db.add(change)
            await db.flush()
            await judge_or_alert(db, found, change, clock(), {})
        clock.advance(seconds=1)
        return change.id

    return change_with
