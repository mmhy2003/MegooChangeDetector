"""Who may connect to the login browser, and what is passed on. Without a browser."""

import asyncio
import json
from contextlib import asynccontextmanager

import aiohttp
import pytest
import uvicorn
from sqlalchemy import select

from app.jobs import queue
from app.jobs.models import Job
from app.logins.bridge import INTERNAL, door_key
from tests.logins.test_logins import add


@pytest.fixture
async def server(app):
    """The app on a real port, because the test client can't do WebSockets."""
    config = uvicorn.Config(app, "127.0.0.1", 0, log_level="debug", lifespan="off", access_log=False)
    server = uvicorn.Server(config)
    task = asyncio.create_task(server.serve())
    async with asyncio.timeout(10):
        while not server.started:
            await asyncio.sleep(0.01)
    yield f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
    server.should_exit = True
    await task


@pytest.fixture
def connect(server, signed_in):
    @asynccontextmanager
    async def connect(path, headers=None, cookies=None):
        async with aiohttp.ClientSession(cookies=cookies) as http:
            async with http.ws_connect(server + path, headers=headers) as socket:
                yield socket

    return connect


@pytest.fixture
def screen(connect, signed_in, server):
    def screen(login, **headers):
        cookies = dict(signed_in.cookies.items())
        return connect(f"/api/logins/{login['id']}/browser", {"Origin": server} | headers, cookies)

    return screen


@pytest.fixture
def checker(connect):
    def checker(login, key=None):
        key = door_key(login["id"]) if key is None else key
        return connect(INTERNAL + login["id"], {"Authorization": f"Bearer {key}"})

    return checker


async def start(client, login, **body):
    return await client.post(f"/api/logins/{login['id']}/browser", json=body)


async def jobs(db):
    db.expire_all()
    return [str(j) for j in await db.scalars(select(Job.subject).where(Job.kind == "sign_in"))]


async def read(socket):
    message = await socket.receive(timeout=5)
    return message.data if message.type == aiohttp.WSMsgType.BINARY else json.loads(message.data)


async def test_passes_everything_on(signed_in, screen, checker):
    login = await add(signed_in)
    async with screen(login) as phone:
        await phone.send_json({"t": "size", "w": 280, "h": 500})
        await asyncio.sleep(0.1)
        async with checker(login) as browser:
            # The size was sent before the browser was there.
            assert await read(browser) == {"t": "size", "w": 280, "h": 500}
            await browser.send_bytes(b"picture")
            assert await read(phone) == b"picture"
            await browser.send_json({"t": "page", "url": "https://x.com"})
            assert await read(phone) == {"t": "page", "url": "https://x.com"}
            await phone.send_json({"t": "text", "s": "abc"})
            assert await read(browser) == {"t": "text", "s": "abc"}


async def test_a_second_screen_takes_over(signed_in, screen, checker):
    login = await add(signed_in)
    async with checker(login) as browser, screen(login) as first:
        await first.send_json({"t": "size", "w": 1, "h": 1})
        await read(browser)
        async with screen(login) as second:
            closed = await first.receive(timeout=5)
            assert (closed.type, closed.data) == (aiohttp.WSMsgType.CLOSE, 4001)
            await second.send_json({"t": "size", "w": 2, "h": 2})
            assert (await read(browser))["w"] == 2
            await browser.send_bytes(b"picture")
            assert await read(second) == b"picture"


async def test_the_browser_survives_a_screen_that_leaves(signed_in, screen, checker):
    login = await add(signed_in)
    async with checker(login) as browser:
        async with screen(login) as phone:
            await phone.send_json({"t": "size", "w": 1, "h": 1})
            await read(browser)
        await browser.send_bytes(b"nobody sees this")
        async with screen(login) as phone:
            await phone.send_json({"t": "size", "w": 1, "h": 1})
            assert (await read(browser))["t"] == "size"


async def test_a_stopped_checker_says_so(signed_in, screen, checker, db):
    login = await add(signed_in)
    await start(signed_in, login)
    async with screen(login) as phone:
        async with checker(login):
            await phone.send_json({"t": "size", "w": 1, "h": 1})
            await asyncio.sleep(0.1)
        assert (await read(phone))["code"] == "interrupted"
    assert await jobs(db) == []  # or it would open again for nobody


@pytest.mark.parametrize("wrong", ["no cookie", "signed out", "other origin", "no origin"])
async def test_strangers_cannot_connect_as_a_screen(signed_in, connect, server, wrong):
    login = await add(signed_in)
    cookies, headers = dict(signed_in.cookies.items()), {"Origin": server}
    if wrong == "no cookie":
        cookies = {}
    elif wrong == "signed out":
        await signed_in.post("/api/account/sign-out")
    elif wrong == "other origin":
        headers = {"Origin": "https://evil.example"}
    else:
        headers = {}
    with pytest.raises(aiohttp.WSServerHandshakeError) as caught:
        async with connect(f"/api/logins/{login['id']}/browser", headers, cookies):
            pass
    assert caught.value.status == 403


@pytest.mark.parametrize("wrong", ["", "nonsense", "of another login"])
async def test_strangers_cannot_connect_as_the_checker(signed_in, checker, wrong):
    login, other = await add(signed_in), await add(signed_in)
    with pytest.raises(aiohttp.WSServerHandshakeError) as caught:
        async with checker(login, door_key(other["id"]) if wrong == "of another login" else wrong):
            pass
    assert caught.value.status == 403


async def test_the_address_from_the_settings_is_a_right_origin(signed_in, screen):
    """Behind another proxy, the app may not see the address that the user sees."""
    login = await add(signed_in)
    await signed_in.patch("/api/account", json={"app_address": "https://megoo.example.com"})
    async with screen(login, Origin="https://megoo.example.com"):
        pass


async def test_signing_out_closes_the_screen(signed_in, screen, monkeypatch):
    monkeypatch.setattr("app.logins.bridge.LOOK_EVERY", 0.05)
    login = await add(signed_in)
    async with screen(login) as phone:
        await signed_in.post("/api/account/sign-out")
        closed = await phone.receive(timeout=5)
        assert closed.type == aiohttp.WSMsgType.CLOSE


async def test_only_one_login_browser_at_a_time(signed_in, db):
    shop, portal = await add(signed_in, "Shop"), await add(signed_in, "Portal")
    assert (await start(signed_in, shop)).status_code == 202
    assert (await start(signed_in, shop)).status_code == 202
    r = await start(signed_in, portal)
    assert r.status_code == 409
    assert r.json()["detail"] == {
        "code": "another_open",
        "message": "You're still signing in to Shop.",
    }
    assert (await start(signed_in, portal, instead=True)).status_code == 202
    assert await jobs(db) == [portal["id"]]
    assert (await signed_in.delete(f"/api/logins/{portal['id']}/browser")).status_code == 204
    assert await jobs(db) == []


async def test_opening_it_again_keeps_the_browser_that_is_running(signed_in, checker, db, clock, app):
    login = await add(signed_in)
    await start(signed_in, login)
    async with app.state.sessions.begin() as other:
        job = await queue.take(other, clock(), queue.SIGN_INS)
    async with checker(login):
        await start(signed_in, login)
        async with app.state.sessions.begin() as other:
            assert await queue.keep(other, job, clock())  # it's still the same one


async def test_closing_reaches_the_browser(signed_in, checker):
    login = await add(signed_in)
    await start(signed_in, login)
    async with checker(login) as browser:
        await signed_in.delete(f"/api/logins/{login['id']}/browser")
        assert (await browser.receive(timeout=5)).type == aiohttp.WSMsgType.CLOSE


async def test_nothing_typed_reaches_a_log(signed_in, screen, checker, caplog):
    caplog.set_level("DEBUG")
    login = await add(signed_in)
    async with checker(login) as browser, screen(login) as phone:
        await phone.send_json({"t": "text", "s": "hunter2-secret"})
        assert (await read(browser))["s"] == "hunter2-secret"
    assert "hunter2-secret" not in caplog.text
    assert door_key(login["id"]) not in caplog.text


async def test_a_screen_is_told_when_it_was_closed_elsewhere(signed_in, screen, checker):
    login = await add(signed_in)
    await start(signed_in, login)
    async with checker(login), screen(login) as phone:
        await phone.send_json({"t": "size", "w": 1, "h": 1})
        await asyncio.sleep(0.1)
        await signed_in.delete(f"/api/logins/{login['id']}/browser")
        assert (await read(phone))["code"] == "closed"


async def test_opening_again_right_after_closing(signed_in, checker, db):
    login = await add(signed_in)
    await start(signed_in, login)
    async with checker(login) as browser:
        await signed_in.delete(f"/api/logins/{login['id']}/browser")
        await start(signed_in, login)  # the old one hasn't gone yet
        assert await jobs(db) == [login["id"]]
        await browser.close()
    await asyncio.sleep(0.2)
    assert await jobs(db) == [login["id"]]  # and its end doesn't take the new one along
