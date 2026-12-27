import json

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.ai.asking import Asker
from app.ai.jobs import Trials
from app.ai.models import AiModel
from app.jobs import queue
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
