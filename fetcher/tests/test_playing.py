import asyncio
import gzip
import json
from contextlib import asynccontextmanager

import pytest
from conftest import OTHER, OWN

DATA = bytes(range(256)) * 400  # 100 KB
HEADERS = {"set-cookie": "a=b", "cross-origin-resource-policy": "same-origin", "content-disposition": "attachment"}


@pytest.fixture
def play(server, http):
    @asynccontextmanager
    async def play(url, range=None, ending=""):
        question = {"url": url, "range": range, "ending": ending}
        async with http.post(f"{server.address}/play", json=question) as response:
            yield response

    return play


async def error_of(playing):
    async with playing as response:
        assert response.status == 502
        return await response.json()


async def test_all_of_it(play, media):
    await media.has(DATA, type="video/mp4", headers=json.dumps(HEADERS))
    async with play(media.url) as response:
        assert (response.status, await response.read()) == (200, DATA)
        assert response.headers["Content-Type"] == "video/mp4"
        assert response.headers["Content-Length"] == str(len(DATA))
        assert response.headers["Accept-Ranges"] == "bytes"
        assert not {name.lower() for name in response.headers} & HEADERS.keys()
    (asked,) = await media.asked()
    assert "range" not in asked["headers"]


async def test_a_part(play, media):
    await media.has(DATA, type="audio/wav")
    async with play(media.url, range="bytes=1000-") as response:
        assert (response.status, await response.read()) == (206, DATA[1000:])
        assert response.headers["Content-Range"] == f"bytes 1000-{len(DATA) - 1}/{len(DATA)}"


async def test_a_part_after_a_redirect_to_another_site(play, media, make_media):
    there = make_media(OTHER)
    await there.has(DATA, type="video/mp4")
    await media.has(status=302, headers=json.dumps({"location": there.url}))
    async with play(media.url, range="bytes=5-") as response:
        assert (response.status, await response.read()) == (206, DATA[5:])


async def test_a_site_that_compresses_anyway(play, media):
    """What comes out is longer than what the site says."""
    squeezed = {"type": "video/mp4", "jumps": False, "headers": json.dumps({"content-encoding": "gzip"})}
    await media.has(gzip.compress(DATA), **squeezed)
    async with play(media.url, range="bytes=0-") as response:
        assert (response.status, await response.read()) == (200, DATA)
        assert "Content-Length" not in response.headers
    await media.has(gzip.compress(DATA), **squeezed | {"jumps": True})  # nobody can unpack a part
    assert await error_of(play(media.url, range="bytes=5-")) == {"error": "not_media", "detail": ""}


async def test_a_site_that_gives_no_parts(play, media):
    await media.has(DATA, type="video/mp4", jumps=False)
    async with play(media.url, range="bytes=1000-") as response:
        assert (response.status, len(await response.read())) == (200, len(DATA))


@pytest.mark.parametrize(
    ("type", "ending", "given"),
    [
        ("application/octet-stream", "mp4", "video/mp4"),
        ("binary/octet-stream", "webm", "video/webm"),
        (None, "mp3", "audio/mpeg"),
        ("VIDEO/WebM; codecs=vp9", "", "video/webm"),
        ("application/ogg", "", "application/ogg"),
        ("application/octet-stream", "", None),
        ("text/html", "mp4", None),
        ("image/svg+xml", "mp4", None),
        ("application/javascript", "mp4", None),
        ("audio/x-mpegurl", "", None),  # a list of other addresses
    ],
)
async def test_only_video_and_sound(play, media, type, ending, given):
    await media.has(DATA, **({"type": type} if type else {}))
    if given is None:
        assert (await error_of(play(media.url, ending=ending)))["error"] == "not_media"
        return
    async with play(media.url, ending=ending) as response:
        assert (response.status, response.headers["Content-Type"]) == (200, given)


async def test_a_very_long_one(server, play, media):
    await media.has(DATA, type="video/mp4", size=200_000_000)
    async with play(media.url) as response:
        size = 0
        async for piece in response.content.iter_chunked(1_000_000):
            size += len(piece)
    assert size == 200_000_000
    assert server.most_memory < 200


async def until(what, seconds=5):
    for _ in range(seconds * 10):
        if await what():
            return True
        await asyncio.sleep(0.1)
    return False


async def test_leaving_in_the_middle(play, media):
    await media.has(DATA, type="video/mp4", size=500_000_000, drip=0.01)
    async with play(media.url) as response:
        await response.content.readexactly(100_000)
        response.close()

    async def ended():
        return (await media.asked())[0]["ended"]

    assert await until(ended)


async def test_a_site_that_stops_sending(play, media):
    await media.has(DATA, type="video/mp4", size=1_000_000, stops_after=200_000)
    async with asyncio.timeout(5):
        async with play(media.url) as response:
            with pytest.raises(Exception):
                await response.read()


async def test_a_reader_who_stops_reading(server, media):
    await media.has(DATA, type="video/mp4", size=500_000_000)
    host, port = server.address.removeprefix("http://").split(":")
    reader, writer = await asyncio.open_connection(host, int(port), limit=1000)
    body = json.dumps({"url": media.url, "range": None, "ending": ""})
    writer.write(f"POST /play HTTP/1.1\r\nHost: x\r\nContent-Length: {len(body)}\r\n\r\n{body}".encode())
    await reader.readexactly(100)

    async def ended():
        return (await media.asked())[0]["ended"]

    assert await until(ended, 10)
    writer.close()


async def test_failures(play, media, make_media):
    await media.has(DATA, type="video/mp4", status=403)
    assert await error_of(play(media.url)) == {"error": "not_accepted", "detail": "403"}
    own = make_media(OWN)
    await own.has(DATA, type="video/mp4")
    assert (await error_of(play(own.url)))["error"] == "own_address"
    await media.has(status=302, headers=json.dumps({"location": own.url}))
    assert (await error_of(play(media.url)))["error"] == "own_address"
    assert await own.asked() == []
    await media.has(DATA, type="video/mp4", delay=5)
    assert (await error_of(play(media.url)))["error"] == "too_slow"


async def test_says_nothing(server, play, media):
    await media.has(b"SECRET", type="video/mp4", status=500)
    for url in (f"{media.url}/SECRET", "http://testsite:1/SECRET", "SECRET", "http://[SECRET"):
        await error_of(play(url))
    assert "SECRET" not in server.output and "testsite" not in server.output
