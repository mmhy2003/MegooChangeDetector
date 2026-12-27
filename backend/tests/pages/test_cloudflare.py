"""Pages behind the test site's pretend Cloudflare. A pretend solver stands in for FlareSolverr."""

import asyncio
from datetime import timedelta

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.alerts.models import Alert
from app.changes.models import Change
from app.checker import Checker
from app.checks.run import Checks
from app.cloudflare.models import Clearance
from app.cloudflare.solver import IDENTITY, NotSolved, Solved
from app.cloudflare.ways import Doors
from app.jobs import queue
from app.jobs.models import Job
from app.jobs.queue import PAGES
from app.pages.loading import PageError
from app.pages.preview import Previews
from app.pictures import store
from tests.alerts.conftest import PretendChannel
from tests.solver.gate import Gate

PAGE = '<title>Order</title><h1>Order</h1><p id="date">{}</p>'


@pytest.fixture(autouse=True)
def _folder(monkeypatch, tmp_path):
    monkeypatch.setattr(store, "folder", lambda: tmp_path)


@pytest.fixture
def sessions(db):
    return async_sessionmaker(db.bind, expire_on_commit=False)


@pytest.fixture
def gate(site):
    return Gate(site.client)


class PretendSolver:
    """Passes the pretend challenge without a browser. `trouble` is what it does instead."""

    def __init__(self, client, gate):
        self.client, self.gate = client, gate
        self.trouble = None
        self.asked = []
        self.may_go_on = asyncio.Event()
        self.may_go_on.set()

    async def solve(self, url, cookies=()):
        self.asked.append(url)
        await self.may_go_on.wait()
        if self.trouble:
            raise NotSolved(self.trouble)
        # Its browser says the same as ours claims, except for the language, see testsite/challenge.py.
        headers = {"user-agent": IDENTITY.user_agent, "accept-language": "C"}
        solved = await self.client.post(f"/gate/{self.gate.name}/solve", headers=headers)
        clearance = solved.cookies.get("cf_clearance", "")
        headers["cookie"] = "; ".join(
            [f"cf_clearance={clearance}", *(f"{c['name']}={c['value']}" for c in cookies)]
        )
        page = await self.client.get(url.removeprefix("http://testsite:8000"), headers=headers)
        found = [{"name": "cf_clearance", "value": clearance}, {"name": "__cf_bm", "value": "x"}]
        # What it was given, and what the site has renewed.
        jar = {c["name"]: c["value"] for c in cookies} | dict(page.cookies.items())
        found += [{"name": n, "value": v} for n, v in jar.items() if n not in ("cf_clearance", "__cf_bm")]
        whole = [{**c, "domain": "testsite", "path": "/", "expires": -1} for c in found]
        self.client.cookies.clear()
        return Solved(url, page.text, whole)


@pytest.fixture
def solver(site, gate):
    return PretendSolver(site.client, gate)


@pytest.fixture
def doors(sessions, solver, clock):
    return Doors(sessions, solver, clock)


class Watching:
    def __init__(self, client, sessions, chrome, clock, doors, gate, solver):
        self.client, self.sessions, self.chrome, self.clock = client, sessions, chrome, clock
        self.gate, self.solver, self.doors = gate, solver, doors
        self.push = PretendChannel()
        self.checks = Checks(sessions, chrome, clock, {"push": self.push}, doors)

    async def shows(self, text, mode=None):
        await self.gate.shows(PAGE.format(text))
        if mode:
            await self.gate.mode(mode)

    async def add(self, **more):
        body = {"url": self.gate.url, "areas": [{"name": "Date", "selector": "#date"}]} | more
        self.id = (await self.client.post("/api/watches", json=body)).json()["id"]
        return self.id

    async def check(self, times=1):
        for _ in range(times):
            self.clock.advance(minutes=1)
            async with self.sessions.begin() as db:
                await db.execute(update(Job).where(Job.taken_by.is_(None)).values(run_at=self.clock()))
            async with self.sessions.begin() as db:
                job = await queue.take(db, self.clock(), PAGES)
            await self.checks.run(job)
        return await self.watch()

    async def watch(self):
        return (await self.client.get(f"/api/watches/{self.id}")).json()

    async def rows(self, model):
        async with self.sessions() as db:
            return list(await db.scalars(select(model)))


@pytest.fixture
def w(signed_in, sessions, chrome, clock, doors, gate, solver):
    return Watching(signed_in, sessions, chrome, clock, doors, gate, solver)


def text(watch):
    return watch["areas"][0]["text"]


async def test_a_page_without_a_challenge_is_loaded_as_before(w):
    await w.shows("14 January")
    await w.add()
    assert text(await w.check(2)) == "14 January"
    assert w.solver.asked == []
    assert await w.rows(Clearance) == []


async def test_clearance_is_used_and_then_reused(w):
    await w.shows("14 January", "passes")
    await w.add()
    watch = await w.check(4)
    assert (text(watch), watch["problem"]) == ("14 January", None)
    assert len(w.solver.asked) == 1
    (known,) = await w.rows(Clearance)
    assert (known.host, known.way, known.failures) == ("testsite:8000", "cookies", 0)
    assert b"cf_clearance" not in known.cookies


async def test_falls_back_to_the_page_it_got(w):
    await w.shows("14 January", "same_browser_only")
    await w.add()
    watch = await w.check()
    assert (text(watch), watch["problem"]) == ("14 January", None)
    assert watch["picture_id"]
    (known,) = await w.rows(Clearance)
    assert known.way == "page"
    await w.shows("2 February")
    assert text(await w.check()) == "2 February"
    (change,) = await w.rows(Change)
    assert change.description == "Date: 14 January → 2 February"
    # It doesn't try the clearance in our own browser again and again.
    challenged = (await w.gate.seen())["challenged"]
    await w.check()
    assert (await w.gate.seen())["challenged"] == challenged + 1


async def test_a_new_challenge_is_passed_again(w):
    await w.shows("14 January", "passes")
    await w.add()
    await w.check(2)
    await w.gate.mode("passes")  # asks everyone again
    watch = await w.check(2)
    assert (text(watch), watch["problem"], len(w.solver.asked)) == ("14 January", None, 2)
    assert (await w.rows(Change), await w.rows(Alert)) == ([], [])


async def test_a_site_that_stops_asking_is_visited_directly_again(w):
    await w.shows("14 January", "same_browser_only")
    await w.add()
    await w.check()
    await w.gate.mode("off")
    await w.check(3)
    assert len(w.solver.asked) == 1
    assert await w.rows(Clearance) == []


async def test_a_site_that_never_lets_us_in_is_asked_less_and_less(w, chrome, monkeypatch):
    monkeypatch.setattr("app.pages.loading.SECOND_CHANCE", 0)  # it takes long enough without
    await w.shows("14 January", "never")
    browser, pauses = await chrome.browser(), []
    for _ in range(7):
        asked, hours = len(w.solver.asked), 0
        while True:
            with pytest.raises(PageError) as caught:
                async with w.doors.open(browser, w.gate.url):
                    pass
            assert caught.value.code == "cloudflare_blocked"
            if len(w.solver.asked) > asked:
                break
            w.clock.advance(hours=1)
            hours += 1
        pauses.append(hours)
    assert pauses == [0, 1, 2, 4, 8, 16, 24]
    await w.gate.mode("passes")
    w.clock.advance(days=1)
    async with w.doors.open(browser, w.gate.url) as page:
        assert await page.inner_text("#date") == "14 January"
    assert (await w.rows(Clearance))[0].failures == 0


async def test_being_blocked_is_one_problem_and_one_alert(w):
    await w.shows("14 January", "never")
    await w.add()
    watch = await w.check(5)
    assert (watch["problem"]["code"], watch["problem"]["failures"]) == ("cloudflare_blocked", 5)
    assert len(await w.rows(Alert)) == 1
    assert len(w.solver.asked) == 1


async def test_a_challenge_is_never_a_change(w):
    await w.shows("14 January")
    await w.add()
    await w.check()
    w.solver.trouble = "blocked"
    for mode in ("never", "off", "never", "off"):
        await w.gate.mode(mode)
        await w.check()
    assert await w.rows(Change) == []
    assert text(await w.watch()) == "14 January"


async def test_without_flaresolverr_it_says_how_to_turn_it_on(w):
    w.solver.trouble = "off"
    await w.shows("14 January", "passes")
    await w.add()
    problem = (await w.check())["problem"]
    assert problem["code"] == "cloudflare"
    assert "COMPOSE_PROFILES=cloudflare" in problem["advice"]
    assert await w.rows(Clearance) == []  # turning it on helps at once
    w.solver.trouble = None
    assert (await w.check())["problem"] is None


@pytest.mark.parametrize("trouble", ["busy", "failed"])
async def test_trouble_with_flaresolverr_is_not_the_sites_fault(w, trouble):
    w.solver.trouble = trouble
    await w.shows("14 January", "passes")
    await w.add()
    watch = await w.check()
    assert watch["problem"]["code"] == "cloudflare_helper"
    async with w.sessions() as db:
        assert await db.scalar(select(Job.run_at)) - w.clock() == timedelta(minutes=5)
    assert all(known.failures == 0 for known in await w.rows(Clearance))


async def test_ten_visits_to_one_site_ask_once(w, chrome):
    await w.shows("14 January", "passes")
    browser = await chrome.browser()

    async def visit():
        async with w.doors.open(browser, w.gate.url) as page:
            return await page.inner_text("#date")

    w.solver.may_go_on.clear()
    visits = [asyncio.create_task(visit()) for _ in range(10)]
    while not w.solver.asked:
        await asyncio.sleep(0.05)
    await asyncio.sleep(3)
    w.solver.may_go_on.set()
    assert await asyncio.gather(*visits) == ["14 January"] * 10
    assert len(w.solver.asked) == 1


async def test_a_hanging_flaresolverr_does_not_hold_up_other_sites(w, chrome, site):
    await w.shows("14 January", "passes")
    await site.shows("<p>Prices</p>")
    browser = await chrome.browser()
    w.solver.may_go_on.clear()

    async def hangs():
        async with w.doors.open(browser, w.gate.url):
            pass

    hanging = asyncio.create_task(hangs())
    while not w.solver.asked:
        await asyncio.sleep(0.05)
    async with asyncio.timeout(10), w.doors.open(browser, site.url) as page:
        assert await page.inner_text("p") == "Prices"
    hanging.cancel()
    await asyncio.gather(hanging, return_exceptions=True)


async def test_waiting_for_flaresolverr_does_not_count_against_the_page(w, monkeypatch):
    monkeypatch.setattr("app.checks.run.LIMIT", 12)
    await w.shows("14 January", "passes")
    await w.add()
    w.solver.may_go_on.clear()
    asyncio.get_running_loop().call_later(14, w.solver.may_go_on.set)
    assert (await w.check())["problem"] is None


@pytest.mark.parametrize("mode", ["passes", "same_browser_only"])
async def test_a_preview_can_be_picked_from(w, mode, chrome):
    await w.shows("14 January", mode)
    r = await w.client.post("/api/previews", json={"url": w.gate.url})
    async with w.sessions.begin() as db:
        job = await queue.take(db, w.clock(), ["preview"])
    await Previews(w.sessions, chrome, w.clock, w.doors).run(job)
    preview = (await w.client.get(f"/api/previews/{r.json()['id']}")).json()
    assert (preview["state"], preview["title"]) == ("ready", "Order")
    (date,) = [e for e in preview["elements"] if e["selector"] == "#date"]
    assert date["text"] == "14 January"
    assert date["box"][3] > 10


async def test_a_problem_after_the_challenge_is_the_sites_own(w, site, chrome):
    await site.client.post("/control/page", json={"name": w.gate.name, "html": "", "status": 503})
    await w.gate.mode("passes")
    with pytest.raises(PageError) as caught:
        async with w.doors.open(await chrome.browser(), w.gate.url):
            pass
    assert caught.value.code == "site_error"


async def test_text_for_browsers_without_scripts_is_no_change(w):
    """FlareSolverr's page is shown with scripts off, and the browser would then show that as well."""
    page = PAGE.format("14 January") + "<noscript>Please turn on JavaScript</noscript>"
    await w.gate.shows(page)
    await w.gate.mode("off")
    await w.add(areas=[{"name": "All", "selector": None}])
    for mode in ("off", "same_browser_only", "off", "same_browser_only"):
        await w.gate.mode(mode)
        assert (await w.check())["problem"] is None
    assert await w.rows(Change) == []


async def test_a_watch_that_should_load_quickly_gets_through_as_well(w):
    await w.shows("14 January", "passes")
    await w.add(loading="quick")
    watch = await w.check(2)
    assert (text(watch), watch["problem"]) == ("14 January", None)


async def test_a_stopped_browser_says_nothing_about_the_site(w, chrome, doors):
    await w.shows("14 January", "passes")

    async def enter(with_):
        raise PageError("browser_stopped" if with_ else "cloudflare")

    with pytest.raises(PageError):
        await doors.through(w.gate.url, enter)
    assert await w.rows(Clearance) == []


async def test_other_watches_go_on_while_flaresolverr_works(w, sessions, clock, chrome, site, tmp_path):
    """Two checks run at once, and here two are waiting for FlareSolverr."""
    await w.shows("14 January", "passes")
    waiting = [await w.add(), await w.add()]
    await site.client.post("/control/page", json={"name": "plain", "html": PAGE.format("2 May")})
    w.solver.may_go_on.clear()
    checker = Checker(sessions, clock, {"check": w.checks.run}, tmp_path / "alive", 0.05)

    async def checked(id):
        return (await w.client.get(f"/api/watches/{id}")).json()["last_checked_at"]

    async with asyncio.timeout(60), asyncio.TaskGroup() as group:
        group.create_task(checker.run())
        while not w.solver.asked:
            await asyncio.sleep(0.1)
        plain = await w.add(url="http://testsite:8000/page/plain")
        while not await checked(plain):
            await asyncio.sleep(0.1)
        assert not any([await checked(id) for id in waiting])
        w.solver.may_go_on.set()
        while not all([await checked(id) for id in waiting]):
            await asyncio.sleep(0.1)
        checker.stop()
    assert len(w.solver.asked) == 1
