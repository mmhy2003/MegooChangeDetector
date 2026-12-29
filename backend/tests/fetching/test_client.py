import asyncio
import base64
import io
import json

import aiohttp
import pytest
from aiohttp import web
from PIL import Image

from app.checks.problems import explain
from app.fetching.client import ApiError, Fetcher, Raw
from app.fetching.request import ApiRequest

REQUEST = ApiRequest(
    "https://a.example/x", "POST", "text", [("X-Key", "SECRET-KEY")], [("k", "SECRET-PARAM")]
)


@pytest.fixture
async def helper():
    """Plays the helper: gives one answer, and remembers what it was asked."""

    class Helper:
        answer: object = None
        asked: dict | None = None

    helper = Helper()

    async def fetch(request):
        helper.asked = await request.json()
        if isinstance(helper.answer, str):
            return web.Response(text=helper.answer)
        return web.json_response(helper.answer)

    app = web.Application()
    app.router.add_post("/fetch", fetch)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    helper.address = f"http://127.0.0.1:{runner.addresses[0][1]}"
    yield helper
    await runner.cleanup()


def answers(status=200, body=b"{}", type="application/json", **more):
    encoded = base64.b64encode(body).decode()
    return {"status": status, "type": type, "charset": None, "challenge": False, "body": encoded} | more


async def problem(helper, answer):
    helper.answer = answer
    with pytest.raises(ApiError) as error:
        await Fetcher(helper.address).fetch(REQUEST)
    return error.value


async def test_a_good_answer(helper):
    helper.answer = answers(body=b'{"a": 1}', charset="latin-1")
    raw = await Fetcher(helper.address).fetch(REQUEST)
    assert (raw.body, raw.charset) == (b'{"a": 1}', "latin-1")
    assert helper.asked == {
        "url": "https://a.example/x",
        "method": "POST",
        "headers": [["X-Key", "SECRET-KEY"]],
        "params": [["k", "SECRET-PARAM"]],
        "body": "text",
    }


@pytest.mark.parametrize("charset", [None, "utf-8", "no-such-thing", "hex", "undefined"])
def test_any_charset(charset):
    assert Raw(b'\xef\xbb\xbf[1, "\xc3\xbc"]', charset).text == '[1, "ü"]'


async def test_a_get_has_no_body(helper):
    helper.answer = answers()
    await Fetcher(helper.address).fetch(ApiRequest("https://a.example/x", "GET", "", [], []))
    assert helper.asked["body"] is None


@pytest.mark.parametrize(
    ("status", "code", "title"),
    [
        (401, "api_refused", "The API refuses the request (401)"),
        (403, "api_refused", "The API refuses the request (403)"),
        (429, "api_too_often", "The API gets too many requests"),
        (404, "api_not_there", "There's nothing at this address"),
        (410, "api_not_there", "There's nothing at this address"),
        (400, "api_not_accepted", "The API doesn't accept the request (400)"),
        (422, "api_not_accepted", "The API doesn't accept the request (422)"),
        (304, "api_not_accepted", "The API doesn't accept the request (304)"),
        (503, "site_error", "The site has a problem (503)"),
    ],
)
async def test_a_status(helper, status, code, title):
    error = await problem(helper, answers(status, b"No key was sent" + b"!" * 600))
    assert (error.code, explain(error.code, error.detail).title) == (code, title)
    assert error.said == "No key was sent" + "!" * 600
    assert not error.is_page


async def test_a_web_page(helper):
    error = await problem(helper, answers(404, b"<h1>Nothing</h1>", "text/html"))
    assert error.is_page


@pytest.mark.parametrize(
    ("code", "detail", "ours"),
    [
        ("own_address", "", "own_address"),
        ("no_answer", "certificate", "no_answer"),
        ("too_slow", "", "api_too_slow"),
        ("too_large", "", "answer_too_large"),
        ("not_accepted", "302", "api_not_accepted"),
        ("something", "", "fetcher_down"),
    ],
)
async def test_what_the_helper_says(helper, code, detail, ours):
    error = await problem(helper, {"error": code, "detail": detail})
    assert (error.code, error.detail) == (ours, detail)


async def test_a_certificate():
    assert explain("no_answer", "certificate").advice.startswith("Its certificate isn't valid.")
    assert "certificate" not in explain("no_answer", "ERR_CONNECTION_REFUSED").advice


async def test_cloudflare(helper):
    assert (await problem(helper, answers(403, challenge=True))).code == "api_cloudflare"


@pytest.mark.parametrize(
    "answer", ["nonsense", [], {}, {"status": 200}, {"status": 200, "body": "%", "type": "x"}]
)
async def test_an_answer_that_makes_no_sense(helper, answer):
    assert (await problem(helper, answer)).code == "fetcher_down"


async def test_a_helper_that_is_not_there(monkeypatch):
    with pytest.raises(ApiError) as error:
        await Fetcher("http://127.0.0.1:1").fetch(REQUEST)
    assert error.value.code == "fetcher_down"
    assert "SECRET" not in repr(error.value)


async def test_a_helper_that_hangs(helper, monkeypatch):
    monkeypatch.setattr("app.fetching.client.LIMIT", aiohttp.ClientTimeout(total=0.2))

    async def hang(reader, writer):
        await asyncio.sleep(5)

    server = await asyncio.start_server(hang, "127.0.0.1", 0)
    address = f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}"
    with pytest.raises(ApiError) as error:
        await Fetcher(address).fetch(REQUEST)
    server.close()
    assert error.value.code == "fetcher_down"
    assert json.dumps(str(error.value)).count("SECRET") == 0


# Media


@pytest.fixture
async def media_helper():
    """Plays the two other parts of the helper."""

    class Helper:
        picture: object = None
        play: tuple = (200, {}, b"")
        asked: dict | None = None
        ended = False

    helper = Helper()

    async def picture(request):
        helper.asked = await request.json()
        return web.json_response(helper.picture)

    async def play(request):
        helper.asked = await request.json()
        status, headers, body = helper.play
        if status == 502:
            return web.json_response(body, status=502)
        response = web.StreamResponse(status=status, headers=headers)
        await response.prepare(request)
        try:
            for _ in range(1000 if body is None else 1):
                await response.write(body or bytes(65_536))
        finally:
            helper.ended = True
        return response

    app = web.Application()
    app.router.add_post("/picture", picture)
    app.router.add_post("/play", play)
    runner = web.AppRunner(app, handler_cancellation=True)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    helper.fetcher = Fetcher(f"http://127.0.0.1:{runner.addresses[0][1]}")
    yield helper
    await runner.cleanup()


def jpeg(size=(30, 20)):
    out = io.BytesIO()
    Image.new("RGB", size, "red").save(out, "JPEG")
    return out.getvalue()


async def test_a_picture(media_helper):
    media_helper.picture = {"jpeg": base64.b64encode(jpeg()).decode(), "width": 30, "height": 20}
    shot = await media_helper.fetcher.picture("https://a.example/a.png")
    assert (shot.image, shot.size, shot.trouble) == (jpeg(), (30, 20), None)
    assert media_helper.asked == {"url": "https://a.example/a.png"}


@pytest.mark.parametrize(
    ("answer", "why"),
    [
        ({"error": "not_accepted", "detail": "403"}, "not_accepted"),
        ({"error": "not_a_picture", "detail": ""}, "not_a_picture"),
        ({"jpeg": base64.b64encode(jpeg()).decode(), "width": 31, "height": 20}, "not_a_picture"),
        ({"jpeg": base64.b64encode(jpeg((1700, 20))).decode(), "width": 1700, "height": 20}, "not_a_picture"),
        ({"jpeg": base64.b64encode(b"GIF89a").decode(), "width": 1, "height": 1}, "not_a_picture"),
        ({}, "fetcher_down"),
        ([], "fetcher_down"),
    ],
)
async def test_a_picture_that_does_not_load(media_helper, answer, why):
    media_helper.picture = answer
    with pytest.raises(ApiError) as error:
        await media_helper.fetcher.picture("https://a.example/SECRET.png")
    assert (error.value.code, error.value.detail) == ("not_loaded", why)
    assert "SECRET" not in repr(error.value)


async def test_playing(media_helper):
    media_helper.play = (206, {"Content-Type": "video/mp4", "Content-Range": "bytes 1-3/4"}, b"abc")
    async with media_helper.fetcher.play("https://a.example/a.mp4", "bytes=1-") as playing:
        assert playing.status == 206
        assert playing.headers == {"Content-Type": "video/mp4", "Content-Range": "bytes 1-3/4"}
        assert b"".join([piece async for piece in playing.pieces]) == b"abc"
    assert media_helper.asked == {"url": "https://a.example/a.mp4", "range": "bytes=1-", "ending": "mp4"}


async def test_leaving_ends_it(media_helper):
    media_helper.play = (200, {"Content-Type": "video/mp4"}, None)
    async with media_helper.fetcher.play("https://a.example/a", None) as playing:
        assert len(await anext(playing.pieces)) > 0
    for _ in range(50):
        if media_helper.ended:
            break
        await asyncio.sleep(0.05)
    assert media_helper.ended


async def test_what_can_not_be_played(media_helper):
    media_helper.play = (502, {}, {"error": "not_media", "detail": ""})
    for fetcher in (media_helper.fetcher, Fetcher("http://127.0.0.1:1")):
        with pytest.raises(ApiError) as error:
            async with fetcher.play("https://a.example/SECRET.mp4", None):
                pass
        assert error.value.code == "not_playable"
        assert "SECRET" not in repr(error.value)
