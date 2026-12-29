import asyncio
import contextlib
import json
from contextlib import asynccontextmanager
from uuid import uuid4

import pytest
from sqlalchemy import update

from app.fetching.answer import for_screen, from_screen, parse
from app.fetching.client import ApiError, Playing, Raw
from app.fetching.models import ApiLook
from app.fetching.playing import Places, Relay
from app.pages.shots import Shot
from app.watches.models import Area

VIDEO = "https://cdn.example/v/clip.mp4?sig=SECRET"
PICTURE = "https://cdn.example/v/a.jpg?sig=SECRET"
DATA = b"0123456789"


class Fetcher:
    def __init__(self):
        self.asked, self.open, self.problem = [], 0, None
        self.pieces = [DATA]

    @asynccontextmanager
    async def play(self, url, part):
        self.asked.append((url, part))
        if self.problem:
            raise ApiError("not_playable", self.problem)
        self.open += 1

        async def pieces():
            for piece in self.pieces:
                await asyncio.sleep(0)
                if isinstance(piece, Exception):
                    raise piece
                yield piece

        headers = {"Content-Type": "video/mp4", "Content-Length": str(len(DATA))}
        try:
            yield Playing(206 if part else 200, headers, pieces())
        finally:
            self.open -= 1

    async def picture(self, url):
        self.asked.append(url)
        if self.problem:
            raise ApiError("not_loaded", self.problem)
        return Shot(b"JPEG", (1, 1))


@pytest.fixture
def fetcher(app):
    app.state.fetcher = Fetcher()
    return app.state.fetcher


@pytest.fixture
async def area(signed_in, fetcher, db):
    """A video that was found by the last check."""
    areas = [{"name": "Clip", "selector": None, "path": [], "show_as": "video", "rule": "other_file"}]
    body = {"kind": "api", "url": "https://api.example/x", "areas": areas}
    watch = (await signed_in.post("/api/watches", json=body)).json()
    await db.execute(update(Area).values(address=VIDEO))
    await db.commit()
    return watch["areas"][0]["id"]


def code_of(response):
    return response.status_code, response.json()["detail"]["code"]


async def test_playing(signed_in, area, fetcher):
    r = await signed_in.get(f"/api/media/{area}")
    assert (r.status_code, r.content) == (200, DATA)
    r = await signed_in.get(f"/api/media/{area}", headers={"Range": "bytes=0-"})
    assert r.status_code == 206
    assert fetcher.asked == [(VIDEO, None), (VIDEO, "bytes=0-")]
    expected = {
        "content-type": "video/mp4",
        "content-length": "10",
        "cache-control": "private, no-store",
        "x-content-type-options": "nosniff",
        "content-security-policy": "sandbox; default-src 'none'",
        "content-disposition": "inline",
    }
    assert expected.items() <= dict(r.headers).items()
    assert fetcher.open == 0


async def test_each_gives_its_place_back(signed_in, area, fetcher, app):
    for n in range(6):
        assert (await signed_in.get(f"/api/media/{area}?player={n}")).status_code == 200
    fetcher.pieces = [DATA, OSError()]
    for n in range(6):
        with contextlib.suppress(Exception):  # it breaks off
            await signed_in.get(f"/api/media/{area}?player=broken-{n}")
    fetcher.problem = "not_accepted"
    for n in range(6):
        assert (await signed_in.get(f"/api/media/{area}?player=refused-{n}")).status_code == 409
    assert (app.state.places._taken, fetcher.open) == ({}, 0)


async def test_the_database_is_not_kept_while_playing(signed_in, area, fetcher, app):
    """Somebody may watch for hours, and there are only a few connections."""
    pool, used = app.state.sessions.kw["bind"].pool, []

    async def pieces():
        used.append(pool.checkedout())
        yield DATA

    @asynccontextmanager
    async def play(url, part):
        used.append(pool.checkedout())
        yield Playing(200, {"Content-Type": "video/mp4"}, pieces())

    fetcher.play = play
    assert (await signed_in.get(f"/api/media/{area}")).content == DATA
    assert used == [1, 0]  # while asking, and while playing


async def test_an_odd_range_is_not_passed_on(signed_in, area, fetcher):
    for odd in ("bytes=0-1,5-9", "bytes=a-", "bytes=-5\r\nX: y".replace("\r\n", " "), "x" * 500):
        await signed_in.get(f"/api/media/{area}", headers={"Range": odd})
    assert [part for _, part in fetcher.asked] == [None] * 4


@pytest.mark.parametrize("show_as, address", [("text", VIDEO), ("picture", VIDEO), ("video", None)])
async def test_only_video_and_sound(signed_in, area, fetcher, db, show_as, address):
    await db.execute(update(Area).values(show_as=show_as, address=address))
    await db.commit()
    for ask in (signed_in.get(f"/api/media/{area}"), signed_in.post(f"/api/media/{area}/try")):
        assert code_of(await ask) == (404, "not_found")
    assert code_of(await signed_in.get(f"/api/media/{uuid4()}")) == (404, "not_found")
    assert fetcher.asked == []


async def test_trying(signed_in, area, fetcher, db):
    assert (await signed_in.post(f"/api/media/{area}/try")).status_code == 204
    assert (fetcher.asked, fetcher.open) == ([(VIDEO, "bytes=0-1")], 0)
    fetcher.problem = "not_accepted"
    r = await signed_in.post(f"/api/media/{area}/try")
    assert code_of(r) == (409, "not_playable")
    assert r.json()["detail"]["message"] == "This video can't be played. Its address may have expired."
    assert "SECRET" not in r.text
    await db.execute(update(Area).values(show_as="sound"))
    await db.commit()
    r = await signed_in.get(f"/api/media/{area}")
    assert (code_of(r), r.json()["detail"]["message"][:10]) == ((409, "not_playable"), "This sound")


async def test_a_site_that_sends_nothing(signed_in, area, fetcher):
    fetcher.pieces = []
    assert code_of(await signed_in.post(f"/api/media/{area}/try")) == (409, "not_playable")


# Who may play


def test_places():
    places, ended = Places(most=2), []
    for player in ("a", "b"):
        assert places.take(player, lambda player=player: ended.append(player))
    assert not places.has_room("c")
    assert not places.take("c", lambda: None)
    assert places.has_room("a")
    mine = lambda: ended.append("a again")  # noqa: E731
    assert places.take("a", mine)  # the same player asks for another part
    assert ended == ["a"]
    places.leave("a", lambda: None)  # that's from before
    assert not places.has_room("c")
    places.leave("a", mine)
    assert places.has_room("c")


async def test_the_fifth_one(signed_in, area, app):
    for player in range(4):
        assert app.state.places.take(str(player), lambda: None)
    for ask in (
        signed_in.post(f"/api/media/{area}/try?player=5"),
        signed_in.get(f"/api/media/{area}?player=5"),
    ):
        r = await ask
        assert code_of(r) == (409, "busy")
        assert r.json()["detail"]["message"] == "Four are playing already. Close one first."
    assert (await signed_in.post(f"/api/media/{area}/try?player=3")).status_code == 204
    assert (await signed_in.get(f"/api/media/{area}?player=3")).status_code == 200


# How it ends


class Viewer:
    """Takes what is sent, and can stop or leave."""

    def __init__(self, stops_after=None, leaves_after=None):
        self.got, self.messages = b"", []
        self.stops_after, self.leaves_after = stops_after, leaves_after
        self.gone = asyncio.Event()

    async def send(self, message):
        self.messages.append(message)
        self.got += message.get("body", b"")
        if self.stops_after is not None and len(self.got) >= self.stops_after:
            await asyncio.sleep(60)
        if self.leaves_after is not None and len(self.got) >= self.leaves_after:
            self.gone.set()
            await asyncio.sleep(60)

    async def receive(self):
        await self.gone.wait()
        return {"type": "http.disconnect"}


async def relayed(viewer, pieces, paused=600):
    ended = []

    async def source():
        for piece in pieces:
            if isinstance(piece, Exception):
                raise piece
            yield piece

    async def close():
        ended.append(True)

    relay = Relay(Playing(200, {"Content-Type": "video/mp4"}, source()), close, paused=paused)
    async with asyncio.timeout(5):
        await relay({"type": "http"}, viewer.receive, viewer.send)
    return ended


async def test_to_its_end():
    viewer = Viewer()
    assert await relayed(viewer, [b"ab", b"cd"]) == [True]
    assert (viewer.got, viewer.messages[-1]["more_body"]) == (b"abcd", False)


async def test_a_viewer_who_leaves():
    viewer = Viewer(leaves_after=2)
    assert await relayed(viewer, [b"ab"] * 100) == [True]
    assert viewer.got == b"ab"


async def test_a_viewer_who_pauses_for_long():
    viewer = Viewer(stops_after=2)
    assert await relayed(viewer, [b"ab"] * 100, paused=0.1) == [True]


@pytest.mark.parametrize("error", [ApiError("x"), OSError(), TimeoutError()])
async def test_a_site_that_breaks_off(error):
    viewer = Viewer()
    assert await relayed(viewer, [b"ab", error]) == [True]
    assert viewer.messages[-1]["more_body"]  # so nobody takes it for all of it


async def test_another_part_for_the_same_player():
    viewer = Viewer(stops_after=2)
    relay = None
    ended = []

    async def source():
        for _ in range(100):
            yield b"ab"

    async def close():
        ended.append(True)

    relay = Relay(Playing(200, {}, source()), close)
    task = asyncio.create_task(relay({"type": "http"}, viewer.receive, viewer.send))
    await asyncio.sleep(0.05)
    relay.end()
    async with asyncio.timeout(2):
        await task
    assert ended == [True]


# Pictures while choosing


@pytest.fixture
async def look(signed_in, fetcher, db, clock):
    value = parse(Raw(json.dumps({"users": [{"id": 1, "avatar": PICTURE}], "name": "Sam"}).encode()), [])
    empty = {"method": "GET", "body": "", "headers": [], "params": []}
    row = ApiLook(url="https://api.example/x", request=empty, state="ready", created_at=clock())
    row.answer = for_screen(value)
    db.add(row)
    await db.commit()
    return f"/api/fetches/{row.id}/picture"


def path(*parts):
    return {"path": json.dumps(parts)}


AVATAR = path({"name": "users"}, {"by": "id", "is": "1"}, {"name": "avatar"})


async def test_a_picture_while_choosing(signed_in, look, fetcher):
    r = await signed_in.get(look, params=AVATAR)
    assert (r.status_code, r.content, r.headers["content-type"]) == (200, b"JPEG", "image/jpeg")
    assert r.headers["cache-control"] == "private, no-store"
    assert fetcher.asked == [PICTURE]


@pytest.mark.parametrize(
    ("why", "message"),
    [
        ("not_accepted", "The picture doesn't load. Its address may have expired, or the site refuses it."),
        ("too_slow", "The picture doesn't load. Its address may have expired, or the site refuses it."),
        ("too_large", "The picture is too large. The app takes up to 10 MB and 40 million pixels."),
        ("not_a_picture", "There's no picture at this address that the app can read."),
        ("own_address", "This address belongs to the app itself."),
        ("fetcher_down", "The app's helper for APIs isn't answering."),
    ],
)
async def test_why_it_does_not_load(signed_in, look, fetcher, why, message):
    fetcher.problem = why
    r = await signed_in.get(look, params=AVATAR)
    assert (code_of(r), r.json()["detail"]["message"]) == ((409, "not_loaded"), message)


async def test_only_what_is_in_the_answer(signed_in, look, fetcher):
    for elsewhere in (path({"name": "name"}), path({"name": "x"}), path(), path({"name": "users"})):
        assert code_of(await signed_in.get(look, params=elsewhere)) == (409, "not_loaded")
    for odd in ({"path": "x"}, {"path": '{"a": 1}'}, {}, {"path": '["https://evil.example/a.jpg"]'}):
        assert (await signed_in.get(look, params=odd)).status_code == 422
    assert (await signed_in.get(f"/api/fetches/{uuid4()}/picture", params=AVATAR)).status_code == 404
    assert fetcher.asked == []


async def test_a_picture_of_a_saved_value(signed_in, area, fetcher, db):
    at = f"/api/areas/{area}/picture"
    await db.execute(update(Area).values(show_as="text", address=None, text=PICTURE))
    await db.commit()
    assert (await signed_in.get(at)).content == b"JPEG"
    assert fetcher.asked == [PICTURE]
    await db.execute(update(Area).values(text="Paris"))
    await db.commit()
    assert code_of(await signed_in.get(at)) == (409, "not_loaded")
    assert (await signed_in.get(f"/api/areas/{uuid4()}/picture")).status_code == 404


async def test_only_when_signed_in(client, signed_in, area, look, other_client, fetcher):
    for address in (f"/api/media/{area}", look, f"/api/areas/{area}/picture"):
        assert (await other_client.get(address, params=AVATAR)).status_code == 401
    assert (await other_client.post(f"/api/media/{area}/try")).status_code == 401
    assert fetcher.asked == []


@pytest.mark.parametrize(
    "written",
    [
        '{"10": "x", "2": 1249.50, "__proto__": true, "a": [{"id": 1}, []], "price": "79,90 €", "e": null}',
        "[]",
        '"5 €"',
        "1e3",
    ],
)
def test_there_and_back(written):
    value = parse(Raw(written.encode()), [])
    back = from_screen(json.loads(json.dumps(for_screen(value))))
    assert for_screen(back) == for_screen(value)
