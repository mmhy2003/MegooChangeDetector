import asyncio
import io
import json
from datetime import timedelta

import pytest
from PIL import Image
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy.orm import selectinload

from app.ai.jobs import Judging
from app.changes.models import Change, ChangedText
from app.fetching.checks import ApiChecks
from app.fetching.client import ApiError, Raw
from app.jobs import queue
from app.jobs.models import Job
from app.pages.shots import Shot
from app.pictures import store
from app.watches import service
from app.watches.models import Watch
from app.watches.schemas import WatchChange, WatchIn
from tests.ai.conftest import add_model, asked, asker, container, model, says, try_models  # noqa: F401

KEY = {"headers": [{"name": "X-Key", "value": "SECRET-KEY-1"}]}
ORDER = [{"name": "orders"}, {"by": "id", "is": "4821"}]
STATE = {"name": "State", "path": [*ORDER, {"name": "state"}]}
TOTAL = {"name": "Total", "path": [{"name": "total"}]}
NEW = {"name": "Orders", "path": [{"name": "orders"}], "rule": "added"}
EVERYTHING = {"name": "Everything", "path": []}


def order(id=4821, state="new", **more):
    return {"id": id, "state": state} | more


def shop(*orders, total=3, **more):
    return {"total": total, "orders": list(orders)} | more


class Fetcher:
    """Gives one answer after another, and the last one again and again."""

    def __init__(self):
        self.answers, self.asked = [], []

    async def fetch(self, request):
        self.asked.append(request)
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        return Raw(answer.encode() if isinstance(answer, str) else json.dumps(answer).encode())


@pytest.fixture
def sessions(db):
    return async_sessionmaker(db.bind, expire_on_commit=False)


class Watching:
    """A watch of an API, and what happened to it."""

    def __init__(self, db, clock, sessions):
        self.db, self.clock, self.sessions, self.fetcher = db, clock, sessions, Fetcher()
        self.checks = ApiChecks(sessions, self.fetcher, clock, {}, wait=0)

    async def start(self, *areas, **settings):
        areas = [{"selector": None} | area for area in areas]
        body = {"kind": "api", "url": "https://api.example/x", "name": "Shop", "areas": areas, "request": KEY}
        self.id = (await service.create(self.db, WatchIn.model_validate(body | settings), self.clock())).id
        await self.db.commit()

    async def take(self):
        self.clock.advance(minutes=1)
        async with self.sessions.begin() as db:
            await db.execute(update(Job).where(Job.taken_by.is_(None)).values(run_at=self.clock()))
        async with self.sessions.begin() as db:
            return await queue.take(db, self.clock(), queue.FETCHES)

    async def check(self, *answers):
        """How often it was fetched is in `self.fetcher.asked`."""
        self.fetcher.answers, self.fetcher.asked = list(answers), []
        await self.checks.run(await self.take())
        return await self.now()

    async def now(self):
        async with self.sessions() as db:
            return await db.get(Watch, self.id)

    async def changes(self):
        async with self.sessions() as db:
            query = select(Change).order_by(Change.found_at).options(selectinload(Change.texts))
            return [[t.said or f"{t.before} → {t.after}" for t in c.texts] for c in await db.scalars(query)]


@pytest.fixture
def watch(db, clock, sessions):
    return Watching(db, clock, sessions)


async def test_the_first_check(watch):
    await watch.start(STATE, TOTAL, EVERYTHING)
    now = await watch.check(shop(order()))
    everything = "total: 3\norders: [(id: 4821, state: new)]"
    assert [area.text for area in now.areas] == ["new", "3", everything]
    assert [area.told for area in now.areas] == ["new", "3", everything]
    assert now.shape == {"kind": "group", "names": ["total", "orders"], "error": False}
    assert (now.problem, now.last_checked_at, now.picture_id) == (None, watch.clock(), None)
    assert (await watch.changes(), len(watch.fetcher.asked)) == ([], 1)
    assert watch.fetcher.asked[0].headers == [("X-Key", "SECRET-KEY-1")]
    assert (await watch.db.scalar(select(Job.run_at))) - watch.clock() == timedelta(hours=1)


async def test_a_new_entry_at_the_top(watch):
    await watch.start(STATE, NEW | {"new_by": "id"})
    await watch.check(shop(order()))
    await watch.check(shop(order(4822, "paid"), order()))
    assert await watch.changes() == [["New in Orders: “id: 4822, state: paid”"]]
    assert len(watch.fetcher.asked) == 1  # nothing is gone, so there's no doubt


async def test_the_state_of_an_entry_changes(watch):
    await watch.start(STATE, NEW | {"new_by": "id"})
    await watch.check(shop(order()))
    now = await watch.check(shop(order(state="shipped")))
    assert await watch.changes() == [["new → shipped"]]
    assert now.areas[0].text == "shipped"


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ('{"a": 1249.50, "b": 1000}', '{"a": 1249.5, "b": 1e3}'),
        ('{"a": 1, "b": {"c": 1, "d": 2}}', '{"b": {"d": 2, "c": 1}, "a": 1}'),
        ('{"a": "x  y", "b": 1}', '{"a": " x y ", "b": 1}'),
    ],
)
async def test_no_change(watch, before, after):
    a, b = ({"name": name, "path": [{"name": name}]} for name in "ab")
    await watch.start(a, b, EVERYTHING)
    texts = [area.text for area in (await watch.check(before)).areas]
    for _ in range(2):  # what it's compared with stays, too
        assert [area.text for area in (await watch.check(after)).areas] == texts
    assert await watch.changes() == []


async def test_a_number_in_json_is_never_unclear(watch):
    await watch.start(TOTAL | {"rule": "below", "wanted": "1000"})
    await watch.check('{"total": 1500}')
    await watch.check('{"total": 1.299}')
    assert await watch.changes() == [["Total: 1500 → 1.299, below 1000"]]


async def test_a_number_with_an_exponent(watch):
    await watch.start(TOTAL | {"rule": "above", "wanted": "500"})
    await watch.check('{"total": 1e1}')
    await watch.check('{"total": 1.5e3}')
    assert await watch.changes() == [["Total: 10 → 1500, above 500"]]


async def test_becomes_true(watch):
    await watch.start({"name": "In stock", "path": [{"name": "stock"}], "rule": "becomes", "wanted": "true"})
    for stock in (False, True, True, None, True):
        await watch.check({"stock": stock})
    assert await watch.changes() == [["In stock is true now"]] * 2


GONE = [shop(order(1)), shop(order(state=None)), shop({"id": 4821}), shop()]


@pytest.mark.parametrize("answer", GONE)
async def test_looks_twice(watch, answer):
    for area in (STATE, STATE | {"may_disappear": True}, STATE | {"rule": "gone"}):
        await watch.start(
            area, url=f"https://api.example/{area.get('rule')}", request=KEY | {"method": "POST"}
        )
        await watch.check(shop(order()))
        now = await watch.check(answer, shop(order()))
        assert (len(watch.fetcher.asked), watch.fetcher.asked[1].method) == (2, "POST")
        assert (now.problem, await watch.changes()) == (None, [])
        await service.delete(watch.db, watch.id)
        await watch.db.commit()


@pytest.mark.parametrize("answer", GONE)
async def test_something_disappears_and_comes_back(watch, answer):
    await watch.start(STATE | {"rule": "gone"})
    await watch.check(shop(order()))
    await watch.check(answer)
    await watch.check(shop(order()))
    assert await watch.changes() == [["State is gone"], ["State is back"]]


async def test_the_list_is_gone_too(watch):
    for more in ({}, {"rule": "gone"}, {"may_disappear": True}):
        await watch.start(STATE | more, url=f"https://api.example/{len(more)}{more.get('rule')}")
        await watch.check(shop(order()))
        now = await watch.check({"total": 3})
        assert (now.problem, now.problem_detail) == ("value_missing", "State")
        assert now.missing_areas == [now.areas[0].id]
        assert (await watch.changes(), now.areas[0].text) == ([], "new")
        await service.delete(watch.db, watch.id)
        await watch.db.commit()


async def test_an_entry_that_leaves_the_list(watch):
    await watch.start(STATE, TOTAL)
    await watch.check(shop(order()))
    now = await watch.check(shop(order(1), total=4))
    assert (now.problem, now.problem_detail) == ("entry_missing", "State")
    assert await watch.changes() == [["3 → 4"]]  # the others are still compared
    now = await watch.check(shop(order(state="back")))
    assert now.problem is None
    assert await watch.changes() == [["3 → 4"], ["new → back", "4 → 3"]]


async def test_an_entry_that_may_leave_the_list(watch):
    await watch.start(STATE | {"may_disappear": True})
    await watch.check(shop(order()))
    now = await watch.check(shop())
    assert (now.problem, now.areas[0].text) == (None, "")
    assert await watch.changes() == [["new → "]]


NOT_ANSWERS = [
    (ApiError("site_error", "500"), "site_error"),
    ("<h1>Sorry</h1>", "not_json"),
    ('{"total": 3, "orders": [', "not_json"),
    ({"error": "Something went wrong"}, "api_error"),
    (shop(errors=[{"message": "x"}]), "api_error"),
    ([shop()], "another_shape"),
    ({"message": "Sorry"}, "another_shape"),
]


@pytest.mark.parametrize(("answer", "code"), NOT_ANSWERS)
async def test_never_a_change(watch, answer, code):
    top = {"name": "Top", "path": [{"name": "orders"}], "rule": "gone"}
    await watch.start(EVERYTHING, STATE | {"may_disappear": True}, top, NEW, TOTAL | {"rule": "gone"})
    before = await watch.check(shop(order()))
    now = await watch.check(answer)
    assert (now.problem, now.missing_areas) == (code, [])
    assert [(a.text, a.known) for a in now.areas] == [(a.text, a.known) for a in before.areas]
    assert (now.shape, await watch.changes()) == (before.shape, [])
    # What follows is compared with what was there before.
    now = await watch.check(shop(order(state="paid")))
    assert (now.problem, len(await watch.changes())) == (None, 1)


async def test_an_error_at_the_first_check(watch):
    await watch.start(TOTAL)
    now = await watch.check({"error": "Too many requests"})
    assert (now.problem, now.shape) == ("value_missing", None)
    now = await watch.check(shop())
    assert (now.problem, now.areas[0].text, await watch.changes()) == (None, "3", [])


async def test_an_error_at_the_first_check_of_what_was_chosen(watch):
    await watch.start(EVERYTHING)
    shape = {"kind": "group", "names": ["total", "orders"], "error": False}  # as it was when it was chosen
    await watch.db.execute(update(Watch).values(shape=shape))
    await watch.db.commit()
    assert (await watch.check({"error": "Too many requests"})).problem == "api_error"
    await watch.check(shop())
    assert await watch.changes() == []


async def test_an_error_at_the_second_look(watch):
    await watch.start(STATE | {"rule": "gone"})
    await watch.check(shop(order()))
    now = await watch.check(shop(), {"error": "x"})
    assert (now.problem, await watch.changes()) == ("api_error", [])


async def test_a_list_that_is_empty_at_first(watch):
    await watch.start(NEW)
    assert (await watch.check(shop())).areas[0].new_by is None
    now = await watch.check(shop(order(1), order(2)))
    assert now.areas[0].new_by == "id"
    await watch.check(shop(order(1, "paid"), order(2)))
    assert await watch.changes() == [["2 new in Orders: “id: 1, state: new”"]]


async def test_a_list_without_ids(watch):
    await watch.start(NEW)
    now = await watch.check({"orders": [{"name": "One", "left": 1}]})
    assert now.areas[0].new_by == ""
    await watch.check({"orders": [{"name": "One", "left": 1.0}, {"name": "Two", "left": 1}]})
    await watch.check({"orders": [{"name": "One", "left": 2}, {"name": "Two", "left": 1}]})
    said = [["New in Orders: “name: Two, left: 1”"], ["New in Orders: “name: One, left: 2”"]]
    assert await watch.changes() == said


async def test_a_word_in_an_entry(watch):
    await watch.start(NEW | {"rule": "word", "wanted": "Paid", "new_by": "id"})
    await watch.check(shop(order(1), order(2, "paid")))
    await watch.check(shop(order(1, "paid"), order(2, "paid, sent")))
    assert await watch.changes() == [["New in Orders: “id: 1, state: paid”"]]


async def test_a_list_that_became_something_else(watch):
    await watch.start(NEW)
    await watch.check(shop(order()))
    now = await watch.check({"total": 3, "orders": "none"})
    assert (now.problem, await watch.changes()) == ("value_missing", [])
    now = await watch.check({"total": 3, "orders": None})
    assert (now.problem, await watch.changes()) == (None, [])
    await watch.check(shop(order()))
    assert await watch.changes() == []


async def test_a_long_text(watch):
    await watch.start(EVERYTHING)
    now = await watch.check({"a": "x" * 250_000})
    assert (now.shortened, len(now.areas[0].text)) == (True, 200_000)


async def test_alerts_after_three_problems(watch, monkeypatch):
    seen = []

    async def alert(db, watch, now, channels):
        seen.append((watch.problem, watch.failures))

    monkeypatch.setattr("app.checks.saving.alert_about_problem", alert)
    await watch.start(TOTAL)
    for _ in range(3):
        await watch.check(ApiError("api_refused", "401"))
    await watch.check(shop())
    assert seen == [("api_refused", 1), ("api_refused", 2), ("api_refused", 3), (None, 0)]


async def test_a_helper_that_is_down_is_asked_again_soon(watch):
    await watch.start(TOTAL)
    now = await watch.check(ApiError("fetcher_down"))
    assert now.problem == "fetcher_down"
    assert (await watch.db.scalar(select(Job.run_at))) - watch.clock() == timedelta(minutes=5)


async def test_a_check_that_never_ends(watch):
    await watch.start(TOTAL)
    job = await watch.take()
    job.tries = 4
    watch.fetcher.answers = [shop()]
    await watch.checks.run(job)
    assert ((await watch.now()).problem, watch.fetcher.asked) == ("fetcher_down", [])


async def test_a_key_that_can_not_be_read(watch):
    await watch.start(TOTAL)
    await watch.db.execute(update(Watch).values(request_values=b"\x01broken"))
    await watch.db.commit()
    now = await watch.check(shop())
    assert (now.problem, watch.fetcher.asked) == ("key_unreadable", [])


async def test_a_watch_that_was_changed_meanwhile(watch):
    await watch.start(TOTAL)

    async def interrupted(request):
        async with watch.sessions.begin() as db:
            await service.change(db, watch.id, WatchChange(every_minutes=30), watch.clock())
        return Raw(b'{"total": 3}')

    watch.fetcher.fetch = interrupted
    await watch.checks.run(await watch.take())
    now = await watch.now()
    assert (now.areas[0].text, now.shape, now.last_checked_at) == (None, None, None)


async def test_a_paused_watch_is_not_fetched(watch):
    await watch.start(TOTAL)
    job = await watch.take()
    await watch.db.execute(update(Watch).values(paused=True))
    await watch.db.commit()
    await watch.checks.run(job)
    assert watch.fetcher.asked == []


async def test_a_key_in_the_answer_is_not_kept(watch):
    await watch.start(EVERYTHING)
    now = await watch.check({"total": 1, "your key": "SECRET-KEY-1"})
    assert now.areas[0].text == "total: 1\nyour key: ••••••••"


async def test_ai_gets_no_request(watch, model, asker, asked, sessions, clock, says):  # noqa: F811
    await watch.start(STATE, wish="it's shipped")
    await watch.check(shop(order()))
    await watch.check(shop(order(state="shipped")))
    async with sessions.begin() as db:
        job = await queue.take(db, clock(), ("judge",))
    await Judging(sessions, asker, clock, {}).run(job)
    (question,) = asked()
    assert "shipped" in question["user"]
    assert not any(word in json.dumps(question) for word in ("SECRET-KEY", "X-Key", "api.example"))


# Pictures, video and sound

AVATAR = {"name": "Avatar", "path": [{"name": "avatar"}], "show_as": "picture", "rule": "replaced"}
CLIP = {"name": "Clip", "path": [{"name": "clip"}], "show_as": "video", "rule": "other_file"}
TUNE = {"name": "Tune", "path": [{"name": "tune"}], "show_as": "sound", "rule": "other_file"}


def drawn(kind, size=(300, 200), quality=85):
    """Two that anybody can tell apart, in any size."""
    image = Image.new("RGB", (300, 200), "white" if kind == "a" else "navy")
    image.paste("red" if kind == "a" else "yellow", (50, 50, 200, 150))
    out = io.BytesIO()
    image.resize(size).save(out, "JPEG", quality=quality)
    return out.getvalue(), size


@pytest.fixture
def pictures(watch, monkeypatch, tmp_path):
    """What's at each address. Without its "?", so that a signature doesn't matter."""
    monkeypatch.setattr(store, "folder", lambda: tmp_path)
    there, urls, running, most = {}, [], 0, 0

    async def picture(url):
        nonlocal running, most
        urls.append(url)
        running += 1
        most = max(most, running)
        await asyncio.sleep(0.01)
        running -= 1
        found = there.get(url.split("?")[0].rpartition("/")[2], ApiError("not_loaded", "not_accepted"))
        found = found.pop(0) if isinstance(found, list) else found
        if isinstance(found, Exception):
            raise found
        return Shot(*found)

    watch.fetcher.picture = picture
    there["asked"], there["most"] = urls, lambda: most
    return there


def signed(n, file="a.jpg"):
    return f"https://cdn-{n}.example/v/{file}?oe={n}&sig={n * 7}"


async def shown(watch, position=0):
    """The kept copy."""
    area = (await watch.now()).areas[position]
    return area.picture_id and store.path(area.picture_id).read_bytes()


async def test_the_first_check_keeps_a_picture(watch, pictures):
    pictures["a.jpg"] = drawn("a")
    await watch.start(AVATAR, AVATAR | {"rule": "gone"}, CLIP)
    now = await watch.check({"avatar": signed(1), "clip": signed(1, "c.mp4")})
    assert (now.problem, await watch.changes()) == (None, [])
    assert await shown(watch, 0) == await shown(watch, 1) == drawn("a")[0]
    assert [area.address for area in now.areas] == [signed(1), signed(1), signed(1, "c.mp4")]
    assert [area.text for area in now.areas] == ["", "a.jpg", "c.mp4"]


async def test_addresses_that_are_signed_each_time(watch, pictures):
    pictures["a.jpg"] = drawn("a")
    await watch.start(AVATAR, CLIP, TUNE)
    for n in range(1, 6):
        answer = {
            "avatar": signed(n),
            "clip": signed(n, "c.mp4"),
            "tune": f"https://a.example/get?id=5&expires={n}",
        }
        now = await watch.check(answer)
    assert (now.problem, await watch.changes()) == (None, [])
    assert now.areas[0].address == signed(5)


async def test_the_same_picture_in_another_quality(watch, pictures):
    pictures["a.jpg"], pictures["b.jpg"] = drawn("a"), drawn("a", (900, 600), 40)
    await watch.start(AVATAR)
    await watch.check({"avatar": signed(1)})
    await watch.check({"avatar": signed(2, "b.jpg")})
    assert await watch.changes() == []


@pytest.mark.parametrize("file", ["a.jpg", "b.jpg"])
async def test_another_picture(watch, pictures, file, db):
    pictures["a.jpg"] = drawn("a")
    await watch.start(AVATAR)
    await watch.check({"avatar": signed(1)})
    pictures[file] = drawn("b")
    pictures["asked"].clear()
    await watch.check({"avatar": signed(2, file)})
    assert len(pictures["asked"]) == 2  # it's believed when it's still there
    assert await watch.changes() == [["Avatar is different"]]
    text = await db.scalar(select(ChangedText))
    before, after = (store.path(id).read_bytes() for id in (text.before_picture_id, text.after_picture_id))
    assert (text.is_picture, before, after) == (True, drawn("a")[0], drawn("b")[0])
    await watch.check({"avatar": signed(3, file)})
    assert (len(await watch.changes()), await shown(watch)) == (1, drawn("b")[0])


async def test_another_picture_for_a_moment(watch, pictures):
    pictures["a.jpg"] = drawn("a")
    await watch.start(AVATAR)
    await watch.check({"avatar": signed(1)})
    pictures["a.jpg"] = [drawn("b"), drawn("a")]
    now = await watch.check({"avatar": signed(1)})
    assert (now.problem, await watch.changes()) == (None, [])


@pytest.mark.parametrize("why", ["not_accepted", "too_large", "not_a_picture", "too_slow", "own_address"])
async def test_a_picture_that_does_not_load(watch, pictures, why):
    pictures["a.jpg"] = drawn("a")
    await watch.start(AVATAR, TOTAL)
    before = await watch.check({"avatar": signed(1), "total": 3})
    pictures["a.jpg"] = ApiError("not_loaded", why)
    now = await watch.check({"avatar": signed(2), "total": 4})
    assert (now.problem, now.problem_detail) == ("not_loaded", "Avatar")
    assert await watch.changes() == [["3 → 4"]]
    assert (await shown(watch), now.areas[0].known) == (drawn("a")[0], before.areas[0].known)
    pictures["a.jpg"] = drawn("a")
    assert (await watch.check({"avatar": signed(3), "total": 4})).problem is None


async def test_a_picture_that_never_loaded(watch, pictures):
    await watch.start(AVATAR, AVATAR | {"rule": "gone"})
    now = await watch.check({"avatar": signed(1)})
    assert (now.problem, await shown(watch)) == ("not_loaded", None)
    pictures["a.jpg"] = drawn("a")
    now = await watch.check({"avatar": signed(1)})
    assert (now.problem, await watch.changes()) == (None, [])
    assert await shown(watch, 0) == await shown(watch, 1) == drawn("a")[0]


NOTHING = [None, "", "none", "/no/media", 5]


@pytest.mark.parametrize("value", NOTHING)
async def test_no_address(watch, pictures, value):
    pictures["a.jpg"] = drawn("a")
    good = {"avatar": signed(1), "clip": signed(1, "c.mp4")}
    await watch.start(AVATAR, CLIP)
    await watch.check(good)
    now = await watch.check({"avatar": value, "clip": value})
    assert (now.problem, now.problem_detail) == ("value_missing", "Avatar, Clip")
    assert now.areas[0].address == signed(1)
    now = await watch.check(good)
    assert (now.problem, await watch.changes()) == (None, [])


async def test_no_address_when_that_is_normal(watch, pictures):
    pictures["a.jpg"], pictures["b.jpg"] = drawn("a"), drawn("b")
    await watch.start(*(area | {"may_disappear": True} for area in (AVATAR, CLIP)))
    await watch.check({"avatar": signed(1), "clip": signed(1, "c.mp4")})
    now = await watch.check({"avatar": None, "clip": None})
    assert (now.problem, [area.address for area in now.areas]) == (None, [None, None])
    await watch.check({"avatar": signed(2), "clip": signed(2, "c.mp4")})
    assert await watch.changes() == []
    await watch.check({"avatar": None, "clip": None})
    await watch.check({"avatar": signed(2, "b.jpg"), "clip": signed(2, "d.mp4")})
    assert await watch.changes() == [["Avatar is different", "Clip is another file"]]


async def test_media_that_disappears(watch, pictures):
    pictures["a.jpg"] = drawn("a")
    await watch.start(AVATAR | {"rule": "gone"}, CLIP | {"rule": "gone"})
    await watch.check({"avatar": signed(1), "clip": signed(1, "c.mp4")})
    await watch.check({"avatar": None, "clip": None})
    await watch.check({"avatar": signed(1), "clip": signed(1, "c.mp4")})
    assert await watch.changes() == [["Avatar is gone", "Clip is gone"], ["Avatar is back", "Clip is back"]]


async def test_a_picture_that_is_only_watched_for_disappearing_is_renewed(watch, pictures):
    pictures["a.jpg"], pictures["b.jpg"] = drawn("a"), drawn("b")
    await watch.start(AVATAR | {"rule": "gone"})
    await watch.check({"avatar": signed(1)})
    first = (await watch.now()).areas[0].picture_id
    await watch.check({"avatar": signed(2)})
    assert (await watch.now()).areas[0].picture_id == first
    await watch.check({"avatar": signed(2, "b.jpg")})
    assert (await shown(watch), await watch.changes()) == (drawn("b")[0], [])
    assert not store.path(first).exists()


async def test_another_file(watch, pictures):
    await watch.start(CLIP, wish="only if it's long")
    await watch.check({"clip": signed(1, "c.mp4")})
    await watch.check({"clip": signed(2, "d.mp4")})
    async with watch.sessions() as db:
        text = await db.scalar(select(ChangedText))
        change = await db.scalar(select(Change))
    assert (text.said, text.before, text.after, text.decides) == (
        "Clip is another file",
        "c.mp4",
        "d.mp4",
        "yes",
    )
    assert change.verdict != "waiting"


async def test_ai_is_not_asked_about_media(watch, pictures, model):  # noqa: F811
    pictures["a.jpg"], pictures["b.jpg"] = drawn("a"), drawn("b")
    await watch.start(AVATAR, CLIP, wish="only cats")
    await watch.check({"avatar": signed(1), "clip": signed(1, "c.mp4")})
    await watch.check({"avatar": signed(1, "b.jpg"), "clip": signed(1, "d.mp4")})
    assert await watch.db.scalar(select(Job).where(Job.kind == "judge")) is None
    assert len(await watch.changes()) == 1


async def test_many_pictures(watch, pictures, monkeypatch):
    names = [f"p{i}" for i in range(20)]
    await watch.start(
        *({"name": n, "path": [{"name": n}], "show_as": "picture", "rule": "gone"} for n in names)
    )
    pictures |= {f"{n}.jpg": drawn("a") for n in names}
    assert (await watch.check({n: signed(1, f"{n}.jpg") for n in names})).problem is None
    assert pictures["most"]() == 4


async def test_pictures_that_take_too_long(watch, pictures, monkeypatch):
    monkeypatch.setattr("app.fetching.checks.PICTURES_LIMIT", 0.3)
    pictures["a.jpg"] = drawn("a")
    quick = watch.fetcher.picture

    async def slow(url):
        if "b.jpg" in url:
            await asyncio.sleep(5)
        return await quick(url)

    watch.fetcher.picture = slow
    await watch.start(
        AVATAR, {"name": "Slow", "path": [{"name": "slow"}], "show_as": "picture", "rule": "gone"}
    )
    now = await watch.check({"avatar": signed(1), "slow": signed(1, "b.jpg")})
    assert (now.problem, now.problem_detail, await shown(watch)) == ("not_loaded", "Slow", drawn("a")[0])
