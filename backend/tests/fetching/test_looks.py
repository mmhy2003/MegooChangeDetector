from uuid import UUID, uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app import checker
from app.fetching.client import ApiError, Raw
from app.fetching.looks import Looks
from app.fetching.models import ApiLook
from app.jobs import queue
from app.watches.models import Watch

KEY = {
    "headers": [{"name": "X-Key", "value": "SECRET-KEY-1"}],
    "params": [{"name": "k", "value": "SECRET-2"}],
}
KEPT = {"headers": [{"name": "X-Key", "value": None}], "params": [{"name": "k", "value": None}]}
URL = "https://api.example/orders"


@pytest.fixture
def finish(db, clock):
    """Does what the checker does with the job. Gives back what was asked."""
    sessions = async_sessionmaker(db.bind, expire_on_commit=False)

    async def finish(answer=b'{"total": 1249.50}', tries=1):
        asked = []

        class Fetcher:
            async def fetch(self, request):
                asked.append(request)
                if isinstance(answer, Exception):
                    raise answer
                return Raw(answer)

        async with sessions.begin() as session:
            job = await queue.take(session, clock(), queue.FETCHES)
        job.tries = tries
        await Looks(sessions, Fetcher(), clock).run(job)
        return asked

    return finish


@pytest.fixture
def ask(signed_in):
    async def ask(status=202, **body):
        r = await signed_in.post("/api/fetches", json={"url": URL, "request": KEY} | body)
        assert r.status_code == status, r.text
        return f"/api/fetches/{r.json()['id']}" if status == 202 else r.json()["detail"]["code"]

    return ask


async def test_an_answer(signed_in, ask, finish, db):
    address = await ask(request=KEY | {"method": "POST", "body": "{}"})
    look = (await signed_in.get(address)).json()
    assert (look["state"], look["answer"], look["problem"]) == ("working", None, None)
    (asked,) = await finish()
    assert (asked.url, asked.method, asked.body) == (URL, "POST", "{}")
    assert (asked.headers, asked.params) == ([("X-Key", "SECRET-KEY-1")], [("k", "SECRET-2")])
    r = await signed_in.get(address)
    assert r.json() == {
        "id": address.split("/")[-1],
        "state": "ready",
        "problem": None,
        "excerpt": "",
        "is_page": False,
        "answer": {"g": [["total", {"n": "1249.50"}]]},
    }
    assert b"SECRET" not in (await db.scalar(select(ApiLook))).request_values
    assert await db.scalar(select(queue.Job)) is None  # it's done


async def test_a_new_watch_knows_what_the_answer_looked_like(signed_in, ask, finish, db):
    good, other = b'{"total": 1, "orders": []}', b'{"result": {"total": 1}}'
    address = await ask()
    await finish(good)
    areas = [{"name": "Total", "selector": None, "path": [{"name": "total"}]}]
    body = {"kind": "api", "url": URL, "request": KEY, "areas": areas, "look_id": address.split("/")[-1]}
    id = (await signed_in.post("/api/watches", json=body)).json()["id"]

    async def shape():
        db.expire_all()
        return ((await db.scalar(select(Watch))).shape or {}).get("names")

    assert await shape() == ["total", "orders"]
    # Its answer has changed for good, and the user chooses again.
    await signed_in.post(f"/api/watches/{id}/pause")
    address = await ask()
    await finish(other)
    areas[0]["path"] = [{"name": "result"}, {"name": "total"}]
    change = {"areas": areas, "look_id": address.split("/")[-1]}
    assert (await signed_in.patch(f"/api/watches/{id}", json=change)).status_code == 200
    assert await shape() == ["result"]
    # An answer from somewhere else says nothing.
    address = await ask(url="https://other.example/")
    await finish(good)
    await signed_in.patch(f"/api/watches/{id}", json={"look_id": address.split("/")[-1]})
    assert await shape() == ["result"]
    await signed_in.patch(f"/api/watches/{id}", json={"areas": [areas[0] | {"path": []}]})
    assert await shape() is None


async def test_an_answer_that_is_nothing(signed_in, ask, finish):
    address = await ask()
    await finish(b"null")
    look = (await signed_in.get(address)).json()
    assert (look["state"], look["answer"]) == ("ready", None)


async def test_a_failure(signed_in, ask, finish):
    address = await ask()
    await finish(ApiError("api_refused", "401", 'Unknown key "SECRET-KEY-1"', is_page=False))
    look = (await signed_in.get(address)).json()
    assert (look["state"], look["problem"]["code"]) == ("failed", "api_refused")
    assert look["problem"]["title"] == "The API refuses the request (401)"
    assert look["excerpt"] == 'Unknown key "••••••••"'


async def test_a_failure_with_a_body_that_is_no_text(signed_in, ask, finish):
    for body in (b"\x89PNG\r\n\x00\x00IHDR", "Straße".encode("utf-16")):
        address = await ask()
        await finish(body)
        look = (await signed_in.get(address)).json()
        assert (look["state"], look["problem"]["code"]) == ("failed", "not_json")
    address = await ask()
    await finish(ApiError("api_not_there", "404", "x\x00y"))
    assert (await signed_in.get(address)).json()["excerpt"] == "xy"


async def test_a_web_page(signed_in, ask, finish):
    address = await ask()
    await finish(ApiError("not_json", said="<p>", is_page=True))
    look = (await signed_in.get(address)).json()
    assert (look["problem"]["code"], look["is_page"]) == ("not_json", True)


async def test_what_never_ends(signed_in, ask, finish):
    address = await ask()
    assert await finish(tries=3) == []
    assert (await signed_in.get(address)).json()["problem"]["code"] == "fetcher_down"


async def test_with_the_key_of_a_watch(signed_in, ask, finish):
    areas = [{"name": "a", "selector": None, "path": []}]
    body = {"kind": "api", "url": URL, "request": KEY, "areas": areas}
    watch = (await signed_in.post("/api/watches", json=body)).json()["id"]
    await signed_in.post(f"/api/watches/{watch}/pause")
    await ask(watch_id=watch, request=KEPT)
    (asked,) = await finish()
    assert asked.headers == [("X-Key", "SECRET-KEY-1")]
    assert await ask(422, watch_id=watch, request=KEPT, url="https://evil.example/") == "secret_missing"
    assert await ask(422, request=KEPT) == "secret_missing"
    assert await ask(404, watch_id=str(uuid4()), request=KEPT) == "not_found"


async def test_what_is_not_accepted(ask, signed_in):
    assert await ask(422, url="https://a:b@api.example/") == "password_in_address"
    assert await ask(422, url="javascript:alert(1)") == "unusable_address"
    r = await signed_in.get(f"/api/fetches/{uuid4()}")
    assert (r.status_code, r.json()["detail"]["code"]) == (404, "not_found")


async def test_open_screens_are_told(ask, finish, monkeypatch):
    told = []

    async def tell(db, kind, id):
        told.append((kind, id))

    monkeypatch.setattr("app.fetching.looks.tell", tell)
    address = await ask()
    await finish()
    assert told == [("preview", UUID(address.split("/")[-1]))]


def test_they_have_a_line_of_their_own():
    assert checker.LANES[queue.FETCHES] == (4, 0)
