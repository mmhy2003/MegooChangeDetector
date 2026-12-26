"""What happens around a login that isn't signed in, without a browser."""

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.alerts.models import Alert, Delivery
from app.jobs.models import Job
from app.logins import service
from app.watches import service as watches
from tests.alerts.conftest import PretendChannel
from tests.logins.test_logins import MARKS, NOW, SESSION, add, ready, watch_with


@pytest.fixture
def channels():
    return {"push": PretendChannel(), "telegram": PretendChannel()}


@pytest.fixture
def sessions(db):
    return async_sessionmaker(db.bind, expire_on_commit=False)


@pytest.fixture
def end(db, clock, channels):
    """The site has ended the session, and a check has noticed."""

    async def end(login, version=1):
        noticed = await service.signed_out(db, login["id"], version, version, clock(), channels)
        await db.commit()
        return noticed

    return end


async def scheduled(sessions):
    async with sessions() as db:
        return {str(id) for id in await db.scalars(select(Job.subject).where(Job.kind == "check"))}


async def alerts(sessions):
    async with sessions() as db:
        return list(await db.scalars(select(Alert)))


async def test_its_watches_wait_and_there_is_one_alert(signed_in, db, end, sessions, clock):
    login, other = await ready(signed_in, db), await ready(signed_in, db, name="Shop")
    mine = [await watch_with(signed_in, login) for _ in range(3)]
    paused = await watch_with(signed_in, login)
    await signed_in.post(f"/api/watches/{paused['id']}/pause")
    theirs = await watch_with(signed_in, other)
    assert await end(login)
    assert not await end(login)  # another check notices it as well
    assert await scheduled(sessions) == {theirs["id"]}
    (alert,) = await alerts(sessions)
    assert (alert.kind, alert.title, alert.path) == (
        "sign_in",
        "Supplier portal",
        f"/logins/{login['id']}/sign-in",
    )
    assert alert.body == "Signed you out. 3 watches wait until you sign in again."
    found = (await signed_in.get(f"/api/logins/{login['id']}")).json()
    assert found["state"] == "signed_out"
    assert found["signed_out_since"].startswith(clock().isoformat()[:19])
    watch = (await signed_in.get(f"/api/watches/{mine[0]['id']}")).json()
    assert (watch["paused"], watch["login"]["state"], watch["next_check_at"]) == (False, "signed_out", None)


@pytest.mark.parametrize(
    ("count", "body"),
    [(0, "Signed you out."), (1, "Signed you out. 1 watch waits until you sign in again.")],
)
async def test_counts_in_words(signed_in, db, end, sessions, count, body):
    login = await ready(signed_in, db)
    for _ in range(count):
        await watch_with(signed_in, login)
    await end(login)
    assert (await alerts(sessions))[0].body == body


async def test_each_expiry_alerts_again(signed_in, db, end, sessions, clock):
    login = await ready(signed_in, db)
    await end(login)
    await service.signed_in(db, login["id"], SESSION, MARKS, "https://x.com/orders", NOW)
    await db.commit()
    clock.advance(hours=1)
    await end(login, version=2)
    assert len(await alerts(sessions)) == 2


async def test_a_check_with_the_session_before_changes_nothing(signed_in, db, end, sessions):
    login = await ready(signed_in, db)
    await service.signed_in(db, login["id"], SESSION, MARKS, "https://x.com/orders", NOW)
    await db.commit()
    assert not await end(login, version=1)
    assert await alerts(sessions) == []


@pytest.mark.parametrize(
    ("in_settings", "of_watch", "expected"), [(True, False, True), (False, None, False), (False, True, True)]
)
async def test_goes_to_the_channels_of_its_watches(
    signed_in, db, end, sessions, in_settings, of_watch, expected
):
    await signed_in.patch("/api/account", json={"push_on": in_settings, "telegram_on": False})
    login = await ready(signed_in, db)
    await watch_with(signed_in, login, push=of_watch)
    await end(login)
    async with sessions() as db:
        assert [d.channel for d in await db.scalars(select(Delivery))] == (["push"] if expected else [])


async def test_signing_in_again_starts_the_watches(signed_in, db, end, sessions):
    login = await ready(signed_in, db)
    watch, paused = await watch_with(signed_in, login), await watch_with(signed_in, login)
    await signed_in.post(f"/api/watches/{paused['id']}/pause")
    await end(login)
    await service.signed_in(db, login["id"], SESSION, MARKS, "https://x.com/orders", NOW)
    await db.commit()
    assert await scheduled(sessions) == {watch["id"]}


async def test_a_waiting_watch_has_no_job_whatever_the_user_does(signed_in, db, end, sessions, clock):
    login = await ready(signed_in, db)
    watch = await watch_with(signed_in, login)
    await end(login)
    path = f"/api/watches/{watch['id']}"
    await signed_in.post(f"{path}/pause")
    await signed_in.post(f"{path}/resume")
    await signed_in.patch(path, json={"name": "Renamed"})
    await signed_in.post(f"{path}/duplicate")
    await watches.resume(db, watch["id"], clock())  # what Telegram's button does
    await db.commit()
    assert await scheduled(sessions) == set()
    r = await signed_in.post(f"{path}/check")
    assert r.status_code == 409
    assert r.json()["detail"] == {"code": "sign_in_first", "message": "Sign in to Supplier portal first."}
    # Without the login it can go on.
    await signed_in.patch(path, json={"login_id": None})
    assert await scheduled(sessions) == {watch["id"]}


async def test_a_new_login_makes_its_watches_wait_too(signed_in, sessions):
    await watch_with(signed_in, await add(signed_in))
    assert await scheduled(sessions) == set()


async def test_the_home_screen_shows_logins_first_and_not_their_watches(signed_in, db, end):
    login = await ready(signed_in, db)
    waiting, broken = await watch_with(signed_in, login), await watch_with(signed_in, None)
    for id in (waiting["id"], broken["id"]):
        watch = await watches.get(db, id)
        watch.problem, watch.failures = "not_there", 5
    await db.commit()
    await end(login)
    first, second = (await signed_in.get("/api/attention")).json()
    assert (first["login"]["name"], first["watch"]) == ("Supplier portal", None)
    assert (first["problem"]["title"], first["problem"]["advice"]) == (
        "Signed you out",
        "1 watch waits until you sign in again.",
    )
    assert (second["watch"]["id"], second["login"]) == (broken["id"], None)
    assert (await signed_in.get(f"/api/watches/{waiting['id']}")).json()["problem"] is None


async def test_a_preview_with_a_login_that_waits(signed_in):
    login = await add(signed_in)
    r = await signed_in.post("/api/previews", json={"url": "https://x.com", "login_id": login["id"]})
    assert (r.status_code, r.json()["detail"]["code"]) == (409, "sign_in_first")
