from datetime import timedelta
from uuid import UUID

import pytest
from sqlalchemy import select, update

from app.changes.models import Change
from app.fetching.request import Saved, open_saved
from app.jobs.models import Job
from app.watches import service
from app.watches.models import Area, Watch

STATE = {
    "name": "orders 4821, state",
    "selector": None,
    "path": [{"name": "orders"}, {"by": "id", "is": "4821"}, {"name": "state"}],
}
LIST = {"name": "orders", "selector": None, "path": [{"name": "orders"}], "rule": "added", "new_by": "id"}
REQUEST = {
    "method": "POST",
    "body": '{"q": 1}',
    "headers": [{"name": "Authorization", "value": "Bearer SECRET-1"}],
    "params": [{"name": "api_key", "value": "SECRET-2"}],
}
AS_SAVED = {
    "method": "POST",
    "body": '{"q": 1}',
    "headers": [{"name": "Authorization", "value": None}],
    "params": [{"name": "api_key", "value": None}],
}
URL = "https://api.supplier.com/v1/orders"


@pytest.fixture
def create(signed_in):
    async def create(status=201, **changes):
        body = {"kind": "api", "url": URL, "areas": [STATE, LIST], "request": REQUEST} | changes
        r = await signed_in.post("/api/watches", json=body)
        assert r.status_code == status, r.text
        return r.json() if status == 201 else r.json()["detail"]["code"]

    return create


@pytest.fixture
def edit(signed_in, create, db):
    """Edits a watch that has been checked. Gives back the answer, and what's in the database after that."""

    async def edit(status=200, watch=None, **changes):
        watch = watch or await create()
        await db.execute(update(Area).values(text="shipped", known={"digest": "x"}))
        await db.execute(update(Watch).values(shape={"kind": "group"}))
        await db.commit()
        r = await signed_in.patch(f"/api/watches/{watch['id']}", json=changes)
        assert r.status_code == status, r.text
        db.expire_all()
        return r.json() if status == 200 else r.json()["detail"], await db.get(Watch, UUID(watch["id"]))

    return edit


def sent(watch):
    request = open_saved(watch.url, Saved(watch.request, watch.request_values))
    return request.headers + request.params


SECRETS = [("Authorization", "Bearer SECRET-1"), ("api_key", "SECRET-2")]


async def test_create_and_read(signed_in, create, db, clock):
    watch = await create()
    assert (watch["kind"], watch["name"], watch["can_be_opened"]) == ("api", "api.supplier.com", False)
    names = {"headers": ["Authorization"], "params": ["api_key"]}
    assert watch["request"] == {"method": "POST", "body": '{"q": 1}'} | names
    assert [area["path"] for area in watch["areas"]] == [STATE["path"], LIST["path"]]
    assert [area["new_by"] for area in watch["areas"]] == [None, "id"]
    read = await signed_in.get(f"/api/watches/{watch['id']}")
    assert read.json() == watch
    assert (await signed_in.get("/api/watches")).json() == [watch]
    row = await db.get(Watch, UUID(watch["id"]))
    assert sent(row) == SECRETS
    assert "SECRET" not in read.text + str(row.request) and b"SECRET" not in row.request_values
    (job,) = await db.scalars(select(Job))
    assert (job.kind, job.subject, job.run_at, job.urgent) == ("fetch", row.id, clock(), True)


async def test_can_be_opened(create):
    plain = {"method": "GET", "body": "", "headers": [], "params": []}
    assert (await create(request=plain))["can_be_opened"]
    assert (await create(request=None))["request"] == plain
    assert not (await create(request=plain | {"method": "POST"}))["can_be_opened"]
    assert not (await create(request=plain | {"params": REQUEST["params"]}))["can_be_opened"]


async def test_what_you_can_do_with_it(signed_in, create, db, clock):
    watch = await create()
    at = f"/api/watches/{watch['id']}"

    async def job():
        db.expire_all()
        return [(job.kind, job.run_at - clock()) for job in await db.scalars(select(Job))]

    assert (await signed_in.post(f"{at}/pause")).json()["next_check_at"] is None
    assert await job() == []
    assert (await signed_in.post(f"{at}/resume")).status_code == 200
    await db.execute(update(Job).values(run_at=clock() + timedelta(hours=1)))
    await db.commit()
    await signed_in.post(f"{at}/check")
    assert await job() == [("fetch", timedelta(0))]
    await db.execute(update(Job).values(taken_until=clock() + timedelta(minutes=1)))
    await db.commit()
    assert (await signed_in.get(at)).json()["checking"]
    many = {"ids": [watch["id"]], "action": "delete"}
    assert (await signed_in.post("/api/watches/many", json=many)).json()["done"] == 1
    assert await job() == []


@pytest.mark.parametrize("request_", [{}, {"request": AS_SAVED}])
async def test_an_edit_of_something_else_keeps_everything(edit, create, request_):
    watch = await create()
    areas = [{**area, "name": "Another name"} for area in watch["areas"]]
    # As the form sends it, which doesn't know that the first check has settled this one.
    changes = {"kind": "api", "url": URL, "every_minutes": 30, "areas": areas, "login_id": None}
    answer, row = await edit(watch=watch, **changes, **request_)
    assert (answer["every_minutes"], sent(row)) == (30, SECRETS)
    assert [area.text for area in row.areas] == ["shipped", "shipped"]
    assert row.shape == {"kind": "group"}


async def test_what_was_settled_stays(edit, create, db):
    watch = await create(areas=[{**LIST, "new_by": None}])
    await db.execute(update(Area).values(new_by="id"))
    _, row = await edit(watch=watch, areas=watch["areas"])
    assert (row.areas[0].new_by, row.areas[0].text) == ("id", "shipped")
    _, row = await edit(watch=watch, areas=[{**watch["areas"][0], "new_by": ""}])
    assert (row.areas[0].new_by, row.areas[0].text) == ("", None)


async def test_another_rule_starts_only_this_one_over(edit, create):
    watch = await create()
    first, second = watch["areas"]
    _, row = await edit(watch=watch, areas=[{**first, "rule": "contains", "wanted": "x"}, second])
    assert [area.text for area in row.areas] == [None, "shipped"]
    assert row.shape == {"kind": "group"}


@pytest.mark.parametrize(
    "changes",
    [
        {"url": f"{URL}?page=2"},
        {"request": AS_SAVED | {"method": "GET"}},
        {"request": AS_SAVED | {"body": "{}"}},
        {"request": AS_SAVED | {"params": []}},
        {"request": AS_SAVED | {"headers": [{"name": "Authorization", "value": "Bearer SECRET-3"}]}},
    ],
)
async def test_another_request_starts_all_over(edit, changes):
    _, row = await edit(**changes)
    assert [area.text for area in row.areas] == [None, None]
    assert (row.shape, row.areas[0].known) == (None, None)


async def test_a_key_stays_with_its_site(edit, create):
    elsewhere = "https://evil.example/v1/orders"
    for changes in ({"url": elsewhere}, {"url": elsewhere, "request": AS_SAVED}):
        error, row = await edit(422, **changes)
        assert error["code"] == "secret_missing"
        assert error["message"] == "Enter the values of the headers again. They belonged to another site."
        assert row.url == URL
    _, row = await edit(url=elsewhere, request=REQUEST)
    assert (row.url, sent(row)) == (elsewhere, SECRETS)
    watch = await create(url="http://api.supplier.com/v1/orders")
    _, row = await edit(watch=watch, url=URL)
    assert (row.url, sent(row)) == (URL, SECRETS)
    watch = await create(request=None)
    assert (await edit(watch=watch, url=elsewhere))[1].url == elsewhere


async def test_a_key_that_can_not_be_read(edit, create, db):
    watch = await create()
    await db.execute(update(Watch).values(request_values=b"\x01broken"))
    await db.commit()
    error, _ = await edit(422, watch=watch, request=AS_SAVED)
    assert (error["code"], error["message"]) == ("secret_missing", "Enter the value of “Authorization”.")
    _, row = await edit(watch=watch, request=REQUEST)
    assert sent(row) == SECRETS


async def test_duplicate(signed_in, create, db):
    watch = await create()
    copy = (await signed_in.post(f"/api/watches/{watch['id']}/duplicate")).json()
    assert (copy["name"], copy["request"]) == ("api.supplier.com (copy)", watch["request"])
    assert [area["path"] for area in copy["areas"]] == [area["path"] for area in watch["areas"]]
    assert sent(await db.get(Watch, UUID(copy["id"]))) == SECRETS


@pytest.mark.parametrize(
    ("changes", "code"),
    [
        ({"url": "https://name:secret@a.example/"}, "password_in_address"),
        ({"url": "https://name@a.example/"}, "password_in_address"),
        ({"areas": [{**STATE, "path": None}]}, "no_value"),
        ({"areas": [{**STATE, "path": [{"name": "a", "at": 1}]}]}, "invalid_input"),
        ({"areas": [{**STATE, "path": [{"by": "id"}]}]}, "invalid_input"),
        ({"areas": [{**STATE, "path": [{"at": -1}]}]}, "invalid_input"),
        ({"areas": [{**STATE, "rule": "becomes", "wanted": "maybe"}]}, "word_missing"),
        ({"areas": [STATE] * 21}, "too_many_areas"),
        ({"areas": [{**STATE, "rule": "picture"}]}, "rule_for_pages"),
        ({"areas": [{**STATE, "rule": "appears"}]}, "rule_for_pages"),
        ({"areas": [{**STATE, "selector": "#a", "rule": "looks"}]}, "rule_for_pages"),
        ({"request": {"headers": [{"name": "Host", "value": "x"}]}}, "header_not_allowed"),
        ({"request": AS_SAVED}, "secret_missing"),
    ],
)
async def test_not_accepted(create, changes, code):
    assert await create(422, **changes) == code


async def test_the_kind_is_fixed(edit, signed_in):
    assert (await edit(422, kind="page"))[0]["code"] == "kind_fixed"
    body = {"url": "https://a.example", "areas": [{"name": "All", "selector": None}]}
    page = (await signed_in.post("/api/watches", json=body)).json()
    assert (page["kind"], page["request"], page["can_be_opened"]) == ("page", None, True)
    r = await signed_in.patch(f"/api/watches/{page['id']}", json={"kind": "api"})
    assert r.json()["detail"]["code"] == "kind_fixed"
    for area in ({"rule": "becomes", "wanted": "true"}, {"path": []}):
        r = await signed_in.post("/api/watches", json=body | {"areas": [body["areas"][0] | area]})
        assert r.json()["detail"]["code"] == "rule_for_apis"


async def test_what_only_pages_have_is_not_kept(create, db):
    steps = [{"do": "scroll"}]
    area = {**STATE, "selector": "#x", "exact": True, "box": None}
    watch = await create(steps=steps, loading="browser", areas=[area])
    assert (watch["steps"], watch["loading"], watch["login"]) == ([], "automatic", None)
    assert (watch["areas"][0]["selector"], watch["areas"][0]["exact"]) == (None, False)


async def test_a_change_has_no_address_that_can_not_be_opened(create, signed_in, db, clock):
    watch = await create()
    change = Change(watch_id=UUID(watch["id"]), found_at=clock(), texts=[], description="Something")
    db.add(change)
    await db.commit()
    assert (await signed_in.get(f"/api/changes/{change.id}")).json()["url"] is None


# Media

AVATAR = {"name": "Avatar", "selector": None, "path": [{"name": "avatar"}]}


async def test_the_type_of_a_value(create):
    shown = [("picture", "replaced"), ("video", "other_file"), ("sound", "gone"), ("text", "changes")]
    watch = await create(areas=[AVATAR | {"show_as": show_as, "rule": rule} for show_as, rule in shown])
    assert [(area["show_as"], area["rule"], area["address"]) for area in watch["areas"]] == [
        (show_as, rule, None) for show_as, rule in shown
    ]
    assert (await create())["areas"][0]["show_as"] == "text"


@pytest.mark.parametrize(
    ("show_as", "rule", "code"),
    [
        ("picture", "changes", "rule_for_media"),
        ("picture", "other_file", "rule_for_media"),
        ("picture", "looks", "rule_for_media"),
        ("video", "replaced", "rule_for_media"),
        ("sound", "contains", "rule_for_media"),
        ("text", "other_file", "rule_for_media"),
        ("text", "replaced", "rule_for_pages"),
        ("drawing", "changes", "invalid_input"),
    ],
)
async def test_each_type_has_its_rules(create, show_as, rule, code):
    assert await create(422, areas=[AVATAR | {"show_as": show_as, "rule": rule, "wanted": "clearly"}]) == code


async def test_a_page_has_no_types(signed_in):
    for area in ({"show_as": "picture", "rule": "replaced"}, {"rule": "other_file"}):
        areas = [{"name": "All", "selector": "#a"} | area]
        r = await signed_in.post("/api/watches", json={"url": "https://a.example", "areas": areas})
        assert r.json()["detail"]["code"] == "rule_for_apis"


async def test_another_type_starts_only_this_value_over(edit, create, db):
    watch = await create(areas=[AVATAR, STATE])
    await db.execute(update(Area).values(address="https://a.example/a.jpg"))
    first, second = watch["areas"]
    answer, row = await edit(watch=watch, areas=[{**first, "show_as": "picture", "rule": "replaced"}, second])
    assert [(area.text, area.address) for area in row.areas] == [
        (None, None),
        ("shipped", "https://a.example/a.jpg"),
    ]
    assert (answer["areas"][0]["show_as"], sent(row)) == ("picture", SECRETS)
    copy = await signed_copy(db, row)
    assert [(area.show_as, area.address) for area in copy.areas] == [("picture", None), ("text", None)]


async def signed_copy(db, row):
    copy = await service.duplicate(db, row.id, row.created_at)
    await db.commit()
    return copy
