import asyncio
import json
from contextlib import asynccontextmanager
from uuid import uuid4

import pytest
from sqlalchemy import text

from app import events
from tests.conftest import client_for
from tests.test_account import sign_in


@asynccontextmanager
async def listening(app, client):
    """Opens the stream the way a browser does, and collects what arrives."""
    received, ended = [], asyncio.Event()

    async def listen():
        # Straight to the app: the test client only gives an answer once it's complete.
        cookies = "; ".join(f"{k}={v}" for k, v in client.cookies.items())
        scope = {
            "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "GET", "scheme": "http",
            "path": "/api/events", "raw_path": b"/api/events", "query_string": b"", "root_path": "",
            "headers": [(b"cookie", cookies.encode())], "client": ("10.0.0.1", 1), "server": ("test", 80),
        }  # fmt: skip
        gone = asyncio.Event()

        async def receive():
            await gone.wait()
            return {"type": "http.disconnect"}

        async def send(message):
            if message["type"] == "http.response.start":
                received.append(("status", message["status"], dict(message["headers"])))
            elif body := message.get("body", b"").decode():
                received.extend(line for line in body.split("\n") if line)

        await app(scope, receive, send)
        ended.set()

    task = asyncio.create_task(listen())
    async with asyncio.timeout(5):
        while len(received) < 2:  # the status and the first comment
            await asyncio.sleep(0.01)
    try:
        yield received, ended
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


async def until(condition, seconds=1):
    async with asyncio.timeout(seconds):
        while not condition():
            await asyncio.sleep(0.01)


def data(received):
    return [json.loads(line.removeprefix("data: ")) for line in received if str(line).startswith("data: ")]


async def test_events_arrive_within_a_second(app, signed_in, db):
    id = uuid4()
    async with listening(app, signed_in) as (received, _):
        assert received[0][1] == 200
        assert received[0][2][b"content-type"].startswith(b"text/event-stream")
        await events.tell(db, "watch", id)
        await db.commit()
        await until(lambda: data(received))
        assert data(received) == [{"kind": "watch", "id": str(id)}]


async def test_nothing_is_told_when_nothing_was_saved(app, signed_in, db):
    async with listening(app, signed_in) as (received, _):
        await events.tell(db, "watch", uuid4())
        await db.rollback()
        await events.tell(db, "change", uuid4())
        await db.commit()
        await until(lambda: data(received))
        assert [event["kind"] for event in data(received)] == ["change"]


async def test_every_open_screen_hears_it(app, signed_in, db):
    async with listening(app, signed_in) as (one, _), listening(app, signed_in) as (two, _):
        await events.tell(db, "preview", uuid4())
        await db.commit()
        await until(lambda: data(one) and data(two))


def test_a_full_screen_does_not_affect_the_others():
    hub = events.Events("postgresql+asyncpg://unused")
    full, empty = asyncio.Queue(), asyncio.Queue()
    hub._screens = [full, empty]  # in this order
    for _ in range(events.MOST_WAITING):
        full.put_nowait("old")
    hub._pass_on("news")
    assert (full.qsize(), full.get_nowait()) == (1, events.EVERYTHING)
    assert (empty.qsize(), empty.get_nowait()) == (1, "news")


async def test_events_need_sign_in(client):
    assert (await client.get("/api/events")).status_code == 401


async def test_the_stream_ends_after_signing_out(app, signed_in, monkeypatch):
    monkeypatch.setattr(events, "HEARTBEAT", 0.1)
    async with listening(app, signed_in) as (_, ended):
        await asyncio.sleep(0.3)
        assert not ended.is_set()
        async with client_for(app) as same_browser:
            same_browser.cookies.update(dict(signed_in.cookies))
            await same_browser.post("/api/account/sign-out")
        await until(ended.is_set, 2)


async def test_streams_go_on_after_the_database_connection_is_lost(app, signed_in, db, monkeypatch):
    monkeypatch.setattr(events, "RECONNECT_AFTER", 0.1)
    async with listening(app, signed_in) as (received, _):
        kill = "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE query LIKE 'LISTEN%'"
        await db.execute(text(kill + " AND datname = current_database()"))
        await db.commit()

        # What happened in between can't be known, so the screens are told to look at everything.
        await until(lambda: {"kind": "everything", "id": None} in data(received), 5)
        await events.tell(db, "watch", uuid4())
        await db.commit()
        await until(lambda: data(received)[-1]["kind"] == "watch", 5)


@pytest.mark.parametrize(
    ("method", "end", "kind"), [("PATCH", "", "watch"), ("POST", "/pause", "watch"), ("DELETE", "", "watch")]
)
async def test_editing_a_watch_is_told(app, signed_in, method, end, kind):
    await sign_in(signed_in)
    areas = [{"name": "a", "selector": "a"}]
    watch = (await signed_in.post("/api/watches", json={"url": "https://x.com", "areas": areas})).json()
    async with listening(app, signed_in) as (received, _):
        await signed_in.request(method, f"/api/watches/{watch['id']}{end}", json={"name": "x"})
        await until(lambda: data(received))
        assert data(received)[0] == {"kind": kind, "id": watch["id"]}
