import time
from datetime import timedelta
from uuid import uuid4

import pytest

from app.changes.describe import describe
from app.changes.models import Change, ChangedText
from app.pictures.models import Picture
from app.watches import service
from app.watches.schemas import WatchIn


@pytest.fixture
async def watch(db, clock):
    areas = [{"name": "Date", "selector": "#date"}, {"name": "Status", "selector": "#status"}]
    watch = await service.create(
        db, WatchIn(url="https://x.com/orders", name="Order 4821", areas=areas), clock()
    )
    await db.commit()
    return watch


@pytest.fixture
def add(db, clock, watch):
    async def add(before="14 January", after="2 February", *, to=None, said=None, **fields):
        text = ChangedText(
            position=0, area_id=watch.areas[0].id, name="Date", before=before, after=after, said=said
        )
        fields = {"description": describe([text]), **fields}
        change = Change(watch_id=(to or watch).id, found_at=clock(), texts=[text], **fields)
        db.add(change)
        await db.commit()
        return change

    return add


async def test_list(signed_in, add, watch, clock):
    first = await add()
    clock.advance(minutes=5)
    second = await add("2 February", "", read_at=clock())
    listed = (await signed_in.get("/api/changes")).json()
    assert listed["changes"] == [
        {
            "id": str(second.id),
            "watch": {"id": str(watch.id), "name": "Order 4821"},
            "found_at": "2026-01-01T00:05:00Z",
            "read": True,
            "description": "Date is gone",
            "highlight": None,
            "verdict": "none",
            "decided_by": None,
            "reason": None,
            "delivery": "none",
        },
        {
            "id": str(first.id),
            "watch": {"id": str(watch.id), "name": "Order 4821"},
            "found_at": "2026-01-01T00:00:00Z",
            "read": False,
            "description": "Date: 14 January → 2 February",
            "highlight": None,
            "verdict": "none",
            "decided_by": None,
            "reason": None,
            "delivery": "none",
        },
    ]
    assert listed["older"] is None
    assert (listed["unread"], listed["ignored"]) == (1, 0)


async def test_pages_have_no_gaps_while_new_changes_arrive(signed_in, add, clock):
    everything = []
    for n in range(120):
        if n % 3:  # several can be found at the same moment
            clock.advance(seconds=1)
        everything.insert(0, str((await add()).id))
    seen, older = [], ""
    while older is not None:
        r = (await signed_in.get("/api/changes", params={"before": older})).json()
        assert len(r["changes"]) <= 50
        seen += [c["id"] for c in r["changes"]]
        older = r["older"]
        clock.advance(seconds=1)
        await add()
    assert len(seen) == len(set(seen)) == 120
    assert set(seen) == set(everything)


async def test_the_list_is_fast_with_enormous_texts(signed_in, add, clock):
    lines = "\n".join(f"line {n}" for n in range(20_000))
    for n in range(50):
        clock.advance(seconds=1)
        await add(lines, f"{lines}\n{n}", description="All changed: 1 added")
    start = time.monotonic()
    assert len((await signed_in.get("/api/changes")).json()["changes"]) == 50
    assert (await signed_in.get("/api/watches")).status_code == 200
    assert time.monotonic() - start < 1


async def test_changes_of_one_watch(signed_in, add, db, clock):
    other = await service.create(
        db, WatchIn(url="https://y.com", areas=[{"name": "a", "selector": "a"}]), clock()
    )
    mine, theirs = await add(), await add(to=other)
    r = await signed_in.get("/api/changes", params={"watch": str(other.id)})
    assert [c["id"] for c in r.json()["changes"]] == [str(theirs.id)]
    assert mine.id != theirs.id


async def test_one_change(signed_in, add, db, clock, watch):
    box = {str(watch.areas[0].id): [0, 200, 1280, 40]}
    before, after = Picture(width=1280, height=640, boxes=box, taken_at=clock()), None
    db.add(before)
    await db.flush()
    change = await add(before_picture_id=before.id, after_picture_id=after)
    r = (await signed_in.get(f"/api/changes/{change.id}")).json()
    assert r["description"] == "Date: 14 January → 2 February"
    assert r["watch"] == {"id": str(watch.id), "name": "Order 4821"}
    assert r["url"] == "https://x.com/orders"
    assert r["read"] is False
    assert r["texts"] == [
        {
            "area_id": str(watch.areas[0].id),
            "name": "Date",
            "only_new": False,
            "parts": [
                {"kind": "removed", "text": "14 January"},
                {"kind": "added", "text": "2 February"},
            ],
            "is_picture": False,
            "before_picture": None,
            "after_picture": None,
            "places": [],
        }
    ]
    assert r["before_picture"] == {"id": str(before.id), "width": 1280, "height": 640, "boxes": box}
    assert r["after_picture"] is None


async def test_reading(signed_in, add):
    one, _, _ = await add(), await add(), await add()
    assert (await signed_in.get(f"/api/changes/{one.id}")).json()["read"] is False  # opening isn't enough

    async def unread():
        return (await signed_in.get("/api/changes")).json()["unread"]

    assert (await signed_in.post(f"/api/changes/{one.id}/read")).status_code == 204
    assert await unread() == 2
    assert (await signed_in.post("/api/changes/read-all")).status_code == 204
    assert await unread() == 0


async def test_a_change_that_does_not_exist(signed_in):
    for method, end in [("GET", ""), ("POST", "/read")]:
        r = await signed_in.request(method, f"/api/changes/{uuid4()}{end}")
        assert (r.status_code, r.json()["detail"]["code"]) == (404, "not_found")


async def test_a_deleted_watch_takes_its_changes_along(signed_in, add, watch):
    await add()
    await signed_in.delete(f"/api/watches/{watch.id}")
    assert (await signed_in.get("/api/changes")).json()["changes"] == []


async def test_attention(signed_in, db, watch, clock):
    async def attention(failures, paused=False):
        watch.problem, watch.problem_since = "not_there", clock() - timedelta(hours=2)
        watch.failures, watch.paused = failures, paused
        await db.commit()
        return (await signed_in.get("/api/attention")).json()

    assert await attention(2) == []
    (entry,) = await attention(3)
    assert entry["watch"] == {"id": str(watch.id), "name": "Order 4821"}
    assert (entry["problem"]["title"], entry["problem"]["failures"]) == ("The page is gone", 3)
    assert await attention(3, paused=True) == []


@pytest.mark.parametrize(
    ("before", "after", "said", "shown"),
    [
        ("", "On hold", None, ("", "On hold")),
        ("", "Flat 3", "New in Flats: “Flat 3”", (None, "Flat 3")),
        ("", "", "A picture appeared in Shop", (None, "A picture appeared in Shop")),
        ("Order", "", "Button is gone", ("Order", "Button is gone")),
    ],
)
async def test_what_the_list_of_watches_shows(signed_in, add, before, after, said, shown):
    await add(before, after, said=said)
    last = (await signed_in.get("/api/watches")).json()[0]["last_change"]
    assert (last["before"], last["after"]) == shown


async def test_the_list_of_watches_knows_the_last_change(signed_in, add, watch, clock):
    assert (await signed_in.get("/api/watches")).json()[0]["last_change"] is None
    await add("1", "2")
    clock.advance(minutes=1)
    newest = await add("14 January", "2 February")
    last = (await signed_in.get("/api/watches")).json()[0]["last_change"]
    assert last == {
        "id": str(newest.id),
        "found_at": "2026-01-01T00:01:00Z",
        "read": False,
        "before": "14 January",
        "after": "2 February",
        "picture_id": None,
    }
    assert (await signed_in.get(f"/api/watches/{watch.id}")).json()["last_change"] == last


@pytest.mark.parametrize(
    ("before", "said", "only_new"), [("", "New in Flats: “b”", True), ("", None, False), ("a", "x", False)]
)
async def test_whether_there_is_something_to_compare_with(signed_in, add, before, said, only_new):
    change = await add(before, "b", said=said)
    (text,) = (await signed_in.get(f"/api/changes/{change.id}")).json()["texts"]
    assert text["only_new"] is only_new


async def test_a_change_has_the_pictures_of_its_parts(signed_in, db, watch, clock):
    before, after = [Picture(id=uuid4(), width=w, height=100, boxes={}, taken_at=clock()) for w in (300, 320)]
    db.add_all([before, after])
    await db.flush()
    looks = ChangedText(position=0, name="Banner", before="", after="", said="Banner looks different (12%)")
    looks.before_picture_id, looks.after_picture_id = before.id, after.id
    looks.decides, looks.places, looks.is_picture = "yes", [[0, 8, 16, 24]], True
    price = ChangedText(position=1, name="Price", before="10", after="9")
    change = Change(watch_id=watch.id, found_at=clock(), texts=[looks, price], description="x")
    db.add(change)
    await db.commit()
    first, second = (await signed_in.get(f"/api/changes/{change.id}")).json()["texts"]
    assert first["before_picture"] == {"id": str(before.id), "width": 300, "height": 100, "boxes": {}}
    assert (first["after_picture"]["id"], first["places"]) == (str(after.id), [[0, 8, 16, 24]])
    assert (first["is_picture"], second["is_picture"]) == (True, False)
    assert (second["before_picture"], second["places"]) == (None, [])
    # After its time, only the sentence is left.
    await db.delete(before)
    await db.delete(after)
    await db.commit()
    first, _ = (await signed_in.get(f"/api/changes/{change.id}")).json()["texts"]
    assert (first["before_picture"], first["after_picture"], first["is_picture"]) == (None, None, True)
