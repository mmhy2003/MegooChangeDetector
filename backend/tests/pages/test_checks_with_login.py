"""Checks of pages behind a login, with the real browser and the test site."""

import asyncio
import time

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.alerts.models import Alert
from app.changes.models import Change
from app.checker import Checker
from app.checks.run import Checks
from app.jobs import queue
from app.jobs.models import Job
from app.jobs.queue import PAGES
from app.logins import service
from app.logins.models import Login
from app.logins.signed_in import Verdict, compare
from app.logins.visits import access
from app.pages.preview import Previews
from app.pictures import store
from tests.alerts.conftest import PretendChannel
from tests.pages.logins import SITE, STORAGE_KINDS, Person
from tests.pages.test_logins import verdict, view

DATE = {"name": "Date", "selector": "#delivery-date"}


@pytest.fixture(autouse=True)
def _folder(monkeypatch, tmp_path):
    monkeypatch.setattr(store, "folder", lambda: tmp_path)


@pytest.fixture
def sessions(db):
    return async_sessionmaker(db.bind, expire_on_commit=False)


@pytest.fixture
def push():
    return PretendChannel()


class Setup:
    """Someone who has saved a login, and their watches."""

    def __init__(self, client, sessions, chrome, clock, push, person):
        self.client, self.sessions, self.chrome, self.clock = client, sessions, chrome, clock
        self.person = person
        self.checks = Checks(sessions, chrome, clock, {"push": push})

    async def signs_in(self):
        """And saves the session, like the login browser does."""
        browser = await self.chrome.browser()
        session = await self.person.signs_in()
        inside, session = await view(browser, session, self.person.url)
        outside, _ = await view(browser, None, self.person.url)
        marks = compare(inside, outside)
        async with self.sessions.begin() as db:
            await service.signed_in(db, self.login, session, marks, self.person.url, self.clock())

    async def begin(self, watches=1, url=None, **more):
        body = {"name": "Shop", "sign_in_url": self.person.sign_in_url}
        self.login = (await self.client.post("/api/logins", json=body)).json()["id"]
        await self.signs_in()
        self.watches = []
        for _ in range(watches):
            body = {"url": url or self.person.url, "areas": [DATE], "login_id": self.login} | more
            r = await self.client.post("/api/watches", json=body)
            assert r.status_code == 201, r.text
            self.watches.append(r.json()["id"])

    async def take(self):
        self.clock.advance(minutes=1)
        async with self.sessions.begin() as db:
            await db.execute(update(Job).where(Job.taken_by.is_(None)).values(run_at=self.clock()))
        async with self.sessions.begin() as db:
            return await queue.take(db, self.clock(), PAGES)

    async def check(self, times=1):
        for _ in range(times):
            await self.checks.run(await self.take())
        return await self.watch()

    async def watch(self, number=0):
        return (await self.client.get(f"/api/watches/{self.watches[number]}")).json()

    async def rows(self, model):
        async with self.sessions() as db:
            return list(await db.scalars(select(model)))

    async def state(self):
        return (await self.client.get(f"/api/logins/{self.login}")).json()["state"]

    async def saved(self):
        async with self.sessions() as db:
            return service.read_session(await service.get(db, self.login, session=True))

    async def still_works(self):
        """The stored session, tried in a new browser."""
        async with self.sessions() as db:
            marks = service.read_marks(await service.get(db, self.login))
        found, _ = await verdict(await self.chrome.browser(), await self.saved(), self.person, marks)
        return found == Verdict.SIGNED_IN


@pytest.fixture
def setup(signed_in, sessions, chrome, clock, push, site):
    async def setup(kind="cookie", **more):
        person = Person(site.client, await chrome.browser(), kind)
        setup = Setup(signed_in, sessions, chrome, clock, push, person)
        await setup.begin(**more)
        return setup

    return setup


@pytest.mark.parametrize("kind", STORAGE_KINDS)
async def test_ten_checks_after_one_sign_in(setup, kind):
    s = await setup(kind)
    watch = await s.check(10)
    assert (watch["areas"][0]["text"], watch["problem"]) == ("14 January", None)
    assert await s.rows(Change) == []
    assert await s.state() == "ready"
    assert await s.still_works()


@pytest.mark.parametrize("kind", ["cookie", "local", "same"])
async def test_an_expired_session_is_one_alert_and_no_change(setup, kind):
    s = await setup(kind, watches=3)
    await s.check(3)
    await s.person.change(expire=True)
    await s.check()
    assert await s.take() is None  # none of the three is left
    assert await s.state() == "signed_out"
    assert await s.rows(Change) == []
    (alert,) = await s.rows(Alert)
    assert alert.body == "Signed you out. 3 watches wait until you sign in again."
    texts = [(await s.watch(i))["areas"][0]["text"] for i in range(3)]
    assert texts == ["14 January"] * 3  # with "same", strangers see another date at this address


async def test_the_first_check_can_be_signed_out_already(setup):
    """Otherwise the text for strangers would become the one to compare with."""
    s = await setup("same")
    await s.person.change(expire=True)
    watch = await s.check()
    assert (watch["areas"][0]["text"], await s.state()) == (None, "signed_out")


async def test_signing_in_again_makes_them_go_on(setup):
    s = await setup(watches=2)
    await s.check(2)
    await s.person.change(expire=True)
    await s.check()
    await s.signs_in()
    watch = await s.check(2)
    assert (watch["problem"], await s.state()) == (None, "ready")
    assert await s.rows(Change) == []


async def test_a_signed_out_page_never_replaces_the_session(setup):
    s = await setup()
    before = (await s.saved()).to_json()
    await s.person.change(expire=True)
    await s.check()
    assert (await s.saved()).to_json() == before


async def test_a_sign_in_during_a_check_wins(setup):
    s = await setup("renewing")
    job = await s.take()
    running = asyncio.create_task(s.checks.run(job))
    await asyncio.sleep(0.3)  # it has loaded the old session by now
    await s.signs_in()
    newest = (await s.saved()).to_json()
    await running
    assert (await s.saved()).to_json() == newest
    assert await s.still_works()


@pytest.mark.parametrize(("status", "title"), [(403, "refuses"), (429, "refuses"), (503, "has a problem")])
async def test_a_refusal_keeps_the_session_and_asks_nobody(setup, status, title):
    s = await setup()
    await s.check()
    before = (await s.saved()).to_json()
    await s.person.change(refuse=status)
    watch = await s.check()
    assert title in watch["problem"]["title"]
    assert (await s.state(), await s.rows(Alert), await s.rows(Change)) == ("ready", [], [])
    assert (await s.saved()).to_json() == before
    await s.person.change(refuse=None)
    assert (await s.check())["problem"] is None


async def test_a_page_that_refuses_only_this_user(setup, site):
    """The session is good, but this page isn't for them."""
    await site.shows("", status=403)
    s = await setup(url=site.url)
    watch = await s.check()
    assert watch["problem"]["code"] == "refused"
    assert await s.state() == "ready"


async def test_a_page_that_leads_to_the_sign_in_form_although_signed_in(setup, site):
    """Some sites do that with pages that this user may not see."""
    await site.shows("", status=302, headers={"location": "/cookie/login"})
    s = await setup(url=site.url)
    watch = await s.check()
    assert watch["problem"]["code"] == "refused"
    assert await s.state() == "ready"


@pytest.mark.parametrize("kind", ["cookie", "local"])
async def test_an_expired_session_is_noticed_soon(setup, kind):
    """Without waiting for the watched text to appear in a sign-in form."""
    s = await setup(kind)
    await s.check()
    await s.person.change(expire=True)
    job, start = await s.take(), time.monotonic()
    await s.checks.run(job)
    assert await s.state() == "signed_out"
    assert time.monotonic() - start < 25


@pytest.mark.parametrize("times", [1, 2])  # only the page, or the test page as well
async def test_one_hiccup_does_not_sign_out(setup, times):
    s = await setup()
    await s.check()
    await s.person.change(forget_times=times)
    watch = await s.check()
    assert (await s.state(), watch["problem"], watch["areas"][0]["text"]) == ("ready", None, "14 January")


async def test_a_change_behind_a_login(setup, site):
    """The page is another one than the test page."""
    page = '<p id="delivery-date">{}</p>'
    await site.shows(page.format("1 May"))
    s = await setup(url=site.url)
    await s.check()
    await site.shows(page.format("2 May"))
    await s.check()
    (change,) = await s.rows(Change)
    assert change.description == "Date: 1 May → 2 May"
    await s.person.change(expire=True)
    await site.shows(page.format("3 May"))
    await s.check()
    assert len(await s.rows(Change)) == 1  # nobody knows who saw this one
    assert await s.state() == "signed_out"


async def test_nothing_new_means_no_second_page_load(setup, site):
    await site.shows('<p id="delivery-date">1 May</p>')
    s = await setup(url=site.url)
    await s.check()
    visits = await s.person.visits()
    await s.check(3)
    assert await s.person.visits() == visits


async def test_the_test_page_can_become_unknown(setup, site):
    """The site was made anew, and nothing looks like it did."""
    await site.shows('<p id="delivery-date">1 May</p>')
    s = await setup(url=site.url)
    async with s.sessions.begin() as db:
        await db.execute(update(Login).values(test_url=site.url))
    watch = await s.check()
    assert watch["problem"]["title"] == "Can't tell whether you're still signed in"
    assert (await s.state(), watch["areas"][0]["text"]) == ("ready", None)


async def test_a_session_that_cannot_be_read_asks_to_sign_in(setup):
    s = await setup()
    async with s.sessions.begin() as db:
        await db.execute(update(Login).values(session=b"\x01" + b"0" * 50))
    await s.check()
    assert await s.state() == "signed_out"
    assert len(await s.rows(Alert)) == 1


async def test_checks_with_one_login_run_one_at_a_time(setup, tmp_path):
    s = await setup("session-renewing", watches=6)
    busy, most, done = 0, 0, 0
    look = s.checks._look_with_login

    async def visit(*args):  # not the whole job: once it's saved, the next one may begin
        nonlocal busy, most
        busy += 1
        most = max(most, busy)
        try:
            return await look(*args)
        finally:
            busy -= 1

    s.checks._look_with_login = visit

    async def work(job):
        nonlocal done
        await s.checks.run(job)
        done += 1

    two = [Checker(s.sessions, s.clock, {"check": work}, tmp_path / str(i), 0.02) for i in range(2)]
    async with asyncio.timeout(120), asyncio.TaskGroup() as group:
        for checker in two:
            group.create_task(checker.run())
        while done < 6:
            await asyncio.sleep(0.05)
        for checker in two:
            checker.stop()
    assert most == 1
    assert [(await s.watch(i))["problem"] for i in range(6)] == [None] * 6
    assert await s.still_works()


# Previews


@pytest.fixture
def preview(signed_in, sessions, chrome, clock):
    async def preview(url, login=None):
        r = await signed_in.post("/api/previews", json={"url": url, "login_id": login})
        assert r.status_code == 202, r.text
        async with sessions.begin() as db:
            job = await queue.take(db, clock(), ["preview"])
        await Previews(sessions, chrome, clock).run(job)
        return (await signed_in.get(f"/api/previews/{r.json()['id']}")).json()

    return preview


async def test_a_preview_uses_and_renews_the_session(setup, preview):
    s = await setup("renewing")
    for _ in range(2):
        seen = await preview(s.person.url, s.login)
        assert (seen["state"], seen["title"], seen["needs_login"]) == ("ready", "Your orders", False)
        assert any(e["text"] == "14 January" for e in seen["elements"])
    assert await s.still_works()


async def test_a_preview_notices_that_the_session_has_ended(setup, preview):
    s = await setup()
    await s.person.change(expire=True)
    seen = await preview(s.person.url, s.login)
    assert (seen["state"], seen["problem"]["code"]) == ("failed", "signed_out")
    assert await s.state() == "signed_out"


async def test_a_preview_says_that_it_needs_a_login(preview, site):
    assert (await preview(f"{SITE}/cookie/orders"))["needs_login"] is True  # leads to a sign-in form
    await site.shows("", status=403)
    assert (await preview(site.url))["needs_login"] is True
    await site.shows("<p>Prices</p>")
    assert (await preview(site.url))["needs_login"] is False
    await site.shows("", status=404)
    assert (await preview(site.url))["needs_login"] is False


async def test_a_session_renewed_by_a_page_that_fails_is_kept(setup, site):
    """Some sites give a new cookie with every answer, and the old one stops working."""
    s = await setup(url=site.url)
    await site.shows("", status=503, headers={"set-cookie": "renewed=yes; Path=/"})
    watch = await s.check()
    assert watch["problem"]["code"] == "site_error"
    assert "renewed" in {cookie["name"] for cookie in (await s.saved()).storage_state["cookies"]}


async def test_a_check_beside_another_one_does_not_sign_out(setup):
    """An edit during a check starts another one. Whoever comes second has a session that's already used up."""
    s = await setup("renewing")
    await s.check()
    job = await s.take()
    async with s.sessions() as db:
        old = await access(db, s.login)
    await s.checks.run(job)  # renews the session
    async with s.sessions.begin() as db:
        assert not await service.signed_out(db, s.login, old.version, old.renewals, s.clock(), {})
    assert await s.state() == "ready"


# With steps


COOKIES = {"do": "tap", "path": [{"selector": "#c"}], "tag": "button", "words": "Accept", "label": ""}


@pytest.mark.parametrize("kind", ["cookie", "renewing"])
async def test_steps_on_a_page_behind_a_login(setup, kind):
    watching = await setup(kind, steps=[COOKIES | {"needed": False}, {"do": "scroll"}])
    watch = await watching.check(3)
    assert (watch["problem"], watch["areas"][0]["text"]) == (None, "14 January")
    assert await watching.still_works()


async def test_a_step_that_fails_because_of_a_sign_in_form(setup, site):
    """The site shows the form at the same address, where there's no "Show more"."""
    more = COOKIES | {"path": [{"selector": "h1"}], "tag": "h1", "words": "Your orders"}
    watching = await setup("same", steps=[more])
    assert (await watching.check())["problem"] is None
    await watching.person.change(expire=True)
    await watching.check()
    assert await watching.state() == "signed_out"
    assert (await watching.watch())["problem"] is None


async def test_steps_that_lead_away_from_the_test_page(setup):
    """Whether they're signed in is still decided on the test page."""
    away = COOKIES | {"path": [{"selector": "#order-status"}], "tag": "span", "words": "Confirmed"}
    watching = await setup("cookie", steps=[away])
    assert (await watching.check(2))["problem"] is None
    assert await watching.state() == "ready"


async def test_what_only_a_rule_notices_also_makes_sure(setup):
    """An icon without a text is gone, because they're signed out. That's no news about the icon."""
    avatar = {"name": "Avatar", "selector": "#avatar", "rule": "gone"}
    watching = await setup("same", areas=[avatar])
    assert (await watching.check())["areas"][0]["now"] == "There"
    await watching.person.change(expire=True)
    await watching.check()
    assert await watching.state() == "signed_out"
    assert await watching.rows(Change) == []


CAREFUL = COOKIES | {
    "path": [{"selector": "#delivery-date"}],
    "tag": "span",
    "words": "14 January",
    "careful": True,
}


async def test_a_careful_tap_and_a_session_that_has_ended(setup):
    """It can't look twice, and must notice it all the same."""
    watching = await setup("cookie", steps=[CAREFUL])
    assert (await watching.check())["problem"] is None
    await watching.person.change(expire=True)
    await watching.check()
    assert await watching.state() == "signed_out"


async def test_a_doubt_keeps_the_renewed_session(setup):
    missing = {"name": "Gone", "selector": "#not-there"}
    watching = await setup("renewing", steps=[CAREFUL], areas=[DATE, missing])
    assert (await watching.check())["problem"] is None  # it would look again, and may not
    watch = await watching.check()
    assert (watch["problem"]["code"], await watching.state()) == ("area_missing", "ready")
    assert await watching.still_works()  # last, because that uses it up


async def test_a_sign_in_page_is_not_a_new_look(setup):
    """Its place shows a form when they're signed out, and nothing of that is told or kept."""
    box = {"name": "Box", "selector": None, "box": [0, 0, 600, 300], "rule": "looks", "wanted": "little"}
    watching = await setup("cookie", areas=[box])
    first = (await watching.check())["areas"][0]["picture_id"]
    assert first
    await watching.person.change(expire=True)
    await watching.check()
    assert await watching.state() == "signed_out"
    await watching.signs_in()
    watch = await watching.check()
    assert (watch["areas"][0]["picture_id"], watch["problem"]) == (first, None)
    assert await watching.rows(Change) == []
