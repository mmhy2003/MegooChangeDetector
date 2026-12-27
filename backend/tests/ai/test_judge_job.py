"""From a change to its alert, with AI in between, which answers what the test says."""

import json

import pytest
from sqlalchemy import select, update

from app.ai.asking import Asker
from app.ai.jobs import MOST_TRIES, Judging
from app.ai.models import AiModel
from app.changes.models import Change
from app.jobs import queue
from app.jobs.models import Job
from app.watches import service
from app.watches.models import Area, Watch
from app.watches.schemas import WatchChange
from tests.ai.conftest import failed, judged

CODES = ["refused_key", "no_credit", "too_many", "unknown_model", "too_long", "refused_text", "unreachable"]
CODES += ["too_slow", "bad_answer", "failed"]


async def saved(db, id):
    return await db.scalar(select(Change).filter_by(id=id).execution_options(populate_existing=True))


@pytest.mark.parametrize("matters, alerted", [("yes", 1), ("unsure", 1), ("no", 0)])
async def test_alerts_or_ignores(matters, alerted, model, change, judge, alerts, says, signed_in, db):
    says(judged(matters, "Down from $500 to $490", "$490", "It fell"))
    id = await change("$490")
    (waiting,) = (await signed_in.get("/api/changes")).json()["changes"]
    assert (waiting["verdict"], waiting["description"]) == ("waiting", "Price: $500 → $490")
    assert await alerts() == []
    await judge()
    assert await alerts() == ["Down from $500 to $490"] * alerted
    one = (await signed_in.get(f"/api/changes/{id}")).json()
    assert (one["verdict"], one["wish"]) == ("alert" if alerted else "ignored", "it gets cheaper")
    assert (one["description"], one["highlight"], one["reason"]) == (
        "Down from $500 to $490",
        "$490",
        "It fell",
    )
    assert (await saved(db, id)).model_name == "Luna"


async def test_ignored_changes_have_a_list_of_their_own(model, change, judge, says, signed_in, watch, clock):
    says(judged("no"), judged("yes"))
    ids = [str(await change("$490")), str(await change("$300"))]
    await judge()

    async def listed(**query):
        answer = (await signed_in.get("/api/changes", params=query)).json()
        return [c["id"] for c in answer["changes"]], answer["unread"], answer["ignored"]

    assert await listed() == ([ids[1]], 1, 1)
    assert await listed(ignored=True) == ([ids[0]], 1, 1)
    assert await listed(watch=str(watch.id)) == (ids[::-1], 1, 1)
    (found,) = (await signed_in.get("/api/watches")).json()
    assert found["last_change"]["id"] == ids[1]
    clock.advance(days=8)
    assert (await listed())[2] == 0


async def test_small_steps_add_up(model, change, judge, says, asked, sessions):
    says(judged("no"), judged("no"), judged("yes"), judged("yes"))
    for price in ("$490", "$480", "$470", "$460"):
        await change(price)
        await judge()
    texts = [question["user"] for question in asked()]
    assert "last told" not in texts[0]
    assert "since they were last told:\n- $500\n+ $480" in texts[1]
    assert "since they were last told:\n- $500\n+ $470" in texts[2]
    assert "last told" not in texts[3]  # they've just heard about $470


@pytest.mark.parametrize("code", CODES)
async def test_every_failure_alerts_with_the_plain_text(code, model, change, judge, says, alerts, db):
    says(failed(code))
    id = await change("$490")
    await judge()
    assert await alerts() == ["Price: $500 → $490"]
    assert (await saved(db, id)).verdict == "failed"


async def test_a_wrong_number_alerts_with_the_plain_text(model, change, judge, says, alerts):
    says(judged("yes", "Down to $390", "$390"))
    await change("$490")
    await judge()
    assert await alerts() == ["Price: $500 → $490"]


async def test_after_ten_minutes_it_alerts_without_asking(model, change, judge, asked, alerts, clock):
    await change("$490")
    clock.advance(minutes=11)
    await judge()
    assert (len(await alerts()), asked()) == (1, [])


async def test_a_checker_that_dies_while_asking(model, change, judge, sessions, clock, alerts, asked, db):
    id = await change("$490")
    for tries in range(1, MOST_TRIES + 2):
        async with sessions.begin() as session:
            job = await queue.take(session, clock(), ["judge"])  # and then nothing more is heard
        assert job.tries == tries
        clock.advance(minutes=3)
    assert await judge() == 1
    assert (await saved(db, id)).verdict == "failed"
    assert (len(await alerts()), asked()) == (1, [])


async def test_a_checker_that_comes_back_does_not_alert_twice(model, change, sessions, clock, asker, alerts):
    await change("$490")
    jobs = []
    for _ in range(2):
        async with sessions.begin() as db:
            jobs.append(await queue.take(db, clock(), ["judge"]))
        clock.advance(minutes=3)
    for job in reversed(jobs):
        await Judging(sessions, asker, clock).run(job)
    assert len(await alerts()) == 1


async def test_two_changes_of_a_watch_are_judged_in_order(
    model, change, sessions, clock, asker, judge, asked
):
    await change("$490")
    await change("$480")
    async with sessions.begin() as db:
        first = await queue.take(db, clock(), ["judge"])
        assert await queue.take(db, clock(), ["judge"]) is None  # the other one has to wait
    await Judging(sessions, asker, clock).run(first)
    assert await judge() == 1
    assert ["+ $490" in asked()[0]["user"], "+ $480" in asked()[1]["user"]] == [True, True]


@pytest.mark.parametrize("crashed", [True, False])
async def test_the_order_stays_after_a_restart_or_an_error(
    crashed, model, change, sessions, clock, judge, asked
):
    """The first one is put back, by a checker that stops or after an error."""
    await change("$490")
    await change("$480")
    async with sessions.begin() as db:
        first = await queue.take(db, clock(), ["judge"])
    clock.advance(seconds=20)
    async with sessions.begin() as db:
        if crashed:
            await queue.retry(db, first, clock())
        else:
            await queue.put_back(db, first, first.run_at)  # as Checker._do does
    if crashed:
        assert await judge() == 0  # the second one waits for the first
        clock.advance(seconds=30)
    assert await judge() == 2
    assert ["+ $490" in asked()[0]["user"], "+ $480" in asked()[1]["user"]] == [True, True]


class WhileWaiting(Asker):
    """Something happens while a question waits for its turn."""

    happens = None

    async def _is_wanted(self, *args):
        await self.happens()
        return await super()._is_wanted(*args)


@pytest.mark.parametrize("what", ["deleted", "another key", "off", "another model"])
async def test_a_model_that_is_gone_while_waiting_is_not_asked(
    what, model, add_model, watch, change, sessions, clock, container, alerts, asked, says, signed_in, db
):
    says()
    other = await add_model(name="Other")
    container.requests.clear()
    says(judged("no"))
    id = await change("$490")
    asker = WhileWaiting(sessions, clock, container.address, pause=0)

    async def happens():
        path, body = f"/api/watches/{watch.id}", {"ai_off": True}
        if what == "deleted":
            await signed_in.delete(f"/api/ai/models/{model.id}")
        elif what == "another key":
            await signed_in.patch(f"/api/ai/models/{model.id}", json={"key": "new"})  # and is tried first
        else:
            body = {"ai_model_id": str(other.id)} if what == "another model" else body
            assert (await signed_in.patch(path, json=body)).status_code == 200

    asker.happens = happens
    async with sessions.begin() as session:
        job = await queue.take(session, clock(), ["judge"])
    await Judging(sessions, asker, clock).run(job)
    assert ((await saved(db, id)).verdict, asked()) == ("failed", [])
    assert await alerts() == ["Price: $500 → $490"]
    problems = [m["problem"] for m in (await signed_in.get("/api/ai/models")).json()]
    assert set(problems) == {None}  # the model did nothing wrong


async def test_ai_is_switched_off_while_it_answers(
    model, watch, change, container, judge, alerts, signed_in, db
):
    """Then its answer doesn't count any more."""
    id = await change("$490")

    def answer(_):
        db_off.append(True)
        return judged("no")

    db_off = []
    container.answers[:] = [answer]
    original = Judging._judge

    async def judge_and_switch_off(self, *args):
        judgement = await original(self, *args)
        await signed_in.patch(f"/api/watches/{watch.id}", json={"ai_off": True})
        return judgement

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(Judging, "_judge", judge_and_switch_off)
        await judge()
    assert db_off and (await saved(db, id)).verdict == "failed"
    assert len(await alerts()) == 1


async def test_edited_meanwhile(model, change, judge, asked, alerts, db, watch, clock):
    await change("$490")
    await service.change(db, watch.id, WatchChange(wish="something else"), clock())
    await db.commit()
    await judge()
    assert "it gets cheaper" in asked()[0]["user"]
    assert len(await alerts()) == 1


async def test_paused_meanwhile(model, change, judge, alerts, db, watch):
    await change("$490")
    await service.pause(db, watch.id)
    await db.commit()
    await judge()
    assert len(await alerts()) == 1


async def test_deleted_meanwhile(model, change, judge, alerts, asked, db, watch):
    await change("$490")
    await service.delete(db, watch.id)
    await db.commit()
    assert await judge() == 1
    assert (await alerts(), asked()) == ([], [])
    assert await db.scalar(select(Job).where(Job.kind == "judge")) is None


async def test_the_model_is_deleted_or_switched_off_meanwhile(model, change, judge, alerts, asked, signed_in):
    await change("$490")
    await signed_in.delete(f"/api/ai/models/{model.id}")
    await judge()
    assert (await alerts(), asked()) == (["Price: $500 → $490"], [])


async def test_without_a_model_the_alert_goes_out_at_once(watch, change, alerts, judge, db):
    id = await change("$490")
    assert await alerts() == ["Price: $500 → $490"]
    assert (await saved(db, id)).verdict == "none"
    assert await judge() == 0
    assert await db.scalar(select(Area.told).execution_options(populate_existing=True)) == "$490"


@pytest.mark.parametrize("how", ["off", "never worked"])
async def test_a_watch_or_model_without_ai(how, model, watch, change, alerts, asked, db):
    await db.execute(update(Watch).values(ai_off=how == "off"))
    await db.execute(update(AiModel).values(works=how == "off"))
    await db.commit()
    await change("$490")
    assert (len(await alerts()), asked()) == (1, [])


async def test_a_watch_can_have_a_model_of_its_own(
    model, add_model, watch, change, judge, asked, says, signed_in
):
    says()
    other = await add_model(name="Other", model="other-1")
    path = f"/api/watches/{watch.id}"
    assert (await signed_in.patch(path, json={"ai_model_id": str(other.id)})).json()["ai_model_id"] == str(
        other.id
    )
    await change("$490")
    await judge()
    assert asked()[-1]["model"] == "other-1"
    await signed_in.delete(f"/api/ai/models/{other.id}")
    assert (await signed_in.get(path)).json()["ai_model_id"] is None
    await change("$480")
    await judge()
    assert asked()[-1]["model"] == "gpt-6-luna"
    refused = await signed_in.patch(path, json={"ai_model_id": str(other.id)})
    assert (refused.status_code, refused.json()["detail"]["code"]) == (422, "unknown_model")


async def test_an_empty_wish_ignores_nothing(model, change, judge, says, alerts, db):
    await db.execute(update(Watch).values(wish=""))
    await db.commit()
    says(judged("no", "Now $490", "$490"))
    await change("$490")
    await judge()
    assert await alerts() == ["Now $490"]


async def test_ai_never_gets_the_address_or_a_selector(model, change, judge, asked):
    await change("$490")
    await judge()
    (question,) = asked()
    texts = json.dumps([question["system"], question["user"]])
    for secret in ("shop.example", "secret-path", "token=1", "#p", "sk-SECRET"):
        assert secret not in texts


async def test_the_home_screen_hears_about_models_that_watches_rely_on(
    model, change, judge, says, signed_in, watch
):
    async def problems():
        return (await signed_in.get("/api/ai/problems")).json()

    assert await problems() == []
    says(failed("refused_key"))
    await change("$490")
    await judge()
    assert await problems() == ["OpenAI doesn't accept the key. Enter it again."]
    await signed_in.post(f"/api/watches/{watch.id}/pause")
    assert await problems() == []


async def test_a_copy_has_the_same_wish(model, watch, signed_in):
    copy = (await signed_in.post(f"/api/watches/{watch.id}/duplicate")).json()
    assert (copy["wish"], copy["ai_off"], copy["ai_model_id"]) == ("it gets cheaper", False, None)


# Parts that decide by themselves


@pytest.mark.parametrize(
    ("decides", "answer", "verdict", "by", "alert", "questions"),
    [
        (["yes", "no"], None, "none", None, "It says yes and 1 more", 0),
        (["yes", "ai"], "no", "none", None, "It says yes and 1 more", 0),
        (["no", "no"], None, "ignored", "rule", None, 0),
        (["ai", "no"], "no", "ignored", "ai", None, 1),
        (["ai", "no"], "yes", "alert", "ai", "Something else", 1),
        (["ai", "no"], "fails", "failed", None, "Part 0: $500 → $490 and 1 more", 1),
    ],
)
async def test_parts_that_disagree(
    decides, answer, verdict, by, alert, questions, model, change_with, judge, says, asked, alerts, signed_in
):
    says(failed("refused_text") if answer == "fails" else judged(answer or "no", "Something else"))
    id = await change_with(*decides)
    await judge()
    found = (await signed_in.get(f"/api/changes/{id}")).json()
    assert (found["verdict"], found["decided_by"]) == (verdict, by)
    assert await alerts() == ([alert] if alert else [])
    assert len(asked()) == questions
    assert found["read"] == (verdict == "ignored")
    if by == "rule":
        assert found["reason"] == "$490 isn't below 45"


async def test_ai_only_sees_what_it_decides(model, change_with, judge, asked):
    await change_with("ai", "no")
    await judge()
    assert "Part 0" in asked()[0]["user"] and "Part 1" not in asked()[0]["user"]


async def test_without_a_model_only_a_rule_can_keep_quiet(change_with, watch, alerts):
    await change_with("no")
    assert await alerts() == []
    await change_with("ai", "no")
    assert len(await alerts()) == 1


async def test_a_list_is_not_compared_with_the_last_alert(model, change, judge, asked, sessions, watch):
    async with sessions.begin() as db:
        await db.execute(update(Area).values(rule="added", told="Flat 1"))
    await change("Flat 2")
    await judge()
    assert "last told" not in asked()[0]["user"]
