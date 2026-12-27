import asyncio

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.cloudflare.models import Clearance
from app.cloudflare.solver import Solver
from app.cloudflare.state import watch_helper
from tests.alerts.pretend import PretendService
from tests.logins.test_logins import WATCH


@pytest.fixture
def sessions(db):
    return async_sessionmaker(db.bind, expire_on_commit=False)


class PretendSolver:
    def __init__(self, *states):
        self.states = list(states)

    async def state(self):
        return self.states.pop(0) if len(self.states) > 1 else self.states[0]


async def state(client):
    return (await client.get("/api/cloudflare")).json()


async def test_what_the_checker_found(signed_in, sessions):
    assert await state(signed_in) == {"state": "off"}
    task = asyncio.create_task(watch_helper(sessions, PretendSolver("ready", "not_answering"), every=0.3))
    seen = []
    async with asyncio.timeout(5):
        while "not_answering" not in seen:
            seen.append((await state(signed_in))["state"])
            await asyncio.sleep(0.02)
    assert set(seen) - {"off"} == {"ready", "not_answering"}
    task.cancel()


async def test_goes_on_when_the_database_is_away(signed_in, sessions):
    calls = 0

    def sometimes():
        nonlocal calls
        calls += 1
        if calls == 1:
            raise OSError
        return sessions.begin()

    class Away:
        begin = staticmethod(sometimes)

    task = asyncio.create_task(watch_helper(Away, PretendSolver("ready"), every=0.05))
    async with asyncio.timeout(5):
        while (await state(signed_in))["state"] != "ready":
            await asyncio.sleep(0.02)
    task.cancel()


async def test_ready():
    service = PretendService(lambda _: (200, {}, b"{}"))
    assert await Solver(service.address).state() == "ready"
    service.stop()


async def test_a_watch_says_when_flaresolverr_read_it(signed_in, db):
    watch = (await signed_in.post("/api/watches", json=WATCH)).json()
    assert watch["by_flaresolverr"] is False
    db.add(Clearance(host="x.com", way="cookies", failures=0))
    await db.commit()
    assert (await signed_in.get(f"/api/watches/{watch['id']}")).json()["by_flaresolverr"] is False
    row = await db.get(Clearance, "x.com")
    row.way = "page"
    await db.commit()
    assert (await signed_in.get("/api/watches")).json()[0]["by_flaresolverr"] is True
