import json
from datetime import timedelta

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy.orm import selectinload

from app.ai.jobs import Judging
from app.changes.models import Change
from app.fetching.checks import ApiChecks
from app.fetching.client import ApiError, Raw
from app.jobs import queue
from app.jobs.models import Job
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
