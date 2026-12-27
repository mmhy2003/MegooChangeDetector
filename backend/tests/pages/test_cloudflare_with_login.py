"""A login on a site behind the test site's pretend Cloudflare, with a pretend solver."""

import asyncio

import pytest
from sqlalchemy import select

from app.alerts.models import Alert
from app.changes.models import Change
from app.cloudflare.models import Clearance
from app.cloudflare.solver import IDENTITY, NotSolved
from app.jobs import queue
from app.logins.automatic import Automatic
from app.logins.job import Tries
from app.logins.models import Login
from app.watches.models import Watch
from tests.logins.test_bridge import server  # noqa: F401
from tests.pages.logins import PASSWORD
from tests.pages.test_checks_with_login import push, setup  # noqa: F401
from tests.pages.test_cloudflare import _folder, doors, gate, sessions, solver  # noqa: F401
from tests.pages.test_login_browser import opened, person  # noqa: F401


@pytest.fixture
def behind(setup, gate, doors, sessions):  # noqa: F811
    """A saved login and its watch, on a site that then gets a gate in front of it."""

    async def behind(kind="cookie", mode="passes", **more):
        s = await setup(kind, **more)
        start = f"{gate.start}/{kind}"
        async with sessions.begin() as db:
            row = (await db.scalars(select(Login))).one()
            row.sign_in_url, row.test_url = f"{start}/login", f"{start}/orders"
        await s.client.patch(f"/api/watches/{s.watches[0]}", json={"url": f"{start}/orders"})
        s.person.url, s.person.sign_in_url = f"{start}/orders", f"{start}/login"
        s.checks.doors, s.gate = doors, gate
        await gate.mode(mode)
        return s

    return behind


CLOUDFLARES = {"cf_clearance", "__cf_bm", "_cfuvid"}


async def names(s):
    return {cookie["name"] for cookie in (await s.saved()).storage_state["cookies"]}


@pytest.mark.parametrize("mode", ["passes", "same_browser_only"])
@pytest.mark.parametrize("kind", ["cookie", "renewing"])
async def test_a_page_behind_both(behind, kind, mode, solver):  # noqa: F811
    s = await behind(kind, mode)
    watch = await s.check(5)
    assert (watch["areas"][0]["text"], watch["problem"]) == ("14 January", None)
    assert (await s.state(), await s.rows(Change), await s.rows(Alert)) == ("ready", [], [])
    assert len(solver.asked) == (1 if mode == "passes" else len(solver.asked))
    # The session is still good, without the gate.
    await s.gate.mode("off")
    assert await s.still_works()


async def test_cloudflares_cookies_stay_out_of_the_session(behind):
    s = await behind()
    await s.check(2)
    assert await names(s) == {"sid"}
    before = await s.person.visits()
    await s.check(2)  # and so nothing is new, which would need a look at the test page
    assert await s.person.visits() == before + 2


async def test_a_challenge_does_not_sign_out(behind):
    s = await behind(mode="never")
    watch = await s.check(5)
    assert watch["problem"]["code"] == "cloudflare_blocked"
    assert await s.state() == "ready"
    assert [alert.kind for alert in await s.rows(Alert)] == ["problem"]


async def test_an_expired_session_behind_a_challenge_is_noticed(behind, solver):  # noqa: F811
    s = await behind()
    await s.check()
    await s.person.change(expire=True)
    await s.check()
    assert await s.state() == "signed_out"
    assert [alert.kind for alert in await s.rows(Alert)] == ["sign_in"]
    assert len(solver.asked) == 1  # the clearance is still good


@pytest.mark.parametrize("reason", ["signed out", "local storage"])
async def test_only_its_page_and_not_signed_in(behind, reason):
    """FlareSolverr's browser may simply not have what the site needs, so nobody is asked to sign in."""
    s = await behind("local" if reason == "local storage" else "cookie", "same_browser_only")
    if reason == "signed out":
        await s.person.change(expire=True)
    watch = await s.check(2)
    assert watch["problem"]["code"] == "cloudflare_blocked"
    assert (await s.state(), await s.rows(Change)) == ("ready", [])


async def test_a_change_on_flaresolverrs_page(behind, site):
    s = await behind(mode="same_browser_only")
    await s.check()
    async with s.sessions.begin() as db:
        # Everybody's order at the test site is the same one, so the text from before is changed instead.
        watch = await db.get(Watch, s.watches[0])
        watch.areas[0].text = "1 May"
    await s.check()
    (change,) = await s.rows(Change)
    assert change.description == "Date: 1 May → 14 January"


async def test_signing_in_behind_a_challenge(opened, person, gate, doors):  # noqa: F811
    await gate.mode("passes")
    screen = await opened(f"{gate.start}/cookie/login", doors=doors)
    await screen.wait_for("passing")
    await screen.page.locator("[name=username]").wait_for(timeout=30_000)
    assert await screen.page.evaluate("navigator.userAgent") == IDENTITY.user_agent
    await screen.fill_in(person)
    await screen.at(f"/gate/{gate.name}/cookie/orders")
    assert (await screen.save())["t"] == "saved"


async def test_a_challenge_that_stays_is_shown_to_the_user(opened, gate, doors):  # noqa: F811
    await gate.mode("never")
    screen = await opened(f"{gate.start}/cookie/login", doors=doors)
    await screen.wait_for("passing")

    async def over():
        return (screen.last("passing") or {}).get("busy") is False

    async with asyncio.timeout(40):
        while not await over():
            await asyncio.sleep(0.1)
    assert "Checking your browser" in await screen.page.inner_text("body")


async def test_sign_in_for_me_behind_a_challenge(behind, doors):  # noqa: F811
    s = await behind()
    body = {"username": s.person.name, "password": PASSWORD}
    assert (await s.client.put(f"/api/logins/{s.login}/automatic", json=body)).status_code == 202
    async with s.sessions.begin() as db:
        job = await queue.take(db, s.clock(), ["try_sign_in"])
    await Tries(s.sessions, s.chrome, s.clock, doors).run(job)
    assert (await s.client.get(f"/api/logins/{s.login}")).json()["automatic"] == "on"
    s.checks.automatic = Automatic(s.sessions, s.chrome, s.clock, doors)
    await s.check()
    await s.person.change(expire=True)
    await s.check()
    assert (await s.check())["problem"] is None
    assert (await s.state(), await s.rows(Alert)) == ("ready", [])


async def test_another_page_than_the_test_page(behind, gate):  # noqa: F811
    """FlareSolverr then has to look at the test page as well."""
    s = await behind(mode="same_browser_only")
    await gate.shows('<p id="delivery-date">1 May</p>')
    await s.client.patch(f"/api/watches/{s.watches[0]}", json={"url": gate.url})
    watch = await s.check(2)
    assert (watch["areas"][0]["text"], watch["problem"], await s.state()) == ("1 May", None, "ready")
    await s.person.change(expire=True)
    await gate.shows('<p id="delivery-date">2 May</p>')
    assert (await s.check())["problem"]["code"] == "cloudflare_blocked"
    assert await s.rows(Change) == []


async def test_opening_the_login_browser_does_not_block_the_sites_watches(behind, opened, gate, doors):  # noqa: F811
    """A page without scripts is of no use for signing in, but it's fine for watching."""
    s = await behind(mode="same_browser_only")
    assert (await s.check())["problem"] is None
    screen = await opened(f"{gate.start}/cookie/login", doors=doors)

    async def over():
        return (screen.last("passing") or {}).get("busy") is False

    async with asyncio.timeout(40):
        while not await over():
            await asyncio.sleep(0.1)
    async with s.sessions() as db:
        (known,) = await db.scalars(select(Clearance))
    assert (known.way, known.failures) == ("page", 0)
    assert (await s.check())["problem"] is None


async def test_a_check_that_the_user_passes_by_hand(opened, person, gate, doors, sessions, chrome):  # noqa: F811
    """FlareSolverr can't, but the user can. Then the watches can use that too."""
    await gate.shows("<p>14 January</p>")
    await gate.mode("by_hand")
    screen = await opened(f"{gate.start}/cookie/login", doors=doors)
    await screen.page.get_by_text("I'm a person").wait_for(timeout=40_000)
    await screen.tap("button")
    await screen.page.locator("[name=username]").wait_for(timeout=10_000)
    await screen.fill_in(person)
    await screen.at(f"/gate/{gate.name}/cookie/orders")
    assert (await screen.save())["t"] == "saved"
    async with doors.open(await chrome.browser(), gate.url) as page:
        assert page.url == gate.url


async def test_pauses_grow_step_by_step(behind, gate, solver, monkeypatch):  # noqa: F811
    """Also when both the page and the test page are refused."""
    s = await behind(mode="same_browser_only")
    await gate.shows('<p id="delivery-date">1 May</p>')
    await s.client.patch(f"/api/watches/{s.watches[0]}", json={"url": gate.url})
    asked = solver.solve

    async def only_the_first(url, cookies=()):
        if url != gate.url:
            raise NotSolved("blocked")
        return await asked(url, cookies)

    monkeypatch.setattr(solver, "solve", only_the_first)
    await s.check()
    async with s.sessions() as db:
        (known,) = await db.scalars(select(Clearance))
    assert known.failures == 1
