import pytest

from app import cli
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
