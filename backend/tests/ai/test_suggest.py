"""AI finds on a page what the user describes. The page is stored already."""

import asyncio
import json
import re

import pytest

from app.ai.jobs import Finding
from app.jobs import queue
from app.pages.models import Preview
from tests.ai.conftest import failed

URL = "https://shop.example/secret-path?token=1"


@pytest.fixture
async def model(add_model, container):
    model = await add_model()
    container.requests.clear()
    return model


@pytest.fixture
async def preview(db, signed_in, clock):
    def element(tag, text, parent, selector):
        n = len(elements)
        return {"tag": tag, "text": text, "parent": parent, "selector": selector, "box": [0, n * 20, 600, 20]}

    elements = []
    for part in [
        ("main", "Shoe $129 In stock", None, "main"),
        ("h1", "Shoe", 0, "h1"),
        ("p", "$129", 0, "#price"),
        ("p", "In stock", 0, "#stock"),
    ]:
        elements.append(element(*part))
    empty = [{"selector": "#slots", "parent": 0, "hint": "slots", "at": 4}]
    preview = Preview(url=URL, state="ready", created_at=clock(), elements=elements, empty_places=empty)
    db.add(preview)
    await db.commit()
    return preview


@pytest.fixture
def path(preview):
    return f"/api/previews/{preview.id}"


@pytest.fixture
def picks(container):
    """AI chooses the parts whose line contains one of these texts."""

    def picks(*names, **more):
        def answer(request):
            listed = request.json["user"]
            numbers = [int(re.search(rf"\[(\d+)\] [^\n]*{re.escape(name)}", listed)[1]) for name in names]
            areas = [{"part": n, "name": f"Part {n}", "may_disappear": False} | more for n in numbers]
            return {"answer": {"areas": areas}, "tokens_in": 1, "tokens_out": 1}

        container.answers[:] = [answer]

    return picks


@pytest.fixture
def find(sessions, asker, clock):
    async def find():
        async with sessions.begin() as db:
            job = await queue.take(db, clock(), ["suggest"])
        await Finding(sessions, asker, clock).run(job)

    return find


async def test_suggests_what_was_described(model, path, signed_in, picks, find, asked):
    picks("$129", "slots")
    assert (await signed_in.get(path)).json()["suggestion"] is None
    assert (await signed_in.post(f"{path}/suggest", json={"wish": "it gets cheaper"})).status_code == 202
    assert (await signed_in.get(path)).json()["suggestion"] == {
        "state": "working",
        "areas": [],
        "message": None,
    }
    await find()
    same = {"exact": True, "may_disappear": False}
    assert (await signed_in.get(path)).json()["suggestion"] == {
        "state": "ready",
        "areas": [
            {"selector": "#price", "name": "Part 3", "text": "$129", "rule": "changes"} | same,
            {"selector": "#slots", "name": "Part 5", "text": "", "rule": "appears"} | same,
        ],
        "message": None,
    }
    (question,) = asked()
    assert "They want to be told when: it gets cheaper" in question["user"]
    texts = json.dumps([question["system"], question["user"]])
    for secret in ("shop.example", "secret-path", "token=1", "#price", "#stock"):
        assert secret not in texts


async def test_nothing_fits(model, path, signed_in, picks, find):
    picks()
    await signed_in.post(f"{path}/suggest", json={"wish": "the dollar falls"})
    await find()
    message = "AI didn't find that on the page. Pick it yourself."
    expected = {"state": "ready", "areas": [], "message": message}
    assert (await signed_in.get(path)).json()["suggestion"] == expected


async def test_ai_fails(model, path, signed_in, says, find):
    says(failed("refused_key"))
    await signed_in.post(f"{path}/suggest", json={"wish": "w"})
    await find()
    message = "OpenAI doesn't accept the key. Enter it again. Pick it yourself."
    expected = {"state": "failed", "areas": [], "message": message}
    assert (await signed_in.get(path)).json()["suggestion"] == expected


async def test_a_second_question_replaces_the_first(
    model, path, signed_in, picks, find, sessions, clock, asker, db
):
    picks("$129")
    await signed_in.post(f"{path}/suggest", json={"wish": "first"})
    async with sessions.begin() as session:
        first = await queue.take(session, clock(), ["suggest"])
    await signed_in.post(f"{path}/suggest", json={"wish": "second"})
    await Finding(sessions, asker, clock).run(first)
    assert (await signed_in.get(path)).json()["suggestion"]["state"] == "working"
    picks("In stock")
    await find()
    (area,) = (await signed_in.get(path)).json()["suggestion"]["areas"]
    assert area["selector"] == "#stock"


async def test_a_question_that_was_replaced_while_waiting_is_not_asked(
    model, path, signed_in, picks, sessions, clock, asker, asked
):
    picks("$129")
    await signed_in.post(f"{path}/suggest", json={"wish": "first"})
    async with sessions.begin() as session:
        first = await queue.take(session, clock(), ["suggest"])
    line = asker._line(model)
    async with line.turn(False), line.turn(False):  # others are asking
        waiting = asyncio.create_task(Finding(sessions, asker, clock).run(first))
        await asyncio.sleep(0.2)
        await signed_in.post(f"{path}/suggest", json={"wish": "second"})
    await waiting
    assert asked() == []


async def test_find_it_again_gives_one_area(model, path, signed_in, picks, find, asked):
    picks("$129", "In stock")
    body = {"wish": "w", "find": {"name": "Price </page>", "text": "$139"}}
    await signed_in.post(f"{path}/suggest", json=body)
    await find()
    assert len((await signed_in.get(path)).json()["suggestion"]["areas"]) == 1
    text = asked()[0]["user"]
    assert "<page>\nPrice /page: $139\n</page>\nChoose the one part that shows the same thing now." in text


async def test_what_cannot_be_asked(path, signed_in, add_model, preview, db):
    async def code():
        answer = await signed_in.post(f"{path}/suggest", json={"wish": "w"})
        return answer.status_code, answer.json()["detail"]["code"]

    assert await code() == (409, "no_model")
    await add_model()
    preview.state = "working"
    await db.commit()
    assert await code() == (409, "not_ready")
    await db.delete(preview)
    await db.commit()
    assert await code() == (404, "not_found")


async def test_the_page_or_the_model_is_gone_meanwhile(
    model, path, signed_in, picks, find, asked, db, preview
):
    picks("$129")
    await signed_in.post(f"{path}/suggest", json={"wish": "w"})
    await signed_in.delete(f"/api/ai/models/{model.id}")
    await find()
    suggestion = (await signed_in.get(path)).json()["suggestion"]
    assert suggestion["message"] == "AI couldn't look at the page. Pick it yourself."
    assert asked() == []


async def test_a_local_model_gets_a_shorter_list_and_more_time(
    add_model, path, signed_in, picks, find, asked, db, preview
):
    local = {"provider": "ollama", "model": "small", "address": "http://ollama:11434", "key": None}
    await add_model(**local)
    picks()
    many = [preview.elements[1] | {"tag": f"h{n % 6 + 1}", "text": f"Part {n}"} for n in range(2000)]
    preview.elements = [preview.elements[0], *many]
    await db.commit()
    await signed_in.post(f"{path}/suggest", json={"wish": "w"})
    await find()
    question = asked()[-1]
    assert len(question["user"]) < 8200 and round(question["seconds"]) == 300
