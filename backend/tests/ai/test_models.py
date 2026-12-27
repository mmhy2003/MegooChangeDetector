"""AI models in Settings, and how they're asked."""

import logging
from datetime import UTC, datetime

import pytest
from sqlalchemy import func, select, text

from app.ai.asking import AiFailed, Question
from app.ai.jobs import Trials
from app.ai.models import AiModel, AiUsage
from app.jobs import queue
from app.jobs.models import Job
from app.vault import unseal
from tests.ai.conftest import OK, failed, judged

QUESTION = Question("rules", "page", {"type": "object"}, 300)
OLLAMA = {
    "provider": "ollama",
    "model": "qwen3.5:4b",
    "address": "http://host.docker.internal:11434",
    "key": None,
}


async def models(client):
    return (await client.get("/api/ai/models")).json()


async def code(answer):
    return answer.status_code, answer.json()["detail"]["code"]


async def test_needs_a_sign_in(client):
    assert (await client.get("/api/ai/models")).status_code == 401


async def test_adding_one_tries_it(signed_in, add_model, asked):
    model = await add_model(name="Luna")
    (listed,) = await models(signed_in)
    assert listed | {"id": None} == {
        "id": None,
        "name": "Luna",
        "provider": "openai",
        "model": "gpt-6-luna",
        "address": None,
        "has_key": True,
        "is_default": True,
        "state": "ready",
        "note": None,
        "problem": None,
        "requests": 2,
        "tokens_in": 140,
        "tokens_out": 60,
    }
    question, _ = asked()
    assert (question["provider"], question["model"], question["key"]) == ("openai", "gpt-6-luna", "sk-SECRET")
    assert unseal(model.key) == "sk-SECRET"


async def test_it_is_being_tried_until_the_checker_comes(signed_in, try_models, says):
    body = {"provider": "openai", "model": "gpt", "key": "wrong", "understood": True}
    assert (await signed_in.post("/api/ai/models", json=body)).json()["state"] == "trying"
    says(failed("refused_key"))
    await try_models()
    (listed,) = await models(signed_in)
    assert (listed["state"], listed["name"]) == ("failed", "gpt")
    assert listed["problem"] == "OpenAI doesn't accept the key. Enter it again."


async def test_the_first_hosted_model_needs_an_explanation(signed_in, add_model):
    body = {"provider": "anthropic", "model": "claude-haiku-5-5", "key": "k"}
    refused = await signed_in.post("/api/ai/models", json=body)
    assert await code(refused) == (422, "explain_first")
    assert "Anthropic" in refused.json()["detail"]["message"]
    await add_model(**body)
    assert (await signed_in.post("/api/ai/models", json=body | {"model": "other"})).status_code == 201
    # another company
    assert await code(await signed_in.post("/api/ai/models", json=body | {"provider": "openai"})) == (
        422,
        "explain_first",
    )
    assert (await signed_in.post("/api/ai/models", json=OLLAMA)).status_code == 201


@pytest.mark.parametrize("name", ["gpt-oss:120b-cloud", "glm-5:cloud"])
async def test_ollamas_cloud_is_not_local(signed_in, name):
    assert await code(await signed_in.post("/api/ai/models", json=OLLAMA | {"model": name})) == (
        422,
        "explain_first",
    )


@pytest.mark.parametrize(
    "fields, expected",
    [
        ({"key": None}, "key_missing"),
        ({"key": " "}, "key_missing"),
        ({"provider": "other", "address": None}, "address_missing"),
        ({"provider": "ollama", "address": ""}, "address_missing"),
        ({"provider": "ollama", "address": "ftp://x"}, "unusable_address"),
        ({"provider": "nobody"}, "invalid_input"),
        ({"model": " "}, "invalid_input"),
    ],
)
async def test_what_is_missing(signed_in, fields, expected):
    body = {"provider": "openai", "model": "m", "key": "k", "understood": True} | fields
    assert await code(await signed_in.post("/api/ai/models", json=body)) == (422, expected)


async def test_a_key_is_never_given_back(signed_in, add_model, db, caplog, says):
    caplog.set_level(logging.DEBUG)
    says(failed("failed"))
    model = await add_model(key="sk-SECRET-1")
    answers = [
        await signed_in.get("/api/ai/models"),
        await signed_in.patch(f"/api/ai/models/{model.id}", json={"name": "x"}),
        await signed_in.post(f"/api/ai/models/{model.id}/try"),
    ]
    assert all("SECRET" not in answer.text for answer in answers)
    assert "SECRET" not in caplog.text and "SECRET" not in repr(model.__dict__)
    assert b"SECRET" not in await db.scalar(select(AiModel.key))


async def test_a_new_address_needs_the_key_again(signed_in, add_model, db, try_models, asked):
    model = await add_model(provider="other", address="https://ai.example.com/v1")
    path = f"/api/ai/models/{model.id}"
    for change in ({"address": "https://thief.example"}, {"provider": "openai"}):
        assert await code(await signed_in.patch(path, json=change)) == (422, "key_again")
    new = {"address": "https://new.example.com/v1", "key": "sk-new", "understood": True}
    assert (await signed_in.patch(path, json=new)).json()["state"] == "trying"
    await try_models()
    assert [(q["address"], q["key"]) for q in asked()] == [
        *[("https://ai.example.com/v1", "sk-SECRET")] * 2,
        *[("https://new.example.com/v1", "sk-new")] * 2,
    ]


async def test_a_new_name_does_not_try_it_again(signed_in, add_model, asked, try_models):
    model = await add_model()
    answer = await signed_in.patch(f"/api/ai/models/{model.id}", json={"name": "New"})
    assert (answer.json()["name"], answer.json()["state"]) == ("New", "ready")
    await try_models()
    assert len(asked()) == 2


async def test_a_model_that_worked_stays_ready_when_a_trial_fails(signed_in, add_model, says, try_models):
    model = await add_model()
    says(failed("unreachable"))
    await signed_in.post(f"/api/ai/models/{model.id}/try")
    await try_models()
    (listed,) = await models(signed_in)
    assert (listed["state"], listed["problem"]) == ("ready", "OpenAI can't be reached.")
    says()
    await signed_in.post(f"/api/ai/models/{model.id}/try")
    await try_models()
    assert (await models(signed_in))[0]["problem"] is None


async def test_the_trial_notices_a_wrong_answer(signed_in, add_model, says):
    says(judged("yes"))  # also for a clock that ticks
    await add_model()
    (listed,) = await models(signed_in)
    assert (listed["state"], listed["note"]) == ("ready", "It answered, but got a simple example wrong.")


async def test_choosing_and_deleting_the_default(signed_in, add_model):
    first, second, third = [await add_model(name=name) for name in "abc"]

    async def default():
        return [m["name"] for m in await models(signed_in) if m["is_default"]]

    assert await default() == ["a"]
    assert (await signed_in.post(f"/api/ai/models/{second.id}/default")).status_code == 200
    assert await default() == ["b"]
    await signed_in.delete(f"/api/ai/models/{second.id}")
    assert await default() == ["a"]
    for model in (first, third):
        await signed_in.delete(f"/api/ai/models/{model.id}")
    assert await models(signed_in) == []
    assert (await signed_in.delete(f"/api/ai/models/{first.id}")).status_code == 404


async def test_deleted_or_changed_during_its_trial(signed_in, add_model, asker, sessions, clock, db):
    model = await add_model()
    path = f"/api/ai/models/{model.id}"
    await signed_in.post(f"{path}/try")
    job = await queue.take(db, clock(), ("try_model",))
    await db.commit()
    await signed_in.patch(path, json={"model": "newer"})
    await Trials(sessions, asker, clock).run(job)
    assert (await models(signed_in))[0]["state"] == "trying"  # the newer one is still to come
    job = await queue.take(db, clock(), ("try_model",))
    await db.commit()
    await signed_in.delete(path)
    await Trials(sessions, asker, clock).run(job)
    assert await db.scalar(select(func.count()).select_from(Job)) == 0


async def test_says_when_it_is_slow(signed_in, add_model, monkeypatch):
    times = iter([0, 41, 41, 50])
    monkeypatch.setattr("app.ai.jobs.monotonic", lambda: next(times))
    await add_model()
    note = (await models(signed_in))[0]["note"]
    assert note == "It took 41 seconds to answer. Alerts will be that much later."


# Asking


@pytest.mark.parametrize(
    "code, requests",
    [("bad_answer", 2), ("too_many", 2), ("unreachable", 2), ("failed", 2)]
    + [
        (code, 1)
        for code in ("refused_key", "no_credit", "unknown_model", "too_long", "refused_text", "too_slow")
    ],
)
async def test_tries_once_more_and_not_more_often(code, requests, add_model, asker, says, asked, db):
    model = await add_model()
    says(failed(code))
    with pytest.raises(AiFailed) as error:
        await asker.ask(model, QUESTION)
    assert error.value.code == code
    assert len(asked()) == 2 + requests
    await db.refresh(model)
    assert model.problem == code


async def test_the_second_try_can_work(add_model, asker, says, db):
    model = await add_model()
    says(failed("bad_answer"), OK)
    assert await asker.ask(model, QUESTION) == OK["answer"]
    await db.refresh(model)
    assert model.problem is None


async def test_a_success_ends_the_problem_and_the_time_it_began_stays(add_model, asker, says, db, clock):
    model = await add_model()
    says(failed("no_credit"))
    began = clock()
    for _ in range(2):
        with pytest.raises(AiFailed):
            await asker.ask(model, QUESTION)
        clock.advance(hours=1)
    await db.refresh(model)
    assert model.problem_since == began
    says(OK)
    await asker.ask(model, QUESTION)
    await db.refresh(model)
    assert (model.problem, model.problem_since) == (None, None)


async def test_limits_differ_for_local_and_hosted(add_model, asker, asked):
    hosted, local = await add_model(), await add_model(**OLLAMA)
    for model in (hosted, local):
        await asker.ask(model, QUESTION)
    seconds = [round(q["seconds"]) for q in asked()[-2:]]
    assert seconds == [60, 180]
    await asker.ask(local, QUESTION, limit=300)
    assert round(asked()[-1]["seconds"]) == 300


async def test_the_container_is_gone(add_model, asker, container, db):
    model = await add_model()
    container.stop()
    with pytest.raises(AiFailed) as error:
        await asker.ask(model, QUESTION)
    assert error.value.code == "helper_down"


async def test_a_key_that_cannot_be_read(add_model, asker, db, monkeypatch):
    model = await add_model()
    await db.execute(text("UPDATE ai_model SET key = 'nonsense'"))
    await db.commit()
    await db.refresh(model)
    with pytest.raises(AiFailed) as error:
        await asker.ask(model, QUESTION)
    assert error.value.code == "refused_key"


async def test_counts_by_month_where_the_user_lives(add_model, asker, says, db, clock, signed_in):
    model = await add_model()  # on 1 January, 00:00 UTC
    clock.now = datetime(2026, 1, 31, 23, 30, tzinfo=UTC)  # February in Paris
    says(failed("bad_answer", tokens_in=70, tokens_out=5), OK)
    await asker.ask(model, QUESTION)
    found = (
        await db.execute(
            select(AiUsage.month, AiUsage.requests, AiUsage.tokens_in, AiUsage.tokens_out).order_by(
                AiUsage.month
            )
        )
    ).all()
    assert [(str(month), *counts) for month, *counts in found] == [
        ("2026-01-01", 2, 140, 60),
        ("2026-02-01", 2, 140, 35),
    ]
    assert (await models(signed_in))[0]["requests"] == 2


@pytest.mark.parametrize(
    "problem, sentence",
    [
        (failed("no_credit"), "The account at OpenAI has no credit left."),
        (failed("too_many"), "OpenAI asks to wait: too many requests."),
        (failed("unknown_model"), "OpenAI doesn't know the model “gpt-6-luna”."),
        (failed("too_slow"), "gpt-6-luna takes too long to answer. A smaller model may help."),
        (failed("bad_answer"), "gpt-6-luna doesn't give usable answers. Another model may work better."),
    ],
)
async def test_problems_in_words(problem, sentence, says, add_model, signed_in):
    says(problem)
    await add_model()
    assert (await models(signed_in))[0]["problem"] == sentence


async def test_problems_of_ollama_in_words(says, add_model, signed_in):
    says(failed("unknown_model", has=["a:1", "b:2"]))
    await add_model(**OLLAMA)
    says(failed("unreachable"))
    await add_model(**OLLAMA)
    assert [m["problem"] for m in await models(signed_in)] == [
        "Ollama doesn't have the model “qwen3.5:4b”. It has: a:1, b:2.",
        "http://host.docker.internal:11434 can't be reached. "
        "Ollama must listen on the network: OLLAMA_HOST=0.0.0.0.",
    ]
