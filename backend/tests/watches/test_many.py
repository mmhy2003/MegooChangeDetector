"""One action for many watches."""

import asyncio
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.jobs import queue
from app.jobs.models import Job
from app.logins import service as logins
from app.logins.models import Login
from app.logins.sessions import Session
from app.watches import many, service
from app.watches.models import Watch
from app.watches.schemas import ManyIn, WatchIn


@pytest.fixture
def add(db, clock):
    async def add(name="Order", **fields):
        areas = [{"name": "Date", "selector": "#date"}]
        watch = await service.create(
            db, WatchIn(url="https://x.com", name=name, areas=areas, **fields), clock()
        )
        await db.commit()
        return watch

    return add


@pytest.fixture
def act(signed_in):
    async def act(action, *watches, **more):
        body = {"ids": [str(getattr(w, "id", w)) for w in watches], "action": action, **more}
        return await signed_in.post("/api/watches/many", json=body)

    return act


async def now(db):
    db.expire_all()
    return {w.name: w for w in await db.scalars(select(Watch))}


async def checks(db):
    return {job.subject: job for job in await db.scalars(select(Job).where(Job.kind == "check"))}


async def test_pauses_and_resumes_these_and_no_others(add, act, db, clock):
    a, b, c = [await add(name) for name in "abc"]
    assert (await act("pause", a, b)).json() == {"done": 2, "left_out": []}
    assert {name: w.paused for name, w in (await now(db)).items()} == {"a": True, "b": True, "c": False}
    assert set(await checks(db)) == {c.id}
    clock.advance(hours=2)
    assert (await act("resume", a, b, c)).json() == {"done": 3, "left_out": []}
    assert not any(w.paused for w in (await now(db)).values())
    due = await checks(db)
    assert due[a.id].run_at == clock() and due[c.id].run_at < clock()  # it wasn't paused, so nothing changed


async def test_deletes_these_and_no_others(add, act, db):
    a, b, _ = [await add(name) for name in "abc"]
    assert (await act("delete", a, b)).json()["done"] == 2
    assert set(await now(db)) == {"c"}
    assert len(await checks(db)) == 1


async def test_adds_a_tag_once_in_any_case_and_takes_it_away(add, act, db):
    a, b = await add("a", tags=["Orders"]), await add("b", tags=["Family"])
    await act("add_tag", a, b, tag=" orders ")
    assert {name: w.tags for name, w in (await now(db)).items()} == {
        "a": ["Orders"],
        "b": ["Family", "orders"],
    }
    await act("remove_tag", a, b, tag="ORDERS")
    assert {name: w.tags for name, w in (await now(db)).items()} == {"a": [], "b": ["Family"]}


async def test_a_tag_does_not_throw_away_a_running_check(add, act, db):
    a = await add("a")
    before = a.version
    await act("add_tag", a, tag="x")
    assert (await now(db))["a"].version == before
    await act("pause", a)
    assert (await now(db))["a"].version == before + 1


async def test_what_is_left_out_and_why(add, act, db, clock):
    login = Login(name="Shop", sign_in_url="https://x.com", state="signed_out", created_at=clock())
    db.add(login)
    await db.commit()
    ready, paused = await add("Ready"), await add("Paused")
    waits = await add("Waits", login_id=login.id)
    await act("pause", paused)
    clock.advance(minutes=1)
    answer = (await act("check", ready, paused, waits, uuid4())).json()
    assert answer == {"done": 1, "left_out": ["Paused is paused.", "Waits waits for you to sign in to Shop."]}
    assert (await checks(db))[ready.id].run_at == clock()


async def test_checking_many_does_not_hold_up_someone_who_waits(add, act, db, clock):
    watches = [await add(str(n)) for n in range(5)]
    await db.execute(update(Job).values(urgent=False))
    await db.commit()
    await act("check", *watches)
    preview = uuid4()
    clock.advance(seconds=1)
    await queue.put(db, "preview", preview, clock(), urgent=True)
    assert (await queue.take(db, clock(), queue.PAGES)).subject == preview


async def test_a_check_that_is_running_goes_on(add, act, db, clock):
    a = await add("a")
    job = await queue.take(db, clock(), ["check"])
    await db.commit()
    assert (await act("check", a)).json()["done"] == 1
    assert await queue.is_ours(db, job)


async def test_two_actions_for_the_same_watches_at_once(add, db, clock):
    ids = [(await add(str(n))).id for n in range(12)]
    sessions = async_sessionmaker(db.bind, expire_on_commit=False)

    async def do(action, ids):
        async with sessions.begin() as session:
            await many.do(session, ManyIn(ids=ids, action=action, tag="x"), clock())

    for _ in range(20):
        await asyncio.gather(do("pause", ids), do("resume", ids[::-1]), do("add_tag", ids[3:] + ids[:3]))
    paused = {w.paused for w in (await now(db)).values()}
    assert len(paused) == 1  # one after the other, never half of each


@pytest.mark.parametrize("other", ["signed_in", "deleted"])
async def test_together_with_a_change_of_their_login(other, add, db, clock):
    """All of them have the same name, as watches of one site without a name do."""
    sessions = async_sessionmaker(db.bind, expire_on_commit=False)
    for _ in range(12):
        login = Login(name="Shop", sign_in_url="https://x.com", state="ready", created_at=clock())
        db.add(login)
        await db.commit()
        ids = [(await add("Same", login_id=login.id)).id for _ in range(8)]

        async def act(action, ids=ids):
            async with sessions.begin() as session:
                await many.do(session, ManyIn(ids=ids, action=action), clock())

        async def change_login(id=login.id):
            async with sessions.begin() as session:
                if other == "deleted":
                    await logins.delete(session, id)
                else:
                    await logins.signed_in(
                        session, id, Session({"cookies": [], "origins": []}, {}), None, None, clock()
                    )

        await asyncio.gather(act("pause"), change_login(), act("resume"))


@pytest.mark.parametrize(
    "body",
    [
        {"ids": [], "action": "pause"},
        {"ids": [str(uuid4()) for _ in range(501)], "action": "pause"},
        {"ids": [str(uuid4())], "action": "explode"},
        {"ids": [str(uuid4())], "action": "add_tag", "tag": "x" * 31},
    ],
)
async def test_what_is_refused(signed_in, body):
    assert (await signed_in.post("/api/watches/many", json=body)).status_code == 422


@pytest.mark.parametrize("tag", [None, "", "  "])
async def test_a_tag_needs_a_name(add, act, tag):
    answer = await act("add_tag", await add(), tag=tag)
    assert (answer.status_code, answer.json()["detail"]["code"]) == (422, "tag_missing")


async def test_the_same_one_twice_counts_once(add, act):
    a = await add("a")
    assert (await act("pause", a, a)).json()["done"] == 1


async def test_needs_a_sign_in(client):
    body = {"ids": [str(UUID(int=1))], "action": "pause"}
    assert (await client.post("/api/watches/many", json=body)).status_code == 401
