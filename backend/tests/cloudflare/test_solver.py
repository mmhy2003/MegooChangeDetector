"""How FlareSolverr's answers are understood. With a pretend one; the real one is in tests/solver."""

import asyncio
import json
import logging

import pytest

from app.cloudflare.solver import NotSolved, Solver, cookies_for, cookies_from, make_solver
from app.config import get_settings
from tests.alerts.pretend import PretendService

COOKIE = {"name": "cf_clearance", "value": "secret-clearance", "domain": ".x.com", "path": "/", "expiry": 99}
SOLVED = {"url": "https://x.com/", "response": "<p>Hi</p>", "cookies": [COOKIE], "userAgent": "A"}
OK = {"status": "ok", "message": "", "solution": SOLVED}
NOT_STARTED = {"status": "error", "message": "Error: session not created: cannot connect to chrome"}
RELOADING = {
    "status": "error",
    "message": "Error: Error solving the challenge. Message: no such element: Unable to locate element: "
    '{"method":"tag name","selector":"html"}',
}


def error(message):
    return {"status": "error", "message": f"Error: Error solving the challenge. {message}"}


@pytest.fixture
def flaresolverr():
    """Gives the answers of the test, one after the other."""
    answers, services = [], []

    def answer(request):
        status, body = 200, b'{"status": "ok"}'
        if request.method == "POST":
            found = answers.pop(0)
            status, body = (500 if found["status"] == "error" else 200), json.dumps(found).encode()
        return status, {"Content-Type": "application/json"}, body

    service = PretendService(answer)
    services.append(service)
    service.answers = answers
    yield service
    service.stop()


@pytest.fixture
def solver(flaresolverr):
    return Solver(flaresolverr.address)


def asked(flaresolverr):
    return [r.json for r in flaresolverr.requests if r.method == "POST"]


async def test_gives_back_the_page_and_its_cookies(solver, flaresolverr):
    flaresolverr.answers.append(OK)
    solved = await solver.solve("https://x.com/")
    assert (solved.url, solved.html) == ("https://x.com/", "<p>Hi</p>")
    assert solved.cookies == [
        {
            "name": "cf_clearance",
            "value": "secret-clearance",
            "domain": ".x.com",
            "path": "/",
            "expires": 99,
            "httpOnly": False,
            "secure": False,
            "sameSite": "Lax",
        }
    ]
    (request,) = asked(flaresolverr)
    assert (request["cmd"], request["url"]) == ("request.get", "https://x.com/")
    assert request["maxTimeout"] == 60_000


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        (error("Timeout after 60.0 seconds."), "blocked"),
        (error("Cloudflare has blocked this request. Probably your IP is banned for this site."), "blocked"),
        (error("Message: unknown error: net::ERR_CONNECTION_REFUSED"), "failed"),
        ({"status": "ok"}, "failed"),
        ({"status": "ok", "solution": {}}, "failed"),
    ],
)
async def test_what_went_wrong(solver, flaresolverr, answer, reason):
    flaresolverr.answers.append(answer)
    with pytest.raises(NotSolved) as caught:
        await solver.solve("https://x.com/")
    assert caught.value.reason == reason


async def test_off_asks_nobody(flaresolverr):
    """Some providers answer unknown names with an address of their own, which mustn't get any cookies."""
    solver = Solver(flaresolverr.address, on=False)
    with pytest.raises(NotSolved) as caught:
        await solver.solve("https://x.com/", [{"name": "sid", "value": "secret-session"}])
    assert (caught.value.reason, await solver.state()) == ("off", "off")
    assert flaresolverr.requests == []


@pytest.mark.parametrize("address", ["http://no-such-host.invalid:8191", "http://127.0.0.1:9"])
async def test_on_but_not_there(address):
    solver = Solver(address)
    with pytest.raises(NotSolved) as caught:
        await solver.solve("https://x.com/")
    assert (caught.value.reason, await solver.state()) == ("failed", "not_answering")


@pytest.mark.parametrize(
    ("profiles", "on"),
    [("", False), ("cloudflare", True), ("other,cloudflare", True), ("cloudflared", False)],
)
def test_the_setting_decides(monkeypatch, profiles, on):
    settings = get_settings().model_copy(update={"compose_profiles": profiles})
    monkeypatch.setattr("app.cloudflare.solver.get_settings", lambda: settings)
    assert make_solver().on is on


@pytest.mark.parametrize("stumbled", [NOT_STARTED, RELOADING])
async def test_tries_again_once_when_it_stumbled_itself(solver, flaresolverr, stumbled):
    flaresolverr.answers += [stumbled, OK]
    assert (await solver.solve("https://x.com/")).html == "<p>Hi</p>"
    flaresolverr.answers += [stumbled, stumbled, OK]
    with pytest.raises(NotSolved) as caught:
        await solver.solve("https://x.com/")
    assert caught.value.reason == "failed"
    assert flaresolverr.answers == [OK]


async def test_one_at_a_time_and_not_for_ever(solver, flaresolverr, monkeypatch):
    monkeypatch.setattr("app.cloudflare.solver.WAIT", 0.3)
    at_once, most = 0, 0
    ask = solver._ask

    async def slow(*args):
        nonlocal at_once, most
        at_once += 1
        most = max(most, at_once)
        await asyncio.sleep(0.2)
        at_once -= 1
        return await ask(*args)

    monkeypatch.setattr(solver, "_ask", slow)
    flaresolverr.answers += [OK] * 4
    done = await asyncio.gather(*(solver.solve("https://x.com/") for _ in range(4)), return_exceptions=True)
    assert most == 1
    assert [type(d).__name__ for d in done] == ["Solved", "Solved", "NotSolved", "NotSolved"]
    assert {d.reason for d in done if isinstance(d, NotSolved)} == {"busy"}


def test_sends_only_the_cookies_of_this_site():
    cookies = [
        {"name": name, "value": "v", "domain": domain, "path": "/", "secure": True, "httpOnly": True}
        for name, domain in [
            ("mine", ".shop.com"),
            ("sub", "www.shop.com"),
            ("other", "bank.com"),
            ("lookalike", "notshop.com"),
            ("sibling", "api.shop.com"),
        ]
    ]
    sent = {c["name"]: c for c in cookies_for(cookies, "https://www.shop.com/orders")}
    assert set(sent) == {"mine", "sub"}
    assert sent["mine"]["domain"] == ".shop.com"
    # Always with the domain. FlareSolverr sets them on whatever page it has landed on, which can be another
    # site's sign-in page, and without a domain they'd go there.
    assert sent["sub"]["domain"] == "www.shop.com"
    assert sent["sub"]["httpOnly"] is True


async def test_nothing_secret_is_logged(solver, flaresolverr, caplog):
    caplog.set_level(logging.DEBUG)
    flaresolverr.answers += [OK, error("https://x.com/my-order?token=secret-address Timeout after 60")]
    await solver.solve("https://x.com/my-order", [{"name": "sid", "value": "secret-session"}])
    with pytest.raises(NotSolved) as caught:
        await solver.solve("https://x.com/my-order")
    assert "secret" not in caplog.text + repr(caught.value)


def cookie(name, domain, value="v"):
    return {"name": name, "value": value, "domain": domain, "path": "/"}


def test_takes_back_only_the_cookies_of_this_site():
    """And one that was for this host only still is, although FlareSolverr's browser adds a dot."""
    before = [cookie("host", "shop.com"), cookie("wide", ".shop.com")]
    after = [
        cookie("host", ".shop.com", "new"),
        cookie("wide", ".shop.com", "new"),
        cookie("sid", "sign-in.example"),
        cookie("lookalike", "notshop.com"),
        cookie("added", "shop.com"),
    ]
    back = {c["name"]: c["domain"] for c in cookies_from(after, "https://shop.com/orders", before)}
    assert back == {"host": "shop.com", "wide": ".shop.com", "added": "shop.com"}


async def test_landing_on_another_site_is_a_no(solver, flaresolverr):
    """Its browser refuses to set the cookies there."""
    flaresolverr.answers.append(error("Message: invalid cookie domain"))
    with pytest.raises(NotSolved) as caught:
        await solver.solve("https://x.com/", [cookie("sid", "x.com")])
    assert caught.value.reason == "blocked"


async def test_after_hanging_it_gets_a_rest(solver, flaresolverr, monkeypatch):
    """Or every check of a challenged site would keep others waiting for a minute and a half."""
    now, asked = [1000.0], []
    monkeypatch.setattr("app.cloudflare.solver.time.monotonic", lambda: now[0])
    ask = solver._post

    async def hangs(request):
        asked.append(request)
        raise TimeoutError

    monkeypatch.setattr(solver, "_post", hangs)
    for _ in range(3):
        with pytest.raises(NotSolved) as caught:
            await solver.solve("https://x.com/")
        assert caught.value.reason == "failed"
    assert len(asked) == 1
    now[0] += 301
    monkeypatch.setattr(solver, "_post", ask)
    flaresolverr.answers.append(OK)
    await solver.solve("https://x.com/")


def test_nothing_secret_when_printed():
    from app.cloudflare.solver import IDENTITY
    from app.pages.loading import Pass

    assert "secret" not in repr(Pass(IDENTITY, [cookie("a", "x.com", "secret")], "secret", "secret"))
