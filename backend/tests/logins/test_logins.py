import asyncio
import json
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.jobs.models import Job
from app.logins import service
from app.logins.sessions import Session, SessionTooLarge
from app.logins.signed_in import Marks

COOKIE = "a-very-secret-cookie"
SESSION = Session(
    {"cookies": [{"name": "sid", "value": COOKIE}], "origins": []}, {"https://x.com": {"token": COOKIE}}
)
WATCH = {"url": "https://x.com/orders/1", "areas": [{"name": "Date", "selector": "#date"}]}
NOW = datetime(2026, 1, 1, tzinfo=UTC)
MARKS = Marks(["Hello Sam"], ["Log in"], None, 200)


async def add(client, name="Supplier portal", address="https://x.com/login"):
    r = await client.post("/api/logins", json={"name": name, "sign_in_url": address})
    assert r.status_code == 201, r.text
    return r.json()


async def ready(client, db, **more):
    """A login that the user has signed in to."""
    login = await add(client, **more)
    await service.signed_in(db, login["id"], SESSION, MARKS, "https://x.com/orders", NOW)
    await db.commit()
    return login


async def watch_with(client, login, **more):
    r = await client.post("/api/watches", json=WATCH | {"login_id": login and login["id"]} | more)
    assert r.status_code == 201, r.text
    return r.json()


async def test_a_new_login(signed_in):
    login = await add(signed_in, address=" x.com/login ")
    assert login == {
        "id": login["id"],
        "name": "Supplier portal",
        "sign_in_url": "https://x.com/login",
        "state": "new",
        "signed_out_since": None,
        "automatic": "off",
        "automatic_message": None,
        "username": None,
        "watches": [],
    }
    assert (await signed_in.get(f"/api/logins/{login['id']}")).json() == login
    assert (await signed_in.get("/api/logins")).json() == [login]


@pytest.mark.parametrize(
    ("body", "code"),
    [
        ({"name": "", "sign_in_url": "https://x.com"}, "invalid_input"),
        ({"name": "x" * 101, "sign_in_url": "https://x.com"}, "invalid_input"),
        ({"name": "A", "sign_in_url": "javascript:alert(1)"}, "unusable_address"),
    ],
)
async def test_what_is_refused(signed_in, body, code):
    r = await signed_in.post("/api/logins", json=body)
    assert (r.status_code, r.json()["detail"]["code"]) == (422, code)


async def test_changing(signed_in):
    login = await add(signed_in)
    r = await signed_in.patch(f"/api/logins/{login['id']}", json={"name": "Shop"})
    assert (r.json()["name"], r.json()["sign_in_url"]) == ("Shop", "https://x.com/login")
    assert (await signed_in.patch(f"/api/logins/{uuid4()}", json={"name": "Shop"})).status_code == 404


async def test_watches_know_their_login_and_the_other_way_round(signed_in, db):
    login = await ready(signed_in, db)
    watch = await watch_with(signed_in, login)
    known = {"id": login["id"], "name": "Supplier portal", "state": "ready"}
    assert watch["login"] == known
    assert (await signed_in.get("/api/watches")).json()[0]["login"] == known
    (listed,) = (await signed_in.get("/api/logins")).json()
    assert listed["watches"] == [{"id": watch["id"], "name": watch["name"]}]
    assert (await watch_with(signed_in, None))["login"] is None
    r = await signed_in.post("/api/watches", json=WATCH | {"login_id": str(uuid4())})
    assert (r.status_code, r.json()["detail"]["code"]) == (422, "unknown_login")


async def test_deleting_a_login_pauses_its_watches(signed_in, db):
    login = await ready(signed_in, db)
    mine, other = await watch_with(signed_in, login), await watch_with(signed_in, None)
    assert (await signed_in.delete(f"/api/logins/{login['id']}")).status_code == 204
    after = {w["id"]: w for w in (await signed_in.get("/api/watches")).json()}
    assert (after[mine["id"]]["paused"], after[mine["id"]]["login"]) == (True, None)
    assert after[other["id"]]["paused"] is False
    assert [str(j) for j in await db.scalars(select(Job.subject).where(Job.kind == "check"))] == [other["id"]]


async def test_changing_the_login_of_a_watch_starts_its_texts_again(signed_in, db):
    """Another account sees other things."""
    login = await ready(signed_in, db)
    watch = await watch_with(signed_in, login)
    await db.execute(text("UPDATE area SET text = 'before'"))
    await db.commit()
    path = f"/api/watches/{watch['id']}"
    same = (await signed_in.patch(path, json={"login_id": login["id"], "name": "A"})).json()
    assert {area["text"] for area in same["areas"]} == {"before"}
    changed = (await signed_in.patch(path, json={"login_id": None})).json()
    assert {area["text"] for area in changed["areas"]} == {None}
    assert changed["login"] is None


async def test_signing_in_makes_it_ready(signed_in, db):
    login = await ready(signed_in, db)
    found = (await signed_in.get(f"/api/logins/{login['id']}")).json()
    assert found["state"] == "ready"
    row = await service.get(db, login["id"], session=True)
    assert service.read_session(row) == SESSION
    assert service.read_marks(row) == MARKS
    assert row.session_version == 1


async def test_an_older_check_cannot_save_over_a_new_sign_in(signed_in, db):
    login = await ready(signed_in, db)
    renewed = Session({"cookies": [], "origins": []}, {})
    assert await service.save_session(db, login["id"], 1, renewed)
    await service.signed_in(db, login["id"], SESSION, MARKS, "https://x.com/orders", NOW)
    assert not await service.save_session(db, login["id"], 1, renewed)
    row = await service.get(db, login["id"], session=True)
    assert service.read_session(row) == SESSION


async def test_a_session_that_is_too_large(signed_in, db):
    login = await add(signed_in)
    huge = Session({"cookies": [], "origins": []}, {"https://x.com": {"a": "x" * 11_000_000}})
    with pytest.raises(SessionTooLarge):
        await service.signed_in(db, login["id"], huge, MARKS, "https://x.com/orders", NOW)


async def test_nothing_gives_away_the_session(signed_in, db):
    login = await ready(signed_in, db)
    watch = await watch_with(signed_in, login)
    for path in ("/api/logins", f"/api/logins/{login['id']}", "/api/watches", f"/api/watches/{watch['id']}"):
        answer = (await signed_in.get(path)).text
        assert COOKIE not in answer
        assert "Hello Sam" not in answer
    row = (await db.execute(text("SELECT row_to_json(login)::text FROM login"))).scalar()
    raw = json.loads(row)
    for column in ("session", "marks"):
        assert COOKIE.encode() not in bytes.fromhex(raw[column].removeprefix("\\x"))
    assert COOKIE not in row
    assert "Hello Sam" not in row


# An open point from milestone 4


async def test_a_test_alert_holds_no_database_connection(signed_in, app, db):
    """The services can take 20 seconds to answer. Others need the connections meanwhile."""
    release, waiting = asyncio.Event(), asyncio.Event()

    class Slow:
        async def is_ready(self, _):
            return True

        async def send_test(self, *_):
            waiting.set()
            await release.wait()

    app.state.channels = {"push": Slow(), "telegram": Slow()}
    for path in ("/api/telegram/test", f"/api/push/devices/{uuid4()}/test"):
        waiting.clear()
        release.clear()
        request = asyncio.create_task(signed_in.post(path))
        await asyncio.wait_for(waiting.wait(), 5)
        busy = (
            "SELECT count(*) FROM pg_stat_activity WHERE state = 'idle in transaction'"
            " AND datname = current_database() AND pid <> pg_backend_pid()"
        )
        async with async_sessionmaker(db.bind)() as other:
            assert await other.scalar(text(busy)) == 0
        release.set()
        assert (await request).status_code == 204
