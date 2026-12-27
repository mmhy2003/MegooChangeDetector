"""One check from start to end, with the real browser, the test site and the database."""

import asyncio
from datetime import timedelta
from io import BytesIO

import pytest
from PIL import Image
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy.orm import selectinload

from app.ai.models import AiModel
from app.changes.models import Change
from app.checks.run import Checks
from app.jobs import queue
from app.jobs.models import Job
from app.jobs.queue import PAGES
from app.pages.loading import PageError
from app.pictures import store
from app.pictures.models import Picture
from app.watches import service
from app.watches.models import Watch
from app.watches.schemas import WatchChange, WatchIn


def order(date="14 January", status="Confirmed", extra=""):
    return f'<h1>Order</h1><p id="date">{date}</p><p id="status">{status}</p>{extra}'


# The date is only there after a script has run.
SCRIPTED = """<p id="date"></p><p id="status">Confirmed</p>
<script>document.getElementById('date').textContent = '14 January'</script>"""


@pytest.fixture(autouse=True)
def _folder(monkeypatch, tmp_path):
    monkeypatch.setattr(store, "folder", lambda: tmp_path)


@pytest.fixture
def sessions(db):
    return async_sessionmaker(db.bind, expire_on_commit=False)


@pytest.fixture
def checks(sessions, chrome, clock):
    return Checks(sessions, chrome, clock)


class Watching:
    """A watch on this test's page, and what happened to it."""

    def __init__(self, db, checks, clock, site, sessions):
        self.db, self.checks, self.clock, self.site, self.sessions = db, checks, clock, site, sessions

    async def start(self, may_disappear=False, **settings):
        areas = [
            {"name": "Date", "selector": "#date"},
            {"name": "Status", "selector": "#status", "may_disappear": may_disappear},
        ]
        new = WatchIn.model_validate({"url": self.site.url, "name": "Order", "areas": areas} | settings)
        self.id = (await service.create(self.db, new, self.clock())).id
        await self.db.commit()

    async def take(self):
        """The watch's job, now that its time has come."""
        self.clock.advance(minutes=1)
        async with self.sessions.begin() as db:
            await db.execute(update(Job).where(Job.taken_by.is_(None)).values(run_at=self.clock()))
        async with self.sessions.begin() as db:
            return await queue.take(db, self.clock(), PAGES)

    async def check(self):
        await self.checks.run(await self.take())
        return await self.now()

    async def now(self):
        async with self.sessions() as db:
            return await db.get(Watch, self.id)

    async def changes(self):
        async with self.sessions() as db:
            query = select(Change).order_by(Change.found_at).options(selectinload(Change.texts))
            found = await db.scalars(query)
            return [[(t.name, t.before, t.after) for t in change.texts] for change in found]

    async def next_in(self):
        return (await self.db.scalar(select(Job.run_at))) - self.clock()


@pytest.fixture
def watch(db, checks, clock, site, sessions):
    return Watching(db, checks, clock, site, sessions)


def texts(watch):
    return [area.text for area in watch.areas]


async def count(db, model):
    return await db.scalar(select(func.count()).select_from(model))


async def test_first_check_stores_texts_without_a_change(watch, site, clock):
    await site.shows(order())
    await watch.start()
    now = await watch.check()
    assert texts(now) == ["14 January", "Confirmed"]
    assert await watch.changes() == []
    assert now.last_checked_at == clock()
    assert await watch.next_in() == timedelta(hours=1)
    assert now.picture_id


async def test_a_change_is_saved_with_both_pictures(watch, site, db):
    await site.shows(order())
    await watch.start()
    first = (await watch.check()).picture_id
    await site.shows(order("2 February", "On hold"))
    now = await watch.check()
    assert texts(now) == ["2 February", "On hold"]
    assert await watch.changes() == [
        [("Date", "14 January", "2 February"), ("Status", "Confirmed", "On hold")]
    ]
    change = await db.scalar(select(Change))
    assert (change.before_picture_id, change.after_picture_id) == (first, now.picture_id)
    picture = await db.get(Picture, change.after_picture_id)
    assert set(picture.boxes) == {str(area.id) for area in now.areas}
    assert Image.open(BytesIO(store.path(picture.id).read_bytes())).size == (picture.width, picture.height)
    x, y, width, height = picture.boxes[str(now.areas[0].id)]
    assert (0 <= x < 1280, 0 <= y < picture.height, width > 100, height > 10) == (True,) * 4


async def test_a_change_waits_for_ai_and_a_first_text_is_no_news(watch, site, db, clock):
    model = {"name": "a", "provider": "ollama", "model": "a", "is_default": True, "works": True}
    db.add(AiModel(**model, created_at=clock()))
    await site.shows(order())
    await watch.start(wish="the date moves")
    assert [area.told for area in (await watch.check()).areas] == ["14 January", "Confirmed"]
    await site.shows(order("2 February"))
    now = await watch.check()
    assert [area.told for area in now.areas] == ["14 January", "Confirmed"]
    change = await db.scalar(select(Change))
    assert (change.verdict, change.wish) == ("waiting", "the date moves")
    judging = await db.scalar(select(Job).where(Job.kind == "judge"))
    assert (judging.subject, judging.group) == (change.id, now.id)


async def test_nothing_changed(watch, site, db):
    await site.shows(order())
    await watch.start()
    for spacing in ("14 January", " 14&nbsp;January\n"):
        await site.shows(order(spacing))
        await watch.check()
    assert await watch.changes() == []
    assert await count(db, Picture) == 1


@pytest.mark.parametrize(
    "answer", [{"status": 503}, {"status": 404}, {"headers": {"cf-mitigated": "challenge"}, "status": 403}]
)
async def test_a_problem_is_not_a_change(watch, site, clock, answer):
    await site.shows(order())
    await watch.start()
    await watch.check()
    await site.shows("<p id=date>oops</p>", **answer)
    first = await watch.check()
    since = clock()
    second = await watch.check()
    assert (second.problem, second.problem_since, second.failures) == (first.problem, since, 2)
    assert texts(second) == ["14 January", "Confirmed"]
    await site.shows(order())
    solved = await watch.check()
    assert (solved.problem, solved.problem_since, solved.failures) == (None, None, 0)
    assert await watch.changes() == []


async def test_another_problem_starts_counting_again(watch, site):
    await site.shows(order())
    await watch.start()
    await watch.check()
    await site.shows("", status=503)
    await watch.check()
    await watch.check()
    await site.shows("", status=404)
    now = await watch.check()
    assert (now.problem, now.failures) == ("not_there", 1)


async def test_a_missing_area_is_a_problem_and_the_other_is_still_compared(watch, site):
    await site.shows(order())
    await watch.start()
    await watch.check()
    await site.shows('<p id="status">On hold</p>')
    now = await watch.check()
    assert (now.problem, now.problem_detail) == ("area_missing", "Date")
    assert texts(now) == ["14 January", "On hold"]
    assert await watch.changes() == [[("Status", "Confirmed", "On hold")]]


async def test_an_area_that_may_disappear(watch, site):
    await site.shows(order())
    await watch.start(may_disappear=True)
    await watch.check()
    await site.shows('<p id="date">14 January</p>')
    now = await watch.check()
    assert now.problem is None
    await watch.check()
    await site.shows(order())
    await watch.check()
    assert await watch.changes() == [[("Status", "Confirmed", "")], [("Status", "", "Confirmed")]]


async def test_a_page_that_is_briefly_empty_is_not_a_change(watch, site, checks, monkeypatch):
    await site.shows(order())
    await watch.start()
    await watch.check()
    visit, visits = checks._visit, []

    async def then_recover(*args, **options):
        snapshot = await visit(*args, **options)
        visits.append(snapshot)
        await site.shows(order())
        return snapshot

    monkeypatch.setattr(checks, "_visit", then_recover)
    await site.shows(order("", ""))
    now = await watch.check()
    assert [r.text for r in visits[0].readings] == ["", ""]
    assert len(visits) == 2
    assert texts(now) == ["14 January", "Confirmed"]
    assert await watch.changes() == []


async def test_open_screens_are_told(watch, site, monkeypatch):
    told = []

    async def tell(db, kind, id):
        told.append((kind, id))

    monkeypatch.setattr("app.checks.run.tell", tell)
    await site.shows(order())
    await watch.start()
    await watch.check()
    assert told == [("watch", watch.id)] * 2  # when it began, and when it was done
    told.clear()
    await site.shows(order("2 February"))
    await watch.check()
    assert [kind for kind, _ in told] == ["watch", "change", "watch"]


# How the page is loaded


async def test_quick_loading_is_chosen_when_it_reads_the_same(watch, site):
    await site.shows(order())
    await watch.start()
    assert (await watch.check()).loads_quickly is True


async def test_the_browser_is_chosen_when_scripts_are_needed(watch, site):
    await site.shows(SCRIPTED)
    await watch.start()
    now = await watch.check()
    assert now.loads_quickly is False
    assert texts(now) == ["14 January", "Confirmed"]


async def test_falls_back_to_the_browser_when_scripts_become_necessary(watch, site):
    await site.shows(order())
    await watch.start()
    await watch.check()
    await site.shows(SCRIPTED)
    now = await watch.check()
    assert (now.loads_quickly, now.problem, texts(now)) == (False, None, ["14 January", "Confirmed"])
    assert await watch.changes() == []


async def test_falls_back_to_the_browser_when_quick_loading_is_refused(watch, site):
    await site.shows(order())
    await watch.start()
    await watch.check()
    await site.shows(order(), wall=True)
    now = await watch.check()
    assert (now.loads_quickly, now.problem) == (False, None)
    assert await watch.changes() == []


async def test_a_chosen_way_of_loading_is_kept(watch, site):
    await site.shows(SCRIPTED)
    await watch.start(loading="quick")
    now = await watch.check()
    assert (texts(now), now.loads_quickly) == (["", "Confirmed"], None)


async def test_a_watch_that_uses_the_browser_keeps_one_picture(watch, site, db, tmp_path):
    await site.shows(order())
    await watch.start(loading="browser")
    first = (await watch.check()).picture_id
    second = (await watch.check()).picture_id
    assert first != second
    assert await count(db, Picture) == 1
    assert [f.stem for f in tmp_path.iterdir()] == [str(second)]


# Texts that aren't finished, or not complete


@pytest.mark.parametrize("wait", [500, 2000, 3500])
async def test_a_text_that_comes_late(watch, site, wait):
    def page(date):
        return f"""<p id="date">Loading…</p><p id="status">Ok</p>
          <script>setTimeout(() => document.getElementById('date').textContent = '{date}', {wait})</script>"""

    await site.shows(page("14 January"))
    await watch.start()
    assert texts(await watch.check())[0] == "14 January"
    await watch.check()
    assert await watch.changes() == []
    await site.shows(page("2 February"))
    await watch.check()
    assert await watch.changes() == [[("Date", "14 January", "2 February")]]


async def test_says_when_a_text_is_too_long(watch, site):
    await site.shows(order(extra=f"<div>{'word ' * 50_000}</div>"))
    await watch.start(areas=[{"name": "All", "selector": None}])
    assert (await watch.check()).shortened is True
    await site.shows(order())
    assert (await watch.check()).shortened is False


async def test_a_text_with_characters_that_cannot_be_saved(watch, site):
    await site.shows("<p id=date></p><p id=status>x</p><script>date.textContent = 'a\\0b\\ud83d'</script>")
    await watch.start()
    assert texts(await watch.check())[0] == "ab"


async def test_knows_which_areas_are_missing(watch, site):
    await site.shows(order())
    await watch.start()
    now = await watch.check()
    await site.shows('<p id="date">14 January</p>')
    now = await watch.check()
    assert now.missing_areas == [now.areas[1].id]
    await site.shows(order())
    assert (await watch.check()).missing_areas == []


async def test_another_page_starts_with_another_picture(watch, site, db, clock):
    await site.shows(order())
    await watch.start()
    first = (await watch.check()).picture_id
    await service.change(db, watch.id, WatchChange(url=f"{site.url}?2"), clock())
    await db.commit()
    await watch.check()
    assert (await watch.now()).picture_id not in (None, first)


async def test_a_change_knows_its_description(watch, site, db):
    await site.shows(order())
    await watch.start()
    await watch.check()
    await site.shows(order("2 February"))
    await watch.check()
    assert (await db.scalar(select(Change.description))) == "Date: 14 January → 2 February"


# When things happen at the same time


@pytest.mark.parametrize("meanwhile", ["edit", "pause", "delete"])
async def test_a_watch_changed_during_its_check_saves_nothing(
    watch, site, checks, sessions, clock, meanwhile, db
):
    await site.shows(order())
    await watch.start()
    await watch.check()
    await site.shows(order("2 February"))
    job = await watch.take()
    visit = checks._visit

    async def interrupted(*args, **options):
        snapshot = await visit(*args, **options)
        async with sessions.begin() as other:
            if meanwhile == "edit":
                await service.change(other, watch.id, WatchChange(name="New name"), clock())
            elif meanwhile == "pause":
                await service.pause(other, watch.id)
            else:
                await service.delete(other, watch.id)
        checks._visit = visit
        return snapshot

    checks._visit = interrupted
    await checks.run(job)
    assert await watch.changes() == []
    assert await count(db, Job) == (1 if meanwhile == "edit" else 0)
    if meanwhile != "delete":
        assert texts(await watch.now()) == ["14 January", "Confirmed"]


async def test_a_check_that_took_too_long_saves_nothing(watch, site, checks, clock, sessions):
    await site.shows(order())
    await watch.start()
    await watch.check()
    await site.shows(order("2 February"))
    slow = await watch.take()
    clock.advance(minutes=3)
    async with sessions.begin() as db:
        fast = await queue.take(db, clock(), PAGES)
    await checks.run(slow)
    assert await watch.changes() == []
    await checks.run(fast)
    assert len(await watch.changes()) == 1


async def test_a_stopped_browser_is_tried_again(watch, site, checks, monkeypatch):
    await site.shows(order())
    await watch.start()

    async def stopped():
        raise PageError("browser_stopped")

    with monkeypatch.context() as patch:
        patch.setattr(checks.chrome, "browser", stopped)
        now = await watch.check()
        assert (now.problem, now.last_checked_at) == (None, None)
        await watch.check()
        now = await watch.check()  # the third time, something is really wrong
        assert (now.problem, now.failures) == ("browser_stopped", 1)
    now = await watch.check()
    assert (now.problem, texts(now)) == (None, ["14 January", "Confirmed"])


async def test_the_next_check_follows_the_account_time_zone(watch, site, db, signed_in, clock):
    await site.shows(order())
    await watch.start(active_from="08:00", active_to="09:00")  # in Paris, one hour ahead of UTC
    await watch.check()
    due = clock() + await watch.next_in()
    assert (due.hour, due.minute) == (7, 0)


async def test_two_checks_at_once(watch, site, checks, db):
    await site.shows(order())
    await watch.start()
    one = await watch.take()
    first, id = watch.id, watch.id
    await watch.start()
    two = await watch.take()
    await asyncio.gather(checks.run(one), checks.run(two))
    for watch_id in (first, id, watch.id):
        assert texts(await db.get(Watch, watch_id, populate_existing=True)) == ["14 January", "Confirmed"]
