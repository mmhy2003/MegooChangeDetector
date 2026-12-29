from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, update

from app.jobs.models import Job
from app.pictures import store
from app.watches.models import Area, Watch

DATE = {"name": "Delivery date", "selector": "#delivery-date", "exact": True, "may_disappear": False}
STATUS = {"name": "Order status", "selector": "#order-status", "exact": False, "may_disappear": True}


@pytest.fixture
def create(signed_in):
    async def create(**changes):
        body = {
            "url": "https://portal.supplier.com/orders/4821",
            "name": "Order 4821",
            "areas": [DATE, STATUS],
        }
        r = await signed_in.post("/api/watches", json=body | changes)
        assert r.status_code == 201, r.text
        return r.json()

    return create


async def jobs(db):
    db.expire_all()
    return {job.subject: job for job in await db.scalars(select(Job))}


def code_of(response):
    return response.json()["detail"]["code"]


async def test_create_and_read(signed_in, create):
    watch = await create(tags=["Orders"], every_minutes=30)
    rule = {"rule": "changes", "wanted": None, "point": None, "box": None, "picture_id": None}
    rule |= {"path": None, "new_by": None, "show_as": "text", "address": None}
    assert watch["areas"][0] == DATE | rule | {"id": watch["areas"][0]["id"], "text": None, "now": None}
    expected = {"name": "Order 4821", "tags": ["Orders"], "every_minutes": 30, "paused": False}
    assert expected.items() <= watch.items()
    assert (await signed_in.get(f"/api/watches/{watch['id']}")).json() == watch
    assert (await signed_in.get("/api/watches")).json() == [watch]


async def test_defaults(create):
    watch = await create(name="  ")
    assert watch["name"] == "portal.supplier.com"
    assert (watch["every_minutes"], watch["loading"], watch["active_days"]) == (60, "automatic", [])


async def test_whole_page(create):
    watch = await create(areas=[{"name": "Whole page", "selector": None}])
    assert watch["areas"][0]["selector"] is None


async def test_a_new_watch_is_checked_straight_away(db, create, clock):
    watch = await create()
    assert (await jobs(db))[UUID(watch["id"])].run_at == clock()
    assert watch["next_check_at"] == clock().isoformat().replace("+00:00", "Z")


async def test_active_watches_have_one_job_and_paused_ones_none(db, signed_in, create, clock):
    watch = await create()
    id, at = UUID(watch["id"]), f"/api/watches/{watch['id']}"

    async def due_after(method, address, **body):
        await db.execute(update(Job).values(run_at=clock() + timedelta(hours=1)))
        await db.commit()
        r = await signed_in.request(method, address, **body)
        assert r.status_code < 300, r.text
        job = (await jobs(db)).get(id)
        return job and job.run_at - clock()

    now = timedelta(0)
    assert await due_after("PATCH", at, json={"every_minutes": 120}) == now
    assert await due_after("POST", f"{at}/check") == now
    assert await due_after("POST", f"{at}/pause") is None
    assert await due_after("PATCH", at, json={"every_minutes": 60}) is None  # editing doesn't resume it
    assert await due_after("POST", f"{at}/resume") == now
    assert await due_after("POST", f"{at}/resume") == timedelta(hours=1)  # it was already running
    assert await due_after("POST", f"{at}/duplicate") == timedelta(hours=1)
    assert len(await jobs(db)) == 2
    assert await due_after("DELETE", at) is None
    assert len(await jobs(db)) == 1


async def test_what_the_user_does_is_urgent(db, signed_in, create):
    watch = await create()
    id, at = UUID(watch["id"]), f"/api/watches/{watch['id']}"
    for method, end in [("POST", "/check"), ("PATCH", "")]:
        await db.execute(update(Job).values(urgent=False))
        await db.commit()
        await signed_in.request(method, at + end, json={"name": "x"})
        assert (await jobs(db))[id].urgent, end


async def test_checking_a_paused_watch_now(db, signed_in, create):
    watch = await create()
    await signed_in.post(f"/api/watches/{watch['id']}/pause")
    r = await signed_in.post(f"/api/watches/{watch['id']}/check")
    assert (r.status_code, code_of(r)) == (409, "paused")


async def test_editing_an_area_starts_it_again(db, signed_in, create):
    watch = await create()
    await db.execute(update(Area).values(text="14 January"))
    await db.commit()
    date, status = watch["areas"]
    edited = [status | {"name": "State"}, date | {"selector": "#new-date"}, {"name": "New", "selector": "h1"}]
    r = await signed_in.patch(f"/api/watches/{watch['id']}", json={"areas": edited})
    assert [(a["name"], a["text"]) for a in r.json()["areas"]] == [
        ("State", "14 January"),
        ("Delivery date", None),
        ("New", None),
    ]
    assert r.json()["areas"][0]["id"] == status["id"]


async def test_an_area_of_another_watch_cannot_be_taken(signed_in, create):
    first, second = await create(), await create()
    r = await signed_in.patch(f"/api/watches/{second['id']}", json={"areas": [first["areas"][0]]})
    assert r.json()["areas"][0]["id"] != first["areas"][0]["id"]
    assert len((await signed_in.get(f"/api/watches/{first['id']}")).json()["areas"]) == 2


async def test_a_new_address_starts_every_area_again(db, signed_in, create):
    watch = await create()
    await db.execute(update(Area).values(text="14 January"))
    await db.commit()
    r = await signed_in.patch(
        f"/api/watches/{watch['id']}", json={"url": "https://portal.supplier.com/orders/9"}
    )
    assert [a["text"] for a in r.json()["areas"]] == [None, None]


async def test_every_edit_raises_the_version(db, signed_in, create):
    watch = await create()
    before = await db.scalar(select(Watch.version))
    for change in ({"name": "x"}, {"tags": ["y"]}):
        await signed_in.patch(f"/api/watches/{watch['id']}", json=change)
    await signed_in.post(f"/api/watches/{watch['id']}/pause")
    db.expire_all()
    assert await db.scalar(select(Watch.version)) == before + 3


async def test_a_duplicate_starts_fresh(db, signed_in, create):
    watch = await create(tags=["a"], every_minutes=30)
    await db.execute(update(Area).values(text="14 January"))
    await db.commit()
    copy = (await signed_in.post(f"/api/watches/{watch['id']}/duplicate")).json()
    assert (copy["name"], copy["tags"], copy["every_minutes"]) == ("Order 4821 (copy)", ["a"], 30)
    assert [a["text"] for a in copy["areas"]] == [None, None]
    assert {a["id"] for a in copy["areas"]}.isdisjoint(a["id"] for a in watch["areas"])


async def test_deleting_removes_everything(db, signed_in, create):
    watch = await create()
    assert (await signed_in.delete(f"/api/watches/{watch['id']}")).status_code == 204
    assert (await signed_in.get(f"/api/watches/{watch['id']}")).status_code == 404
    assert (await db.scalars(select(Area))).all() == []


async def test_search_by_name_address_and_tag(db, signed_in, create):
    await create(name="Order 4821", url="https://supplier.com/a", tags=["Work"])
    await create(name="Passport fee", url="https://gov.example/fees", tags=["Family", "Travel"])
    await create(name="100% wool", url="https://shop.example/x_y", tags=[])

    async def names(**query):
        return [w["name"] for w in (await signed_in.get("/api/watches", params=query)).json()]

    assert await names() == ["100% wool", "Order 4821", "Passport fee"]
    assert await names(search="PASS") == ["Passport fee"]
    assert await names(search="supplier") == ["Order 4821"]
    assert await names(search="trav") == ["Passport fee"]
    assert await names(search="0% w") == ["100% wool"]  # % and _ mean themselves
    assert await names(search="s_p") == []
    assert await names(tag="family") == ["Passport fee"]
    assert await names(tag="fam") == []
    assert (await signed_in.get("/api/tags")).json() == ["Family", "Travel", "Work"]

    await db.execute(update(Watch).where(Watch.name == "100% wool").values(problem="not_there"))
    await db.execute(update(Watch).where(Watch.name == "Passport fee").values(paused=True))
    await db.commit()
    assert await names(state="problem") == ["100% wool"]
    assert await names(state="paused") == ["Passport fee"]
    assert await names(state="active") == ["100% wool", "Order 4821"]


async def test_the_list_only_has_the_start_of_long_texts(db, signed_in, create):
    watch = await create()
    await db.execute(update(Area).values(text="x" * 5000))
    await db.commit()
    listed = (await signed_in.get("/api/watches")).json()[0]["areas"][0]["text"]
    assert (len(listed), listed[-1]) == (200, "…")
    whole = (await signed_in.get(f"/api/watches/{watch['id']}")).json()["areas"][0]["text"]
    assert len(whole) == 5000


async def test_tags_are_tidied(create):
    watch = await create(tags=["  Work ", "work", "", "Home"])
    assert watch["tags"] == ["Work", "Home"]


@pytest.mark.parametrize(
    ("typed", "saved"),
    [
        ("example.com/a", "https://example.com/a"),
        (" https://example.com ", "https://example.com"),
        ("localhost:8080/x", "https://localhost:8080/x"),
        ("http://192.168.1.5", "http://192.168.1.5"),
        ("https://مثال.إختبار/صفحة", "https://مثال.إختبار/صفحة"),
    ],
)
async def test_addresses_people_type(create, typed, saved):
    assert (await create(url=typed))["url"] == saved


@pytest.mark.parametrize(
    "url",
    [
        "ftp://x.com",
        "javascript:alert(1)",
        "file:///etc/passwd",
        "http://",
        "",
        "a b.com",
        "https://x.com:port/",
        "x" * 2001,
    ],
)
async def test_unusable_addresses_are_refused(signed_in, url):
    r = await signed_in.post("/api/watches", json={"url": url, "areas": [DATE]})
    assert (r.status_code, code_of(r)) == (422, "unusable_address")


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ({"areas": []}, "no_areas"),
        ({"areas": [DATE] * 21}, "too_many_areas"),
        ({"every_minutes": 4}, "too_often"),
        ({"active_from": "08:00"}, "invalid_input"),
        ({"active_days": [7]}, "invalid_input"),
        ({"areas": [DATE | {"name": "x" * 101}]}, "invalid_input"),
        ({"loading": "sideways"}, "invalid_input"),
        ({"areas": [DATE | {"rule": "contains", "wanted": " "}]}, "word_missing"),
        ({"areas": [DATE | {"rule": "word"}]}, "word_missing"),
        ({"areas": [DATE | {"rule": "lacks", "wanted": "\u0301"}]}, "word_missing"),
        ({"areas": [DATE | {"rule": "below"}]}, "number_missing"),
        ({"areas": [DATE | {"rule": "above", "wanted": "4,5"}]}, "number_missing"),
        ({"areas": [DATE | {"rule": "above", "wanted": "1e9"}]}, "number_missing"),
        ({"areas": [DATE | {"rule": "sounds"}]}, "invalid_input"),
    ],
)
async def test_unusable_settings_are_refused(signed_in, change, code):
    body = {"url": "https://x.com", "areas": [DATE]} | change
    r = await signed_in.post("/api/watches", json=body)
    assert (r.status_code, code_of(r)) == (422, code)


async def test_hours_can_be_set_and_cleared(signed_in, create):
    watch = await create(active_from="08:00", active_to="18:00", active_days=[4, 0, 0])
    assert (watch["active_from"], watch["active_to"], watch["active_days"]) == ("08:00", "18:00", [0, 4])
    r = await signed_in.patch(f"/api/watches/{watch['id']}", json={"active_from": None, "active_to": None})
    assert (r.json()["active_from"], r.json()["active_to"]) == (None, None)
    r = await signed_in.patch(f"/api/watches/{watch['id']}", json={"active_from": "08:00"})
    assert code_of(r) == "invalid_input"


async def test_a_watch_that_does_not_exist(signed_in):
    for method, end in [
        ("GET", ""),
        ("PATCH", ""),
        ("DELETE", ""),
        ("POST", "/check"),
        ("POST", "/duplicate"),
    ]:
        r = await signed_in.request(method, f"/api/watches/{uuid4()}{end}", json={})
        assert (r.status_code, code_of(r)) == (404, "not_found"), method + end


LIMIT = DATE | {"rule": "below", "wanted": "45.5", "point": ","}


async def test_only_the_part_that_is_told_for_something_else_starts_over(db, signed_in, create):
    watch = await create(areas=[LIMIT, STATUS | {"rule": "added"}])
    await db.execute(update(Area).values(text="50", told="50", known={"number": "50"}))
    await db.commit()
    price, status = watch["areas"]
    for change, starts_over in (({"name": "x"}, False), ({"wanted": "40"}, True)):
        r = await signed_in.patch(f"/api/watches/{watch['id']}", json={"areas": [price | change, status]})
        assert r.status_code == 200, r.text
        db.expire_all()
        areas = (await db.scalars(select(Area).order_by(Area.position))).all()
        assert [a.known is None for a in areas] == [a.text is None for a in areas] == [starts_over, False]
    await signed_in.patch(f"/api/watches/{watch['id']}", json={"url": "https://x.com"})
    assert set(await db.scalars(select(Area.known))) == {None}


async def test_a_copy_has_the_same_rules(signed_in, create):
    watch = await create(areas=[LIMIT, STATUS | {"rule": "contains", "wanted": " In stock "}])
    copy = (await signed_in.post(f"/api/watches/{watch['id']}/duplicate")).json()
    rules = [[a[key] for key in ("rule", "wanted", "point")] for a in copy["areas"]]
    assert rules == [["below", "45.5", ","], ["contains", "In stock", None]]


async def test_what_a_rule_does_not_need_is_dropped(create):
    watch = await create(areas=[LIMIT | {"rule": "gone"}])
    assert (watch["areas"][0]["wanted"], watch["areas"][0]["point"]) == (None, None)


async def test_the_state_of_a_part_in_words(db, signed_in, create):
    watch = await create(areas=[DATE | {"rule": "gone"}])
    await db.execute(update(Area).values(text="x" * 500, known={"seen": True}))
    await db.commit()
    assert (await signed_in.get(f"/api/watches/{watch['id']}")).json()["areas"][0]["now"][:9] == "There: xx"
    listed = (await signed_in.get("/api/watches")).json()[0]["areas"][0]
    assert (len(listed["now"]), len(listed["text"])) == (200, 200)


TAP = {"do": "tap", "path": [{"selector": "#x"}], "tag": "button", "words": "No thanks", "label": ""}


async def test_steps(db, signed_in, create):
    watch = await create(steps=[TAP, {"do": "scroll"}])
    full = TAP | {"path": [{"selector": "#x", "into": None}], "place": None, "needed": True, "careful": False}
    assert (watch["steps"], watch["steps_used"]) == ([full, {"do": "scroll"}], {})
    copy = (await signed_in.post(f"/api/watches/{watch['id']}/duplicate")).json()
    assert copy["steps"] == watch["steps"]


async def test_other_steps_start_every_part_over(db, signed_in, create):
    watch = await create(steps=[TAP])
    used = {"0": "2026-01-01T00:00:00Z"}
    await db.execute(update(Area).values(text="x", told="x", known={}))
    await db.execute(update(Watch).values(steps_used=used, doubtful=True))
    await db.commit()
    for steps, text, left in (
        (watch["steps"], "x", used),
        ([TAP | {"needed": False}], None, {}),
        ([], None, {}),
    ):
        r = await signed_in.patch(f"/api/watches/{watch['id']}", json={"steps": steps})
        assert ([a["text"] for a in r.json()["areas"]], r.json()["steps_used"]) == ([text] * 2, left)
    db.expire_all()
    assert await db.scalar(select(Watch.doubtful)) is False


@pytest.mark.parametrize(
    ("steps", "code"),
    [
        ([{"do": "scroll"}] * 21, "too_many_steps"),
        ([{"do": "type", "words": "x"}], "invalid_input"),
        ([TAP | {"path": []}], "invalid_input"),
        ([TAP | {"path": [{"selector": ""}]}], "invalid_input"),
        ([{"do": "hide", "selector": "#x"}], "invalid_input"),
    ],
)
async def test_steps_that_make_no_sense_are_refused(signed_in, steps, code):
    for path, body in (("watches", {"areas": [DATE]}), ("previews", {})):
        r = await signed_in.post(f"/api/{path}", json={"url": "https://x.com", "steps": steps} | body)
        assert (r.status_code, code_of(r)) == (422, code)


# How a part looks

LOOKS = {"name": "Banner", "selector": "#banner", "exact": True, "rule": "looks", "wanted": "very"}
BOX = {"name": "Box", "selector": None, "rule": "looks", "wanted": "clearly", "box": [0, 100, 300, 200]}


async def test_boxes_and_levels(create):
    areas = (await create(areas=[BOX, LOOKS, LOOKS | {"wanted": None}, LOOKS | {"rule": "replaced"}]))[
        "areas"
    ]
    assert [(a["rule"], a["wanted"], a["box"]) for a in areas] == [
        ("looks", "clearly", [0, 100, 300, 200]),
        ("looks", "very", None),
        ("looks", "clearly", None),
        ("replaced", None, None),
    ]
    assert [a["picture_id"] for a in areas] == [None] * 4


@pytest.mark.parametrize(
    ("area", "code"),
    [
        *(
            (BOX | {"box": box}, "unusable_box")
            for box in (
                [0, 0, 15, 100],
                [0, 0, 100, 15],
                [-1, 0, 100, 100],
                [1200, 0, 100, 100],
                [0, 0, 100, 4001],
                [0, 9950, 100, 100],
                [0, 0, 100],
                [],
            )
        ),
        (BOX | {"box": [0, 0, "x", 100]}, "invalid_input"),
        (BOX | {"selector": "#a"}, "unusable_box"),
        (BOX | {"rule": "changes", "wanted": None}, "unusable_box"),
        (BOX | {"box": None}, "needs_a_part"),
        (BOX | {"box": None, "rule": "replaced"}, "needs_a_part"),
        (LOOKS | {"wanted": "enormously"}, "unknown_level"),
    ],
)
async def test_boxes_and_levels_that_make_no_sense(signed_in, area, code):
    r = await signed_in.post("/api/watches", json={"url": "https://x.com", "areas": [area]})
    assert (r.status_code, code_of(r)) == (422, code)


async def test_what_starts_a_picture_over(db, signed_in, create, clock, monkeypatch, tmp_path):
    monkeypatch.setattr(store, "folder", lambda: tmp_path)
    watch = await create(areas=[BOX, LOOKS])
    picture = await store.save(db, b"x", (1, 1), {}, clock())
    known = {"browser": "1", "covered": {}}

    async def then(**change):
        values = {"text": "", "known": known, "picture_id": picture.id}
        await db.execute(update(Area).values(**values))
        await db.commit()
        r = await signed_in.patch(f"/api/watches/{watch['id']}", json=change)
        return [area["picture_id"] is not None for area in r.json()["areas"]]

    box, looks = (
        {**area, "id": saved["id"]} for area, saved in zip([BOX, LOOKS], watch["areas"], strict=True)
    )
    assert await then(name="Other") == [True, True]
    listed = (await signed_in.get("/api/watches")).json()[0]["areas"]
    assert [area["now"] for area in listed] == ["Looks the same"] * 2
    assert await then(areas=[box | {"name": "B"}, looks]) == [True, True]
    assert await then(areas=[box | {"box": [0, 100, 300, 201]}, looks]) == [False, True]
    assert await then(areas=[box, looks | {"wanted": "little"}]) == [False, False]
    assert await then(steps=[{"do": "scroll"}]) == [False, False]
    await then(name="Again")
    copy = (await signed_in.post(f"/api/watches/{watch['id']}/duplicate")).json()
    assert [(a["box"], a["wanted"], a["picture_id"]) for a in copy["areas"]] == [
        ([0, 100, 300, 200], "clearly", None),
        (None, "little", None),
    ]
