"""Turning on Sign in for me, without a browser."""

import json

import pytest
from sqlalchemy import select, text

from app.jobs.models import Job
from app.logins import service
from tests.logins.test_logins import MARKS, NOW, SESSION, add, ready

SECRET = {"username": "sam@example.com", "password": "hunter2-secret"}


async def test_turning_it_on_starts_a_try(signed_in, db):
    login = await ready(signed_in, db)
    path = f"/api/logins/{login['id']}"
    assert (login["automatic"], login["username"], login["automatic_message"]) == ("off", None, None)
    assert (await signed_in.put(f"{path}/automatic", json=SECRET)).status_code == 202
    found = (await signed_in.get(path)).json()
    assert (found["automatic"], found["username"]) == ("trying", "sam@example.com")
    (job,) = await db.scalars(select(Job).where(Job.kind == "try_sign_in"))
    assert str(job.subject) == str(job.group) == login["id"]
    assert (await signed_in.delete(f"{path}/automatic")).status_code == 204
    found = (await signed_in.get(path)).json()
    assert (found["automatic"], found["username"]) == ("off", None)
    assert (await db.scalar(text("SELECT count(*) FROM login WHERE password IS NOT NULL"))) == 0
    assert (await db.scalar(text("SELECT count(*) FROM job WHERE kind = 'try_sign_in'"))) == 0


async def test_only_after_the_user_has_signed_in_once(signed_in):
    login = await add(signed_in)
    r = await signed_in.put(f"/api/logins/{login['id']}/automatic", json=SECRET)
    assert (r.status_code, r.json()["detail"]["code"]) == (409, "sign_in_first")


@pytest.mark.parametrize("missing", ["username", "password"])
async def test_both_are_needed(signed_in, db, missing):
    login = await ready(signed_in, db)
    r = await signed_in.put(f"/api/logins/{login['id']}/automatic", json=SECRET | {missing: ""})
    assert r.status_code == 422
    assert "hunter2" not in r.text


async def test_nothing_gives_away_the_password(signed_in, db, caplog):
    caplog.set_level("DEBUG")
    login = await ready(signed_in, db)
    r = await signed_in.put(f"/api/logins/{login['id']}/automatic", json=SECRET)
    answers = [r.text, (await signed_in.get("/api/logins")).text]
    row = (await db.execute(text("SELECT row_to_json(login)::text FROM login"))).scalar()
    for found in (*answers, caplog.text, row):
        assert "hunter2" not in found
    for column in ("username", "password"):
        assert b"hunter2" not in bytes.fromhex(json.loads(row)[column].removeprefix("\\x"))
        assert b"sam@" not in bytes.fromhex(json.loads(row)[column].removeprefix("\\x"))


async def test_signing_in_allows_another_try(signed_in, db):
    login = await ready(signed_in, db)
    found = await service.get(db, login["id"])
    found.automatic, found.automatic_failed, found.automatic_message = "on", True, "It didn't work."
    await db.commit()
    await service.signed_in(db, login["id"], SESSION, MARKS, "https://x.com/orders", NOW)
    await db.commit()
    found = await service.get(db, login["id"])
    assert (found.automatic, found.automatic_failed, found.automatic_message) == ("on", False, None)
