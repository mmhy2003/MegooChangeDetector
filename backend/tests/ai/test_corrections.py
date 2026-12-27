"""What the user says about AI's decisions, and what AI makes of it."""

import pytest

from app.watches import service
from app.watches.schemas import WatchChange
from tests.ai.conftest import judged


@pytest.fixture
def correct(signed_in):
    async def correct(id, feedback):
        return await signed_in.put(f"/api/changes/{id}/feedback", json={"feedback": feedback})

    return correct


@pytest.fixture
def decided(change, judge, says):
    """A change about which AI has decided."""

    async def decided(after, matters="yes"):
        says(judged(matters))
        id = await change(after)
        await judge()
        return id

    return decided


async def test_corrections_go_into_the_next_question(model, decided, correct, asked, clock):
    for n in range(8):
        id = await decided(f"${400 - n}")
        clock.advance(minutes=1)
        assert (await correct(id, "not_useful")).status_code == 204
    id = await decided("$300", "no")
    clock.advance(minutes=1)
    await correct(id, "should_have_told")
    await decided("$200")
    text = asked()[-1]["user"]
    assert text.count("They said this was not useful:") == 5
    assert text.count("They said they should have been told:") == 1
    assert "They said they should have been told:\n<page>\nPrice:\n- $393\n+ $300\n</page>" in text
    assert "+ $397" in text and "+ $398" not in text  # the newest six


async def test_corrections_can_be_taken_back(model, decided, correct, asked, signed_in):
    id = await decided("$400")
    await correct(id, "not_useful")
    assert (await signed_in.get(f"/api/changes/{id}")).json()["feedback"] == "not_useful"
    await correct(id, None)
    assert (await signed_in.get(f"/api/changes/{id}")).json()["feedback"] is None
    await decided("$300")
    assert "They said" not in asked()[-1]["user"]


async def test_another_wish_starts_without_corrections(model, decided, correct, asked, db, watch, clock):
    await correct(await decided("$400"), "not_useful")
    await service.change(db, watch.id, WatchChange(wish="it sells out"), clock())
    await db.commit()
    await decided("$300")
    assert "They said" not in asked()[-1]["user"]


async def test_should_have_told_me_moves_it_to_the_main_list(
    model,
    decided,
    correct,
    signed_in,
    asked,
    alerts,
):
    id = str(await decided("$490", "no"))

    async def lists():
        answers = [(await signed_in.get("/api/changes", params={"ignored": i})).json() for i in (False, True)]
        return [[c["id"] for c in answer["changes"]] for answer in answers] + [answers[0]["ignored"]]

    assert await lists() == [[], [id], 1]
    await correct(id, "should_have_told")
    assert await lists() == [[id], [], 0]
    assert (await signed_in.get("/api/changes")).json()["unread"] == 0
    assert (await signed_in.get("/api/watches")).json()[0]["last_change"]["id"] == id
    assert await alerts() == []
    await decided("$480")
    assert "last told" not in asked()[-1]["user"]  # they know about $490 now
    await correct(id, None)
    assert (await lists())[1] == [id]


async def test_which_change_can_be_corrected_how(model, decided, correct, db, watch, signed_in, says, change):
    alerted, ignored = await decided("$400"), await decided("$390", "no")
    assert (await correct(alerted, "should_have_told")).status_code == 409
    assert (await correct(ignored, "not_useful")).status_code == 409
    waiting = await change("$380")
    assert (await correct(waiting, "not_useful")).status_code == 409
    assert (await correct("00000000-0000-0000-0000-000000000000", "not_useful")).status_code == 404
    assert (await correct(alerted, "nonsense")).status_code == 422


async def test_without_a_wish_there_is_nothing_to_correct(model, decided, correct, db, watch, clock):
    await service.change(db, watch.id, WatchChange(wish=""), clock())
    await db.commit()
    assert (await correct(await decided("$400"), "not_useful")).status_code == 409


async def test_a_rule_can_not_be_corrected(
    model, change_with, decided, correct, signed_in, asked, says, judge
):
    by_rule = await change_with("no")
    assert (await correct(by_rule, "should_have_told")).status_code == 409
    assert (await signed_in.get(f"/api/changes/{by_rule}")).json()["can_correct"] is False
    says(judged("no"))
    both = await change_with("ai", "no")
    await judge()
    assert (await correct(both, "should_have_told")).status_code == 204
    await decided("$300")
    assert "Part 0" in asked()[-1]["user"] and "Part 1" not in asked()[-1]["user"]
