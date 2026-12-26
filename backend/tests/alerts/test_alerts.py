import asyncio
from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import update

from app.account.models import Account
from app.alerts.sending import Deliveries, GaveUp, TryLater
from app.checker import Checker
from app.jobs import queue
from app.watches import service


async def test_a_change_makes_one_alert_with_a_delivery_per_channel(change, alerts, deliveries, watch):
    saved = await change("Date: 1 → 2 & more")
    (alert,) = await alerts()
    assert (alert.kind, alert.title, alert.body) == ("change", "Order 4821", "Date: 1 → 2 & more")
    assert (alert.watch_id, alert.change_id, alert.path) == (watch.id, saved.id, f"/changes/{saved.id}")
    assert await deliveries() == [("push", "waiting"), ("telegram", "waiting")]


async def test_delivering(change, deliver, push, telegram, deliveries):
    await change()
    assert await deliver() == 2
    assert [a.body for a in push.sent] == [a.body for a in telegram.sent] == ["Date: 1 → 2"]
    assert await deliveries() == [("push", "sent"), ("telegram", "sent")]
    assert await deliver() == 0


async def test_a_channel_that_is_not_set_up_gets_nothing(change, telegram, deliveries):
    telegram.ready = False
    await change()
    assert await deliveries() == [("push", "waiting")]


@pytest.mark.parametrize(
    ("account", "watch_choice", "expected"),
    [(True, None, True), (False, None, False), (True, False, False), (False, True, True)],
)
async def test_a_watch_can_differ_from_the_settings(
    db, watch, change, deliveries, account, watch_choice, expected
):
    await db.execute(update(Account).values(telegram_on=account, push_on=False))
    watch.telegram = watch_choice
    await change()
    assert await deliveries() == ([("telegram", "waiting")] if expected else [])


# Problems


async def test_a_problem_alerts_once_after_three_failures(problem, alerts, clock, watch):
    for failures in range(1, 7):
        await problem(failures)
        assert len(await alerts()) == (1 if failures >= 3 else 0)
        clock.advance(hours=1)
    (alert,) = await alerts()
    assert (alert.kind, alert.title, alert.path) == ("problem", "Order 4821", f"/watches/{watch.id}")
    assert alert.body.startswith("The page is gone. The site says")


async def test_a_solved_problem_that_comes_back_alerts_again(problem, alerts, clock):
    for _ in range(2):
        for failures in range(1, 5):
            await problem(failures)
            clock.advance(hours=1)
    assert len(await alerts()) == 2


# Trying again


async def test_tries_again_with_growing_pauses_for_an_hour(
    change, deliver, telegram, push, deliveries, next_try, clock
):
    push.ready = False
    telegram.answers = [TryLater()] * 20
    await change()
    waited, tries = timedelta(0), []
    while (pause := await next_try()) is not None:
        waited += pause
        clock.advance(seconds=pause.total_seconds())
        tries.append(waited.total_seconds() / 60)
        await deliver()
    assert tries == [0, 0.5, 1.5, 3.5, 8.5, 18.5, 33.5, 48.5]
    assert await deliveries() == [("telegram", "failed")]


async def test_waits_as_long_as_the_service_asks(change, deliver, telegram, push, next_try):
    push.ready = False
    telegram.answers = [TryLater(timedelta(minutes=7))]
    await change()
    await deliver()
    assert await next_try() == timedelta(minutes=7)


async def test_does_not_wait_longer_than_an_hour(change, deliver, telegram, push, deliveries):
    push.ready = False
    telegram.answers = [TryLater(timedelta(hours=3))]
    await change()
    await deliver()
    assert await deliveries() == [("telegram", "failed")]


async def test_one_channel_failing_does_not_stop_the_other(change, deliver, telegram, push, deliveries):
    telegram.answers = [RuntimeError("a mistake of our own")]
    push.answers = []
    await change()
    await deliver()
    assert await deliveries() == [("push", "sent"), ("telegram", "waiting")]


async def test_giving_up_is_shown_as_the_channels_problem_until_it_works_again(
    change, deliver, telegram, deliveries, signed_in
):
    async def shown():
        return (await signed_in.get("/api/alerts/channels")).json()["telegram"]["problem"]

    telegram.answers = [GaveUp("The bot can't write to you.")]
    await change()
    await deliver()
    assert await deliveries() == [("push", "sent"), ("telegram", "failed")]
    assert await shown() == "The bot can't write to you."
    await change()
    await deliver()
    assert await shown() is None


# Together with everything else


@pytest.mark.parametrize(
    ("error", "problem"),
    [
        (TryLater, "Telegram couldn't be reached for an hour. Some alerts weren't delivered."),
        (RuntimeError, "Alerts couldn't be sent for an hour. The log on the server says more (make logs)."),
    ],
)
async def test_an_hour_without_success_is_shown(
    change, deliver, telegram, push, signed_in, next_try, clock, error, problem, db, watch
):
    push.ready = False
    telegram.answers = [error()] * 20
    await change()
    while (pause := await next_try()) is not None:
        clock.advance(seconds=pause.total_seconds())
        await deliver()
    assert (await signed_in.get("/api/alerts/channels")).json()["telegram"]["problem"] == problem
    telegram.answers = []
    await db.refresh(watch)
    await change("Date: 2 → 3")
    await deliver()
    assert (await signed_in.get("/api/alerts/channels")).json()["telegram"]["problem"] is None


async def test_a_channel_that_the_user_turned_off_meanwhile_is_no_problem(
    change, deliver, telegram, push, signed_in, deliveries
):
    push.ready = False
    telegram.answers = [GaveUp("Telegram isn't connected.", by_user=True)]
    await change()
    await deliver()
    assert await deliveries() == [("telegram", "failed")]
    assert (await signed_in.get("/api/alerts/channels")).json()["telegram"]["problem"] is None


async def test_alerts_do_not_wait_for_pages(db, change, sessions, channels, clock, tmp_path, push):
    for _ in range(4):
        await queue.put(db, "check", uuid4(), clock() - timedelta(hours=1))
    await change()

    async def forever(job):
        await asyncio.sleep(60)

    work = {"check": forever, "deliver": Deliveries(sessions, channels, clock).run}
    checker = Checker(sessions, clock, work, alive=tmp_path / "alive", pause=0.02, patience=0.1)
    async with asyncio.TaskGroup() as group:
        group.create_task(checker.run())
        async with asyncio.timeout(5):
            while not push.sent:
                await asyncio.sleep(0.02)
        checker.stop()


async def test_a_checker_that_stops_while_sending(
    change, sessions, channels, push, telegram, clock, deliver, alerts
):
    telegram.ready = False
    await change()
    async with sessions.begin() as db:
        await queue.take(db, clock(), ["deliver"])  # and nothing more is heard of it
    assert await deliver() == 0
    clock.advance(minutes=3)
    assert await deliver() == 1
    assert [a.id for a in push.sent] == [a.id for a in await alerts()]


async def test_deleting_a_watch_removes_its_waiting_alerts(db, change, watch, deliver, push, alerts):
    await change()
    await service.delete(db, watch.id)
    await db.commit()
    assert await alerts() == []
    await deliver()
    assert push.sent == []


# What the app shows


async def test_a_change_says_if_it_was_delivered(change, deliver, telegram, push, signed_in, clock):
    async def shown():
        return [c["delivery"] for c in (await signed_in.get("/api/changes")).json()["changes"]]

    await change()
    assert await shown() == ["waiting"]
    push.answers, telegram.answers = [GaveUp("x")], []
    await deliver()
    assert await shown() == ["sent"]  # one channel is enough
    clock.advance(minutes=1)
    push.answers, telegram.answers = [GaveUp("x")], [GaveUp("y")]
    await change()
    await deliver()
    clock.advance(minutes=1)
    push.ready = telegram.ready = False
    await change()
    assert await shown() == ["none", "failed", "sent"]


async def test_settings(signed_in, watch):
    account = (await signed_in.get("/api/account")).json()
    assert (account["push_on"], account["telegram_on"], account["app_address"]) == (True, True, None)
    change = {"push_on": False, "app_address": "https://megoo.example.com/"}
    account = (await signed_in.patch("/api/account", json=change)).json()
    assert (account["push_on"], account["app_address"]) == (False, "https://megoo.example.com")
    for address in ("ftp://x", "megoo", "https://x.com/path"):
        r = await signed_in.patch("/api/account", json={"app_address": address})
        assert r.json()["detail"]["code"] == "unusable_app_address"

    at = f"/api/watches/{watch.id}"
    assert (await signed_in.get(at)).json()["push"] is None
    r = await signed_in.patch(at, json={"push": False, "telegram": True})
    assert (r.json()["push"], r.json()["telegram"]) == (False, True)
    r = await signed_in.patch(at, json={"push": None})
    assert (r.json()["push"], r.json()["telegram"]) == (None, True)


async def test_channels(signed_in):
    channels = (await signed_in.get("/api/alerts/channels")).json()
    assert channels == {
        "push": {"ready": False, "on": True, "used": True, "problem": None},
        "telegram": {"ready": False, "on": True, "used": True, "problem": None},
    }


@pytest.mark.parametrize(
    ("in_settings", "of_watch", "used"), [(True, None, True), (False, None, False), (False, True, True)]
)
async def test_a_channel_counts_as_used_if_one_watch_uses_it(signed_in, watch, in_settings, of_watch, used):
    """The home screen only shows problems of channels that are used."""
    await signed_in.patch("/api/account", json={"telegram_on": in_settings})
    await signed_in.patch(f"/api/watches/{watch.id}", json={"telegram": of_watch})
    assert (await signed_in.get("/api/alerts/channels")).json()["telegram"]["used"] is used
