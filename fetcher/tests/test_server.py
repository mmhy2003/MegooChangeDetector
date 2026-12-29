import base64
import gzip
import json
import socket

import pytest
from conftest import OTHER, OWN, SITE

import server as helper

KEY = {"headers": [["X-Key", "SECRET-1"]], "params": [["key", "SECRET-2"]]}
JSON = {"json": {"a": 1}}


async def test_get(fetch, api):
    await api.answers(JSON)
    answer = await fetch(f"{api.url}?page=2&page=3", **KEY)
    assert (answer["status"], answer["type"], answer["challenge"]) == (200, "application/json", False)
    assert json.loads(answer["body"]) == {"a": 1}
    (asked,) = await api.asked()
    assert asked["query"] == [["page", "2"], ["page", "3"], ["key", "SECRET-2"]]
    headers = asked["headers"]
    assert (headers["x-key"], headers["accept"]) == ("SECRET-1", "application/json")
    assert (headers["user-agent"], asked["body"]) == ("Change Detector", "")
    assert "content-type" not in headers


async def test_post(fetch, api):
    await api.answers(JSON)
    await fetch(api.url, method="POST", body='{"q": "ü"}')
    (asked,) = await api.asked()
    assert (asked["method"], asked["body"]) == ("POST", '{"q": "ü"}')
    assert asked["headers"]["content-type"] == "application/json"


async def test_own_headers_come_first(fetch, api):
    await api.answers(JSON)
    own = [["ACCEPT", "a/b"], ["user-agent", "Me"], ["content-TYPE", "text/plain"]]
    await fetch(api.url, method="POST", body="x", headers=own)
    headers = (await api.asked())[0]["headers"]
    assert (headers["accept"], headers["user-agent"], headers["content-type"]) == ("a/b", "Me", "text/plain")


async def test_an_address_is_sent_as_it_is(fetch, api):
    """Some APIs sign their addresses."""
    await api.answers(JSON)
    await fetch(f"{api.url}?a=x%2Fy+z&b=%C3%BC")
    assert (await api.asked())[0]["query"] == [["a", "x/y z"], ["b", "ü"]]


async def test_a_status_is_passed_on(fetch, api):
    await api.answers({"json": {"message": "no key"}, "status": 401})
    answer = await fetch(api.url)
    assert (answer["status"], json.loads(answer["body"])) == (401, {"message": "no key"})


def ip(name):
    return socket.gethostbyname(name)


REFUSED = [
    "http://db:8000/api-of/{}",
    "http://api:8000/api-of/{}",
    "http://DB.:8000/api-of/{}",
    "http://{own}:8000/api-of/{}",
    "http://[::ffff:{own}]:8000/api-of/{}",
    "http://localhost:{port}/health",
    "http://127.0.0.1:{port}/health",
    "http://127.9.9.9:{port}/health",
    "http://[::1]:{port}/health",
    "http://[::ffff:127.0.0.1]:{port}/health",
    "http://0.0.0.0:{port}/health",
    "http://[::]:{port}/health",
    "http://{me}:{port}/health",
    "http://169.254.169.254/latest",
    "http://[fe80::1]/",
]


def filled(address, server, name):
    port = server.address.split(":")[-1]
    return address.replace("{}", name).format(own=ip("db"), me=ip(socket.gethostname()), port=port)


@pytest.mark.parametrize("address", REFUSED)
async def test_refuses_the_apps_own_addresses(server, fetch, api, make_api, address):
    own = make_api(OWN)
    await own.answers(JSON)
    address = filled(address, server, own.name)
    assert (await fetch(address, **KEY))["error"] == "own_address"
    await api.redirects_to(address)
    assert (await fetch(api.url, **KEY))["error"] == "own_address"
    assert await own.asked() == []


@pytest.mark.parametrize("host", ["2130706433", "127.1", "0x7f000001", "017700000001"])
async def test_odd_ways_to_write_an_address(server, fetch, host):
    answer = await fetch(f"http://{host}:{server.address.split(':')[-1]}/health")
    assert answer["error"] in ("own_address", "no_answer")


async def test_connects_to_what_was_checked(api, make_api, monkeypatch):
    """The name leads somewhere else a moment later."""
    own = make_api(OWN)
    own.name = api.name
    await api.answers(JSON)
    addresses = [ip("testsite"), ip("db"), ip("db"), ip("db")]
    real = helper.look_up

    async def look_up(host):
        return [addresses.pop(0)] if host == "changing.example" else await real(host)

    monkeypatch.setattr(helper, "look_up", look_up)
    question = helper.Question(f"http://changing.example:8000/api-of/{api.name}", "GET", [], [], None)
    assert (await helper.Helper().fetch(question))["status"] == 200
    assert (len(await api.asked()), await own.asked()) == (1, [])


def test_what_may_be_reached():
    for address in ("192.168.1.5", "10.0.0.7", "172.20.0.3", "fd00::5", "8.8.8.8", "2606:4700::1"):
        assert not helper.is_forbidden(address)
    # The last three are where some rented servers keep their secrets.
    for address in ("224.0.0.1", "255.255.255.255", "ff02::1", "::ffff:169.254.169.254", "64:ff9b::7f00:1", "fe80::1%eth0", "100.100.100.200", "192.0.0.192", "fd00:ec2::254"):
        assert helper.is_forbidden(address)


@pytest.mark.parametrize(
    ("status", "method", "body"),
    [(301, "GET", ""), (302, "GET", ""), (303, "GET", ""), (307, "POST", "text"), (308, "POST", "text")],
)
async def test_a_redirect_within_the_site(fetch, api, make_api, status, method, body):
    end = make_api()
    await end.answers(JSON)
    await api.redirects_to(f"/api-of/{end.name}?page=2", status)
    assert (await fetch(api.url, method="POST", body="text", **KEY))["status"] == 200
    (asked,) = await end.asked()
    assert (asked["method"], asked["body"]) == (method, body)
    assert asked["headers"]["x-key"] == "SECRET-1"
    assert asked["query"] == [["page", "2"], ["key", "SECRET-2"]]
    assert ("content-type" in asked["headers"]) == bool(body)


async def test_a_parameter_that_is_there_already_is_not_added_again(fetch, api, make_api):
    end = make_api()
    await end.answers(JSON)
    await api.redirects_to(f"{end.url}?key=SECRET-2")
    await fetch(api.url, **KEY)
    assert (await end.asked())[0]["query"] == [["key", "SECRET-2"]]


@pytest.mark.parametrize("status", [302, 307])
async def test_a_redirect_to_another_site(fetch, api, make_api, status):
    there, back = make_api(OTHER), make_api()
    await api.redirects_to(f"{there.url}?page=2&key=SECRET-2&again=SECRET-1", status)
    await there.redirects_to(back.url, status)
    await back.answers(JSON)
    assert (await fetch(api.url, method="POST", body="SECRET-3", **KEY))["status"] == 200
    for asked in (*await there.asked(), *await back.asked()):
        assert "SECRET" not in json.dumps(asked)
        assert asked["headers"]["user-agent"] == "Change Detector"
    assert (await there.asked())[0]["query"] == [["page", "2"]]


async def test_too_many_redirects(fetch, api):
    await api.redirects_to(api.url)
    assert await fetch(api.url) == {"error": "not_accepted", "detail": "302"}
    assert len(await api.asked()) == 6  # and five more


@pytest.mark.parametrize("headers", [{}, {"Location": "ftp://a.example/"}, {"Location": "http://["}])
async def test_a_redirect_to_nowhere(fetch, api, headers):
    await api.answers({"status": 302, "text": "", "headers": headers})
    assert (await fetch(api.url))["error"] == "not_accepted"


async def test_too_large(fetch, api):
    await api.answers({"text": "x" * 2_000_000}, {"text": "x" * 2_000_001})
    assert len((await fetch(api.url))["body"]) == 2_000_000
    assert (await fetch(api.url))["error"] == "too_large"


async def test_a_small_answer_that_unpacks_to_a_large_one(server, fetch, api):
    packed = base64.b64encode(gzip.compress(bytes(100_000_000))).decode()
    await api.answers({"base64": packed, "headers": {"Content-Encoding": "gzip"}})
    assert (await fetch(api.url))["error"] == "too_large"
    assert server.most_memory < 200


async def test_a_packed_answer(fetch, api):
    packed = base64.b64encode(gzip.compress(b'{"a": 1}')).decode()
    await api.answers({"base64": packed, "headers": {"Content-Encoding": "gzip"}})
    assert (await fetch(api.url))["body"] == b'{"a": 1}'


@pytest.mark.parametrize("step", [{"json": 1, "delay": 5}, {"text": "x" * 50, "drip": 0.2}])
async def test_too_slow(fetch, api, step):
    await api.answers(step)
    assert (await fetch(api.url))["error"] == "too_slow"


@pytest.mark.parametrize("url", ["http://testsite:1/", "http://nowhere.testsite/", "http://testsite:8443/"])
async def test_no_answer(fetch, url):
    assert (await fetch(url))["error"] == "no_answer"


async def test_a_certificate_that_is_not_valid(fetch):
    assert await fetch("https://testsite:8443/") == {"error": "no_answer", "detail": "certificate"}


async def test_an_answer_that_is_cut_off(fetch, api):
    await api.answers({"text": '{"a": 1', "headers": {"Content-Length": "500"}})
    assert (await fetch(api.url))["error"] in ("no_answer", "too_slow")


async def test_cloudflare(fetch, api):
    await api.answers({"text": "", "status": 403, "headers": {"cf-mitigated": "challenge"}})
    assert (await fetch(api.url))["challenge"] is True


async def test_no_cookies_are_kept(fetch, api):
    await api.answers({"json": 1, "headers": {"Set-Cookie": "a=b"}})
    await fetch(api.url)
    await fetch(api.url)
    assert "cookie" not in (await api.asked())[1]["headers"]


async def test_not_a_question(server, http):
    for body in (b"x", b"[]", b'{"url": "http://a.example"}'):
        async with http.post(f"{server.address}/fetch", data=body) as r:
            assert r.status == 400


async def test_says_nothing_about_requests(server, fetch, api):
    await api.answers({"text": "SECRET-ANSWER", "status": 500})
    odd = {"headers": [["X-Key", "SECRET-1\r\nX: y"]], "params": [["key", "SECRET-2"]], "body": "SECRET-3"}
    for url in (api.url, "http://testsite:1/SECRET", f"{OWN}/SECRET", "http://[SECRET", "SECRET", "https://testsite:8443/SECRET"):
        await fetch(url, **KEY)
        await fetch(url, method="POST", **odd)
    assert not any(word in server.output for word in ("SECRET", "testsite", SITE, "db"))


async def test_many_at_once(fetch, api):
    import asyncio

    await api.answers({"json": 1, "delay": 0.5})
    assert [a["status"] for a in await asyncio.gather(*(fetch(api.url) for _ in range(8)))] == [200] * 8
