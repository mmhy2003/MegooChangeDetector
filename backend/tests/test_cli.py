import io
import json
import re

import pytest
from sqlalchemy import select

from app import cli
from app.config import get_settings
from app.jobs import queue
from app.jobs.models import Job
from tests.test_account import CODE, PASSWORD, set_up, sign_in, state

NEW = "a brand new password"


@pytest.fixture
def type_in(monkeypatch):
    def prepare(*answers):
        waiting = list(answers)
        monkeypatch.setattr(cli, "getpass", lambda prompt: waiting.pop(0))

    return prepare


async def test_setup_code(client, capsys):
    assert await cli.run("setup-code") == 0
    assert capsys.readouterr().out.strip() == CODE
    await set_up(client)
    assert await cli.run("setup-code") == 1
    assert capsys.readouterr().out.strip() == "This installation already has an account."


async def test_reset_password_ends_every_sign_in(client, type_in):
    await set_up(client)
    type_in(NEW, NEW)
    assert await cli.run("reset-password") == 0
    assert await state(client) == "signed_out"
    assert (await sign_in(client, NEW)).status_code == 204


async def test_reset_password_ends_the_wait(client, type_in):
    await set_up(client)
    for _ in range(6):
        await sign_in(client, "not the password")
    type_in(NEW, NEW)
    assert await cli.run("reset-password") == 0
    assert (await sign_in(client, NEW)).status_code == 204


@pytest.mark.parametrize("answers", [(NEW, "something else"), ("short", "short")])
async def test_reset_password_refuses(client, type_in, answers):
    await set_up(client)
    type_in(*answers)
    assert await cli.run("reset-password") == 1
    assert (await sign_in(client, PASSWORD)).status_code == 204


async def test_reset_password_without_an_account(db, type_in, capsys):
    assert await cli.run("reset-password") == 1
    assert "no account yet" in capsys.readouterr().out


# Backups


async def about(capsys):
    assert await cli.run("about") == 0
    return json.loads(capsys.readouterr().out)


async def can_restore(monkeypatch, text):
    monkeypatch.setattr("sys.stdin", io.StringIO(text))
    return await cli.run("can-restore")


async def test_about_says_what_is_in_it_and_no_secrets(client, capsys, clock):
    assert (await about(capsys))["account"] is False
    await set_up(client)
    body = {"url": "https://secret.example/x", "areas": [{"name": "A", "selector": "a"}]}
    assert (await client.post("/api/watches", json=body)).status_code == 201
    found = await about(capsys)
    assert found["account"] is True and (found["watches"], found["changes"]) == (1, 0)
    assert re.fullmatch(r"[0-9a-f]{12}", found["revision"]) and re.fullmatch(r"[0-9a-f]{16}", found["key"])
    settings = get_settings()
    text = json.dumps(found)
    assert not any(s in text for s in ("secret.example", settings.encryption_key, settings.secret_key, CODE))


async def test_a_backup_of_our_own_can_be_restored(client, capsys, monkeypatch):
    assert await can_restore(monkeypatch, json.dumps(await about(capsys))) == 0


async def test_with_another_key_it_says_so(client, capsys, monkeypatch):
    mine = json.dumps(await about(capsys))
    monkeypatch.setattr(get_settings(), "encryption_key", "another-key-0123456789-0123456789")
    assert await can_restore(monkeypatch, mine) == 4
    assert "another ENCRYPTION_KEY" in capsys.readouterr().out


async def test_one_from_a_newer_version(client, capsys, monkeypatch):
    newer = await about(capsys) | {"revision": "ffffffffffff"}
    assert await can_restore(monkeypatch, json.dumps(newer)) == 3
    assert "newer version" in capsys.readouterr().out


@pytest.mark.parametrize(
    "text", ["", "hello", "[]", "{}", '{"megoo": 1}', '{"megoo": "x", "revision": "a", "key": "b"}']
)
async def test_something_that_is_not_a_backup(client, capsys, monkeypatch, text):
    assert await can_restore(monkeypatch, text) == 5
    assert "isn't a backup" in capsys.readouterr().out


async def test_after_restoring_nobody_is_signed_in_and_jobs_are_free(client, db, clock):
    await set_up(client)
    for _ in range(2):
        await queue.put(db, "clean_up", None, clock())
    await queue.take(db, clock(), ["clean_up"])
    await db.commit()
    assert await cli.run("after-restore") == 0
    assert await state(client) == "signed_out"
    db.expire_all()
    job = await db.scalar(select(Job).where(Job.kind == "clean_up"))
    assert (job.taken_by, job.taken_until, job.tries) == (None, None, 0)
