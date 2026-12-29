import asyncio
import logging

import pytest
from fastapi.routing import iter_route_contexts
from sqlalchemy import text

from app.account.service import setup_code
from app.config import get_settings
from app.main import create_app
from tests.conftest import client_for

PASSWORD = "correct horse battery"
PREFERENCES = {"time_format": "24h", "push_on": True, "telegram_on": True, "app_address": None}
CODE = setup_code(get_settings().secret_key)


async def set_up(client, password=PASSWORD, code=CODE, timezone="Asia/Riyadh"):
    body = {"code": code, "password": password, "timezone": timezone}
    return await client.post("/api/account/setup", json=body)


async def sign_in(client, password=PASSWORD):
    return await client.post("/api/account/sign-in", json={"password": password})


async def state(client):
    return (await client.get("/api/account/status")).json()["state"]


def code_of(response):
    return response.json()["detail"]["code"]


# Setup


async def test_setup_creates_the_account_and_signs_in(client):
    assert await state(client) == "setup"
    assert (await set_up(client)).status_code == 201
    assert await state(client) == "signed_in"
    assert (await client.get("/api/account")).json() == PREFERENCES | {
        "timezone": "Asia/Riyadh",
        "keep_pictures_days": 90,
    }


async def test_setup_needs_the_code(client):
    r = await set_up(client, code="AAAA-AAAA")
    assert (r.status_code, code_of(r)) == (403, "wrong_code")
    assert await state(client) == "setup"


def test_code_is_easy_to_type():
    assert len(CODE) == 9 and CODE[4] == "-"
    assert setup_code("another key") != CODE


async def test_code_is_accepted_in_lower_case_without_the_dash(client):
    assert (await set_up(client, code=f" {CODE.lower().replace('-', '')} ")).status_code == 201


async def test_code_stops_working_once_there_is_an_account(client, other_client):
    await set_up(client)
    r = await set_up(other_client, password="a different password")
    assert (r.status_code, code_of(r)) == (409, "already_set_up")
    assert (await sign_in(other_client)).status_code == 204


async def test_setup_twice_at_once_makes_one_account(client, other_client):
    answers = await asyncio.gather(set_up(client), set_up(other_client))
    assert sorted(r.status_code for r in answers) == [201, 409]
    assert sorted([await state(client), await state(other_client)]) == ["signed_in", "signed_out"]


async def test_unknown_timezone_is_refused(client):
    r = await set_up(client, timezone="Mars/Olympus")
    assert (r.status_code, code_of(r)) == (422, "unknown_timezone")
    assert await state(client) == "setup"


# Passwords


@pytest.mark.parametrize(
    ("typed_at_setup", "typed_later"),
    [
        ("كلمة مرور طويلة", "كلمة مرور طويلة"),
        ("cafe\u0301 au lait", "caf\u00e9 au lait"),  # the same letters, encoded differently
        ("  spaces stay  ", "  spaces stay  "),
        ("x" * 1000, "x" * 1000),
    ],
    ids=["arabic", "accents", "spaces", "long"],
)
async def test_password_matches_on_another_device(client, other_client, typed_at_setup, typed_later):
    assert (await set_up(client, password=typed_at_setup)).status_code == 201
    assert (await sign_in(other_client, typed_later)).status_code == 204


async def test_long_password_with_accents_matches_in_both_encodings(client, other_client):
    one, two = "\u00e9" * 900, "e\u0301" * 900  # the same 900 letters
    assert (await set_up(client, password=two)).status_code == 201
    assert (await sign_in(other_client, one)).status_code == 204
    assert (await sign_in(other_client, two)).status_code == 204


async def test_spaces_around_a_password_count(client, other_client):
    await set_up(client, password="  spaces stay  ")
    assert (await sign_in(other_client, "spaces stay")).status_code == 401


@pytest.mark.parametrize("password", ["short", "x" * 1001], ids=["short", "long"])
async def test_unusable_passwords_are_refused(client, password):
    r = await set_up(client, password=password)
    assert (r.status_code, code_of(r)) == (422, "weak_password")


async def test_broken_text_is_not_a_server_error(client):
    body = f'{{"code": "{CODE}", "password": "\\ud800 broken text", "timezone": "UTC"}}'
    r = await client.post("/api/account/setup", content=body, headers={"content-type": "application/json"})
    assert r.status_code < 500


# Signing in and out


async def test_wrong_password(client, other_client):
    await set_up(client)
    r = await sign_in(other_client, "not the password")
    assert (r.status_code, code_of(r)) == (401, "wrong_password")
    assert "set-cookie" not in r.headers
    assert await state(other_client) == "signed_out"


async def test_guessing_slows_down(client, other_client, clock):
    await set_up(client)
    for _ in range(5):
        assert (await sign_in(other_client, "nope nope nope")).status_code == 401
    r = await sign_in(other_client)  # even the right password has to wait
    assert (r.status_code, code_of(r), r.headers["retry-after"]) == (429, "too_many_tries", "30")
    assert r.json()["detail"]["message"] == "Too many tries. Try again in 30 seconds."

    clock.advance(seconds=31)
    assert (await sign_in(other_client, "nope nope nope")).status_code == 401
    assert (await sign_in(other_client)).headers["retry-after"] == "60"

    clock.advance(seconds=61)
    assert (await sign_in(other_client)).status_code == 204
    assert (await sign_in(other_client, "nope nope nope")).status_code == 401  # counting starts again


async def test_waiting_never_exceeds_15_minutes(client, other_client, clock):
    await set_up(client)
    for _ in range(20):
        await sign_in(other_client, "nope nope nope")
        clock.advance(minutes=15, seconds=1)
    await sign_in(other_client, "nope nope nope")
    r = await sign_in(other_client)
    assert r.headers["retry-after"] == "900"
    assert r.json()["detail"]["message"] == "Too many tries. Try again in 15 minutes."


async def test_guessing_all_at_once_does_not_help(client, other_client):
    await set_up(client)
    answers = await asyncio.gather(*(sign_in(other_client, f"nope nope {n}") for n in range(20)))
    assert sum(r.status_code == 401 for r in answers) == 5


async def test_someone_guessing_does_not_lock_you_out(client, other_client):
    await set_up(client)
    await client.post("/api/account/sign-out")
    for _ in range(6):
        await sign_in(other_client, "nope nope nope")
    assert (await sign_in(client)).status_code == 204


async def test_guessing_the_setup_code_slows_down_too(client):
    for _ in range(5):
        await set_up(client, code="AAAA-AAAA")
    assert (await set_up(client)).status_code == 429


async def test_sign_out_ends_the_sign_in_on_the_server(client):
    await set_up(client)
    cookies = dict(client.cookies)
    assert (await client.post("/api/account/sign-out")).status_code == 204
    assert not client.cookies
    client.cookies.update(cookies)
    r = await client.get("/api/account")
    assert (r.status_code, code_of(r)) == (401, "signed_out")


async def test_sign_in_ends_after_90_days_unused(client, clock):
    await set_up(client)
    for _ in range(2):  # using it starts the 90 days again
        clock.advance(days=89)
        r = await client.get("/api/account")
        assert r.status_code == 200
        assert "Max-Age=7776000" in r.headers["set-cookie"]
    clock.advance(days=91)
    assert (await client.get("/api/account")).status_code == 401


async def test_cookie_is_protected(client, app):
    cookie = (await set_up(client)).headers["set-cookie"]
    assert cookie.startswith("megoo_session=")
    assert all(part in cookie for part in ["HttpOnly", "SameSite=lax", "Path=/"])
    assert "Secure" not in cookie  # or signing in over plain http at home wouldn't work
    async with client_for(app, base_url="https://test") as secure:
        assert "Secure" in (await sign_in(secure)).headers["set-cookie"]


async def test_database_holds_no_usable_token(client, db):
    await set_up(client)
    stored = str((await db.execute(text("SELECT * FROM sign_in"))).all())
    assert client.cookies["megoo_session"] not in stored


async def test_status_while_signing_out_elsewhere(client, other_client, clock):
    await set_up(client)
    for _ in range(15):
        await sign_in(client)
        other_client.cookies.update(dict(client.cookies))
        clock.advance(minutes=1)  # or there would be nothing to update
        asks = [client.get("/api/account/status") for _ in range(12)]
        asks.insert(4, other_client.post("/api/account/sign-out"))
        assert {r.status_code for r in await asyncio.gather(*asks)} == {200, 204}


async def test_a_restart_does_not_forget_guesses(app, client, other_client, clock):
    await set_up(client)
    for _ in range(5):
        await sign_in(other_client, "nope nope nope")
    restarted = create_app(clock=clock)
    async with restarted.router.lifespan_context(restarted), client_for(restarted, "10.0.0.2") as same_device:
        assert (await sign_in(same_device)).status_code == 429


# Settings


async def test_changing_the_password_signs_out_other_devices(client, other_client):
    await set_up(client)
    await sign_in(other_client)
    body = {"current": PASSWORD, "new": "a brand new password"}
    assert (await client.post("/api/account/password", json=body)).status_code == 204
    assert await state(client) == "signed_in"
    assert await state(other_client) == "signed_out"
    assert (await sign_in(other_client)).status_code == 401
    assert (await sign_in(other_client, "a brand new password")).status_code == 204


async def test_changing_the_password_needs_the_current_one(client):
    await set_up(client)
    r = await client.post("/api/account/password", json={"current": "nope", "new": "a brand new password"})
    assert (r.status_code, code_of(r)) == (401, "wrong_password")
    r = await client.post("/api/account/password", json={"current": PASSWORD, "new": "short"})
    assert (r.status_code, code_of(r)) == (422, "weak_password")


async def test_changing_the_timezone(client):
    await set_up(client)
    r = await client.patch("/api/account", json={"timezone": "Europe/Paris"})
    assert r.json() == PREFERENCES | {"timezone": "Europe/Paris", "keep_pictures_days": 90}
    assert (await client.get("/api/account")).json() == r.json()
    assert code_of(await client.patch("/api/account", json={"timezone": "nope"})) == "unknown_timezone"


async def test_choosing_how_long_pictures_are_kept(client):
    await set_up(client)
    r = await client.patch("/api/account", json={"keep_pictures_days": 365})
    assert r.json() == PREFERENCES | {"timezone": "Asia/Riyadh", "keep_pictures_days": 365}
    assert code_of(await client.patch("/api/account", json={"keep_pictures_days": 7})) == "invalid_input"


async def test_choosing_the_time_format(client):
    await set_up(client)
    r = await client.patch("/api/account", json={"time_format": "12h"})
    assert r.json()["time_format"] == "12h"
    assert (await client.get("/api/account")).json()["time_format"] == "12h"
    for other in ("24", "AM/PM", None):
        assert code_of(await client.patch("/api/account", json={"time_format": other})) == "invalid_input"


# Everything else


async def test_every_other_route_needs_sign_in(app, client):
    open_routes = {
        "/api/health",
        "/api/account/status",
        "/api/account/setup",
        "/api/account/sign-in",
        "/api/account/sign-out",
    }
    found = set()
    for route in iter_route_contexts(app.routes):
        if route.path in open_routes or not hasattr(route, "methods") or route.methods is None:
            continue  # WebSockets have tests of their own, in logins/test_bridge.py
        for method in route.methods - {"HEAD", "OPTIONS"}:
            found.add((method, route.path))
            r = await client.request(method, route.path, json={})
            assert (r.status_code, code_of(r)) == (401, "signed_out"), route.path
    assert ("GET", "/api/account") in found


async def test_nothing_secret_is_logged(client, caplog):
    caplog.set_level(logging.DEBUG)
    await set_up(client)
    await sign_in(client, "not the password")
    await sign_in(client)
    for secret in [PASSWORD, "not the password", client.cookies["megoo_session"]]:
        assert secret not in caplog.text


async def test_setup_code_is_logged_until_there_is_an_account(app, client, caplog):
    caplog.set_level(logging.INFO)
    async with app.router.lifespan_context(app):
        assert f"Setup code: {CODE}" in caplog.text
    caplog.clear()
    await set_up(client)
    async with app.router.lifespan_context(app):
        assert "Setup code" not in caplog.text


async def test_opening_the_app_renews_the_sign_in(client, clock):
    # The app asks for its status every time it opens.
    await set_up(client)
    for _ in range(3):
        clock.advance(days=60)
        r = await client.get("/api/account/status")
        assert r.json() == {"state": "signed_in"}
        assert "Max-Age=7776000" in r.headers["set-cookie"]


async def test_status_sets_no_cookie_when_signed_out(client):
    await set_up(client)
    await client.post("/api/account/sign-out")
    assert "set-cookie" not in (await client.get("/api/account/status")).headers
