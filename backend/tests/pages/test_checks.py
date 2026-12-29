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
from app.changes.models import Change, ChangedText
from app.checks.run import Checks
from app.jobs import queue
from app.jobs.models import Job
from app.jobs.queue import PAGES
from app.pages import shots
from app.pages.loading import PageError
from app.pictures import store
from app.pictures.compare import is_another
from app.pictures.models import Picture
from app.watches import service
from app.watches.models import Area, Watch
from app.watches.schemas import WatchChange, WatchIn
from tests.pictures.photos import BLUE, RED, jpeg, product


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
    monkeypatch.setattr("app.checks.saving.tell", tell)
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


# Each part has its own rule


def area(rule, wanted=None, selector="#x", **more):
    return {"name": "It", "selector": selector, "exact": True, "rule": rule, "wanted": wanted, **more}


def inside(html):
    return f'<main><h1>Shop</h1><div id="x">{html}</div><p>Contact</p></main>'


def flats(*names):
    return "<ul>" + "".join(f"<li>{name}</li>" for name in names) + "</ul>"


SHOE = '<img src="/picture/shoe?sig={}" width="90" height="90">'


@pytest.mark.parametrize(
    ("rule", "wanted", "first", "quiet", "loud", "sentence"),
    [
        ("contains", "sale", "Shoes", "New shoes", "Big Sale", "It: “sale” is there now"),
        ("lacks", "sold out", "Sold out", "Sold  Out!", "Buy now", "It: “sold out” isn't there any more"),
        ("above", "10", "9 left", "9 of them left", "12 left", "It: 9 of them left → 12 left, above 10"),
        ("added", None, flats("A", "B"), flats("B"), flats("C", "A", "B"), "New in It: “C”"),
        ("word", "roof", flats("A"), flats("B", "A"), flats("C, roof", "A"), "New in It: “C, roof”"),
        (
            "picture",
            None,
            "x" + SHOE,
            "y" + SHOE,
            SHOE + SHOE.replace("shoe", "hat"),
            "A picture appeared in It",
        ),
        ("appears", None, "", " ", "3 March", "New in It: “3 March”"),
        ("gone", None, SHOE, "Now with a text", "", "It is gone"),
    ],
)
async def test_each_rule_from_page_to_change(watch, site, db, rule, wanted, first, quiet, loud, sentence):
    await site.shows(inside(first.replace("{}", "1")))
    await watch.start(areas=[area(rule, wanted)])
    assert (await watch.check()).problem is None
    await site.shows(inside(quiet.replace("{}", "2")))
    now = await watch.check()
    assert await watch.changes() == []
    assert (now.problem, now.failures) == (None, 0)
    await site.shows(inside(loud.replace("{}", "3")))
    await watch.check()
    await watch.check()
    assert (await db.scalars(select(Change.description))).all() == [sentence]


async def test_a_price_goes_up_and_down(watch, site, db):
    await site.shows(inside("€50.00"))
    await watch.start(areas=[area("below", "45")])
    for price in ("50", "44", "43", "46", "44"):
        await site.shows(inside(f"€{price}.00"))
        await watch.check()
    changes = (
        await db.scalars(select(Change).order_by(Change.found_at).options(selectinload(Change.texts)))
    ).all()
    assert [change.texts[0].decides for change in changes] == ["yes", "no", "no", "yes"]
    assert changes[2].texts[0].reason == "€46.00 isn't below 45"


async def test_a_list_that_loads_half_once(watch, site):
    entries = [f"Entry {n}" for n in range(20)]
    await site.shows(inside(flats(*entries)))
    await watch.start(areas=[area("added")])
    for shown in (20, 10, 0, 20):
        await site.shows(inside(flats(*entries[:shown])))
        assert (await watch.check()).problem is None
    assert await watch.changes() == []


async def test_moved_is_a_problem_and_gone_is_a_change(watch, site, db):
    order = "<button>Order</button>"
    selector = "main > button:nth-of-type(1):nth-last-of-type(1)"
    await site.shows(f"<main><p>a</p>{order}</main>")
    await watch.start(areas=[area("gone", selector=selector)])
    await watch.check()
    for moved in (f"<main><p>a</p><button>New</button>{order}</main>", "<section>Another page</section>"):
        await site.shows(moved)
        now = await watch.check()
        assert (now.problem, now.areas[0].now) == ("area_missing", "There: Order")
    assert await watch.changes() == []
    await site.shows("<main><p>a</p></main>")
    now = await watch.check()
    assert (now.problem, now.areas[0].now) == (None, "Not there")
    await site.shows(f"<main><p>a</p>{order}</main>")
    await watch.check()
    found = await db.scalars(select(Change.description).order_by(Change.found_at))
    assert found.all() == ["It is gone", "It is back"]


async def test_waiting_for_something_that_is_not_there_yet(watch, site, db):
    await site.shows(inside(""))
    await watch.start(areas=[{"name": "Banner", "selector": ".banner", "rule": "gone"}])
    now = await watch.check()
    assert (now.problem, now.areas[0].now) == (None, "Not there")
    await site.shows(inside('<p class="banner">On hold</p>'))
    await watch.check()
    assert (await db.scalar(select(Change.description))) == "Banner is there now"


async def test_an_edit_during_a_check_starts_the_part_over(watch, site, checks, sessions, clock):
    await site.shows(inside(flats("A")))
    await watch.start(areas=[area("added")])
    now = await watch.check()
    await site.shows(inside(flats("B")))
    job, visit = await watch.take(), checks._visit

    async def interrupted(*args, **options):
        snapshot = await visit(*args, **options)
        async with sessions.begin() as other:
            areas = [area("word", "x", id=now.areas[0].id)]
            await service.change(other, watch.id, WatchChange.model_validate({"areas": areas}), clock())
        checks._visit = visit
        return snapshot

    checks._visit = interrupted
    await checks.run(job)
    edited = (await watch.now()).areas[0]
    assert (edited.rule, edited.text, edited.known) == ("word", None, None)
    assert (await watch.check()).areas[0].text == "B"
    assert await watch.changes() == []


async def test_watches_from_before_there_were_rules_go_on(watch, site, sessions):
    await site.shows(order())
    await watch.start(may_disappear=True)
    await watch.check()
    async with sessions.begin() as db:
        await db.execute(update(Area).values(known=None))  # as the migration leaves them
    await watch.check()
    assert await watch.changes() == []
    async with sessions.begin() as db:
        await db.execute(update(Area).values(known=None))
    await site.shows(order("2 February"))
    await watch.check()
    assert await watch.changes() == [[("Date", "14 January", "2 February")]]


async def test_an_entry_that_is_taken_off_a_list(watch, site, db):
    await site.shows(inside(flats("Mill Lane 12", "Harbour 3", "Park Road 9")))
    await watch.start(areas=[area("gone", selector="#x > ul > li:nth-of-type(2)")])
    await watch.check()
    await site.shows(inside(flats("New Street 1", "Mill Lane 12", "Harbour 3", "Park Road 9")))
    now = await watch.check()
    assert (now.problem, now.areas[0].now) == (None, "There: Harbour 3")
    await site.shows(inside(flats("New Street 1", "Mill Lane 12", "Park Road 9")))
    now = await watch.check()
    assert (now.problem, now.areas[0].now) == (None, "Not there")
    await watch.check()
    await site.shows(inside(flats("Harbour 3", "New Street 1", "Mill Lane 12", "Park Road 9")))
    await watch.check()
    found = await db.scalars(select(Change.description).order_by(Change.found_at))
    assert found.all() == ["It is gone", "It is back"]


async def test_a_button_that_only_its_style_hides(watch, site, db):
    """The quick way loads no styles, so it would never know."""
    await site.shows(".sold { display: none }", name=f"{site.name}-css", headers={"content-type": "text/css"})
    html = f'<link rel="stylesheet" href="/page/{site.name}-css"><main><button id="x" class="{{}}">Order</button></main>'
    await site.shows(html.format(""))
    await watch.start(areas=[area("gone")])
    assert (await watch.check()).loads_quickly is not True
    await site.shows(html.format("sold"))
    await watch.check()
    assert (await db.scalars(select(Change.description))).all() == ["It is gone"]


# Getting the page ready first


def tap(words, tag="button", **more):
    return {"do": "tap", "path": [{"selector": "#nowhere"}], "tag": tag, "words": words, "label": ""} | more


def popup(name="taps", words="No thanks", more=""):
    style = "position:fixed;inset:0;background:#fff;z-index:9"
    gone = "this.closest('.pop').remove()"
    return f'<div class="pop" style="{style}"><button onclick="{more}{gone}">{words}</button></div>'


LATE = """<script>setTimeout(() => document.body.insertAdjacentHTML('beforeend', `{}`), 2500)</script>"""


@pytest.mark.parametrize("kind", ["always", "late", "every second visit", "never"])
async def test_a_popup_never_causes_a_change(watch, site, clock, kind):
    html = order()
    with_popup = html + (LATE.format(popup()) if kind == "late" else popup())
    second = {"second": html} if kind == "every second visit" else {}
    await site.shows(html if kind == "never" else with_popup, **second)
    whole = [{"name": "All", "selector": None, "rule": "changes"}]
    await watch.start(areas=whole, steps=[tap("No thanks", needed=False)])
    for _ in range(3):
        now = await watch.check()
        assert (now.problem, now.areas[0].text) == (None, "Order\n14 January\nConfirmed")
    assert await watch.changes() == []
    assert set(now.steps_used) == (set() if kind == "never" else {"0"})
    assert now.loads_quickly is not True


async def test_a_list_behind_show_more(watch, site, db):
    def page(*entries, button="Show more"):
        rest = "".join(f"<li>{entry}</li>" for entry in entries)
        show = f"document.querySelector('ul').innerHTML += '{rest}'; this.remove()"
        return f'<main><ul id="x"><li>A</li></ul><button onclick="{show}">{button}</button></main>'

    await site.shows(page("B"))
    await watch.start(areas=[area("added")], steps=[tap("Show more")])
    assert (await watch.check()).areas[0].text == "A\nB"
    await site.shows(page("B", "C"))
    await watch.check()
    await site.shows(page("B", "C", button="Order now"))
    now = await watch.check()
    assert (now.problem, now.problem_detail, now.areas[0].text) == ("step_failed", "Show more", "A\nB\nC")
    await site.shows(page("B", "C"))
    assert (await watch.check()).problem is None
    assert (await db.scalars(select(Change.description))).all() == ["New in It: “C”"]


async def test_a_list_that_only_loads_by_scrolling(watch, site):
    more = "if (n < 2) { n++; x.insertAdjacentHTML('beforeend', `<p style=height:900px>part ${n}</p>`) }"
    script = f"<script>let n = 0; onscroll = () => {{ {more} }}</script>"
    await site.shows(f'<div id="x"><p style="height:1500px">start</p></div>{script}')
    await watch.start(areas=[area("changes")], steps=[{"do": "scroll"}])
    assert (await watch.check()).areas[0].text == "start\npart 1\npart 2"


@pytest.mark.parametrize("loading", ["automatic", "browser"])
async def test_an_advert_that_is_hidden(watch, site, loading):
    advert = '<div class="ad-slot">Buy {}</div>'
    hide = {
        "do": "hide",
        "selector": "div.ad-slot",
        "tag": "div",
        "id": "",
        "classes": ["ad-slot"],
        "words": "Buy",
    }
    await site.shows(order(extra=advert.format("shoes")), second=order(extra=advert.format("hats")))
    whole = [{"name": "All", "selector": None, "rule": "changes"}]
    await watch.start(areas=whole, steps=[hide], loading=loading)
    for _ in range(3):
        now = await watch.check()
        assert now.areas[0].text == "Order\n14 January\nConfirmed"
    assert await watch.changes() == []
    assert now.loads_quickly is (True if loading == "automatic" else None)


@pytest.fixture
def careful(watch, site):
    """A watch with a tap that may only be done once in a check."""

    async def careful(html, *more, **settings):
        await site.shows(html)
        steps = [tap("Order now", careful=True), *more]
        await watch.start(steps=steps, **settings)

    return careful


def risky(site, rest):
    return f'<button onclick="{site.tapped()}">Order now</button>{rest}'


async def test_a_careful_tap_happens_once_and_a_doubt_is_believed_the_second_time(careful, watch, site):
    await careful(risky(site, order()))
    await watch.check()
    assert await site.count() == 1
    await site.shows(risky(site, '<p id="status">Confirmed</p>'))
    now = await watch.check()  # the date is gone, and it can't look again
    assert (await site.count(), now.problem, now.doubtful) == (2, None, True)
    assert texts(now) == ["14 January", "Confirmed"]
    now = await watch.check()
    assert (await site.count(), now.problem, now.doubtful) == (3, "area_missing", False)
    await site.shows(risky(site, order()))
    now = await watch.check()
    assert (await site.count(), now.problem) == (4, None)


async def test_a_careful_tap_and_a_later_step_that_fails(careful, watch, site):
    await careful(risky(site, order()), tap("Show more"))
    now = await watch.check()
    assert (await site.count(), now.problem) == (1, "step_failed")


async def test_a_careful_tap_and_a_checker_that_died(careful, watch, site, sessions, clock, checks):
    await careful(risky(site, order()))
    await watch.take()  # and then nothing more is heard
    clock.advance(minutes=3)
    async with sessions.begin() as db:
        job = await queue.take(db, clock(), PAGES)
    assert job.tries == 2
    await checks.run(job)
    assert (await site.count(), (await watch.now()).problem) == (0, "browser_stopped")
    assert (await watch.check()).problem is None
    assert await site.count() == 1


async def test_steps_do_not_change_what_watches_without_them_do(watch, site):
    await site.shows(order())
    await watch.start()
    await watch.check()
    before = await site.visits()
    await watch.check()
    assert await site.visits() - before == 1


async def test_a_part_inside_of_something_hidden_is_still_watched(watch, site):
    advert = '<div class="ad-slot">Buy <b id="x">5</b> shoes</div>'
    hide = {
        "do": "hide",
        "selector": "div.ad-slot",
        "tag": "div",
        "id": "",
        "classes": ["ad-slot"],
        "words": "Buy",
    }
    await site.shows(f"<main>{advert}</main>")
    await watch.start(areas=[area("changes")], steps=[hide, {"do": "scroll"}])
    assert (await watch.check()).areas[0].text == "5"


# How a part looks


@pytest.fixture
def seeing(monkeypatch, watch):
    """A watch of how a part looks. It gives the sentences and problems of checks."""
    monkeypatch.setattr(shots, "WAITS", (1, 1.5, 1, 1.5))
    monkeypatch.setattr(shots, "LOADED_WITHIN", 2)

    class Seeing:
        async def start(self, *areas, **settings):
            await watch.start(areas=list(areas) or [LOOKS], **settings)
            return await self.check()

        async def check(self, times=1):
            """The problem, or what is told."""
            result = []
            for _ in range(times):
                before = await count(watch.db, Change)
                self.now = await watch.check()
                told = await watch.db.scalars(select(Change.description).order_by(Change.found_at))
                result += [self.now.problem or told.all()[before:]]
            return result if times > 1 else result[0]

    return Seeing()


LOOKS = {"name": "Banner", "selector": "#x", "exact": True, "rule": "looks", "wanted": "clearly"}
IMAGE = LOOKS | {"name": "Product", "rule": "replaced", "wanted": None}


def banner(colour="#def", more="", inside="Winter sale"):
    style = f"width:600px;height:300px;background:{colour}"
    return f'<body style="margin:0"><h1>Shop</h1><div id="x" style="{style}">{inside}</div>{more}'


async def test_the_same_image_with_a_new_address_size_and_quality(seeing, site, db, tmp_path):
    def shown(address, more=""):
        return f'<h1>Shop</h1><img id="x" src="{address}" width="300">{more}'

    red, blue = product(RED), product(BLUE)
    await site.shows(shown(await site.has_picture(jpeg(red))))
    assert await seeing.start(IMAGE) == []
    label = '<b style="position:absolute;left:20px;top:90px;background:red">-20%</b>'
    await site.shows(shown(await site.has_picture(jpeg(red, 40, (400, 300)), "new") + "?sig=2", label))
    assert await seeing.check() == []
    first = seeing.now.areas[0].picture_id
    await site.shows(shown(await site.has_picture(jpeg(blue), "other")))
    assert await seeing.check(2) == [["Product is different"], []]
    (text,) = (await db.scalars(select(ChangedText))).all()
    assert (text.before_picture_id, text.after_picture_id) == (first, seeing.now.areas[0].picture_id)
    assert text.places == []
    before, after = [store.path(id).read_bytes() for id in (first, text.after_picture_id)]
    assert is_another(before, after) and not is_another(after, jpeg(blue))


async def test_a_box_over_a_banner(seeing, site, db):
    await site.shows(banner())
    box = {"name": "Box", "selector": None, "box": [100, 100, 400, 200], "rule": "looks", "wanted": "clearly"}
    assert await seeing.start(box, LOOKS) == []
    await site.shows(banner(inside='<i style="display:block;width:300px;height:150px;background:red">'))
    assert await seeing.check(2) == [["Box looks different (28%) and 1 more"], []]
    change = await db.scalar(select(Change).options(selectinload(Change.texts)))
    assert change.before_picture_id and change.after_picture_id
    picture = await db.get(Picture, change.after_picture_id)
    assert picture.boxes[str(seeing.now.areas[0].id)][2:] == [400, 200]
    ((x, y, width, _),) = change.texts[0].places
    assert (x, y) == (0, 0) and abs(width - 200) <= 8


async def test_a_box_below_the_end_of_the_page(seeing, site):
    box = LOOKS | {"selector": None, "box": [0, 1500, 400, 200]}
    await site.shows(banner(more='<div style="height:1500px"></div>'))
    assert await seeing.start(box) == []
    await site.shows(banner())
    assert await seeing.check() == "area_missing"
    assert seeing.now.missing_areas == [seeing.now.areas[0].id]


async def test_an_advert_that_is_another_one_each_time(seeing, site):
    advert = '<div class="ad-slot" style="width:300px;height:250px;background:{}">Buy!</div>'
    first, second = (banner(inside=advert.format(colour)) for colour in ("red", "blue"))
    await site.shows(first, second=second)
    assert await seeing.start() == "part_moves"
    assert seeing.now.problem_detail == "Banner"
    assert await seeing.check(2) == ["part_moves"] * 2
    hide = {
        "do": "hide",
        "selector": "div.ad-slot",
        "tag": "div",
        "id": "",
        "classes": ["ad-slot"],
        "words": "",
    }
    await seeing.start(steps=[hide])
    assert await seeing.check(2) == [[], []]


async def test_a_page_without_its_styles_once(seeing, site):
    await site.shows(banner())
    assert await seeing.start() == []
    if await site.visits() % 2:
        await seeing.check()  # so that the next visit is an odd one, which gets the first of the two
    await site.shows(banner("red", inside=""), second=banner())
    assert await seeing.check() == []


async def test_a_popup_over_the_picture(seeing, site, db):
    price = LOOKS | {"name": "Price", "selector": "#p", "rule": "changes", "wanted": None}

    def page(price, more=""):
        return banner(more=f'<p id="p">{price}</p><p>{"Something to read. " * 30}</p>{more}')

    await site.shows(page("10"))
    assert await seeing.start(LOOKS, price) == []
    await site.shows(page("9", popup()))
    assert await seeing.check() == "part_covered"
    assert (seeing.now.problem_detail, seeing.now.missing_areas) == ("Banner", [])
    assert await count(db, Change) == 1  # the price
    assert await seeing.start(LOOKS, price, steps=[tap("No thanks", needed=False)]) == []
    assert await seeing.check() == []


async def test_a_cookie_bar_that_was_there_when_it_was_chosen(seeing, site):
    bar = '<div style="position:fixed;left:0;right:0;top:100px;height:200px;background:#222">Cookies</div>'
    await site.shows(banner(more=f"<p>{'Something to read. ' * 30}</p>{bar}"))
    assert await seeing.start() == []
    await site.shows(banner(more=f"<p>{'Something to read. ' * 30}</p>"))
    assert await seeing.check(2) == [[], []]
    await site.shows(banner("red", more=f"<p>{'Something to read. ' * 30}</p>"))
    assert await seeing.check() == ["Banner looks different (100%)"]


async def test_a_picture_that_does_not_load(seeing, site):
    address = await site.has_picture(jpeg(product(RED)))
    await site.shows(f'<img id="x" src="{address}" width="400" height="300">')
    assert await seeing.start(IMAGE, LOOKS) == []
    await site.has_picture(jpeg(product(RED)), misses=1)
    assert await seeing.check() == []
    await site.has_picture(jpeg(product(RED)), misses=99)
    assert await seeing.check() == "not_loaded"
    assert seeing.now.problem_detail == "Product, Banner"
    await site.has_picture(jpeg(product(BLUE)))
    assert await seeing.check() == ["Product is different and 1 more"]


async def test_the_file_of_the_starting_picture_is_gone(seeing, site):
    await site.shows(banner())
    await seeing.start()
    store.path(seeing.now.areas[0].picture_id).unlink()
    await site.shows(banner("red"))
    assert await seeing.check() == []
    await site.shows(banner("blue"))
    assert await seeing.check() == ["Banner looks different (100%)"]


async def test_how_often_the_page_is_loaded(seeing, site):
    await site.shows(banner())
    loads = []
    for colour in ("#def", "#def", "red", "red"):
        before = await site.visits()
        await site.shows(banner(colour))
        await (seeing.check() if loads else seeing.start())
        loads.append(await site.visits() - before)
    assert loads == [2, 1, 2, 1]


async def test_a_careful_tap_and_a_new_look(seeing, site):
    await site.shows(risky(site, banner()))
    steps = [tap("Order now", careful=True)]
    assert await seeing.start(steps=steps) == []
    assert (seeing.now.doubtful, seeing.now.areas[0].picture_id) == (True, None)
    assert await seeing.check() == []
    assert seeing.now.areas[0].picture_id
    await site.shows(risky(site, banner("red")))
    assert await seeing.check(2) == [[], ["Banner looks different (100%)"]]
    assert await site.count() == 4


async def test_old_pictures_go_and_a_starting_picture_is_kept(seeing, site, db, tmp_path):
    await site.shows(banner())
    await seeing.start()
    files = {file.stem for file in tmp_path.iterdir()}
    assert files == {str(seeing.now.picture_id), str(seeing.now.areas[0].picture_id)}
    kept = seeing.now.areas[0].picture_id
    await seeing.check()
    assert seeing.now.areas[0].picture_id == kept
    # What was in the way is gone, so the picture is another one, without a change.
    await db.execute(update(Area).values(known={"browser": "0", "covered": {"div.popup": 20}}))
    await db.commit()
    await seeing.check()
    assert seeing.now.areas[0].picture_id != kept
    files = {file.stem for file in tmp_path.iterdir()}
    assert files == {str(seeing.now.picture_id), str(seeing.now.areas[0].picture_id)}


async def test_an_edit_during_a_check_keeps_no_picture(seeing, watch, site, sessions, clock, monkeypatch, db):
    await site.shows(banner())
    await seeing.start()

    async def then_edited(*args, **options):
        raise AssertionError("it was edited, so nothing may be saved")

    looking = watch.checks._look

    async def interrupted(*args, **options):
        result = await looking(*args, **options)
        monkeypatch.setattr(store, "save", then_edited)
        async with sessions.begin() as other:
            now = await other.get(Watch, watch.id)
            areas = [LOOKS | {"id": now.areas[0].id, "wanted": "very"}]
            await service.change(other, watch.id, WatchChange.model_validate({"areas": areas}), clock())
        return result

    monkeypatch.setattr(watch.checks, "_look", interrupted)
    await site.shows(banner("red"))
    now = await watch.check()
    assert (now.areas[0].picture_id, now.areas[0].known, await count(db, Change)) == (None, None, 0)


async def test_a_photo_in_a_banner_that_does_not_load(seeing, site):
    address = await site.has_picture(jpeg(product(RED)))
    html = banner(inside=f'<img src="{address}" width="300" height="240">')
    await site.shows(html)
    assert await seeing.start() == []
    await site.has_picture(jpeg(product(RED)), misses=99)
    assert await seeing.check() == "not_loaded"
    await site.has_picture(jpeg(product(RED)))
    assert await seeing.check() == []


async def test_a_careful_tap_and_an_advert_that_is_another_one_each_time(seeing, watch, site, db):
    """What the check before has seen is what this one has to find again."""
    advert = """<script>x.style.background = `hsl(${Math.random() * 360} 90% 50%)`</script>"""
    await site.shows(risky(site, banner()))
    steps = [tap("Order now", careful=True)]
    await seeing.start(steps=steps)
    assert await seeing.check() == []
    assert seeing.now.areas[0].picture_id
    await site.shows(risky(site, banner(more=advert)))
    found = await seeing.check(4)
    assert found == [[], "part_moves", "part_moves", "part_moves"]  # the problem stays while it's in doubt
    assert await count(db, Change) == 0
    await site.shows(risky(site, banner()))
    assert await seeing.check() == []
    assert (seeing.now.areas[0].doubted, seeing.now.areas[0].doubted_picture_id) == (None, None)
    used = {seeing.now.picture_id, seeing.now.areas[0].picture_id}
    assert set(await db.scalars(select(Picture.id))) == used
