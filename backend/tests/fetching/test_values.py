import pytest

from app.fetching.answer import parse
from app.fetching.client import Raw
from app.fetching.values import digest, entries_of, find, ids_of, text_of


def of(written):
    return parse(Raw(written.encode()), [])


ORDERS = """{"orders": [
  {"id": 4822, "state": "new", "lines": [{"sku": "a", "left": 1}, {"sku": "b", "left": 2}]},
  {"id": "4821", "state": "shipped", "lines": [], "address": {"city.name": "Paris"}}
], "none": null, "total": 3}"""


@pytest.mark.parametrize(
    ("written", "text"),
    [
        ("1249.50", "1249.50"),
        ("9007199254740993", "9007199254740993"),
        ("1e3", "1000"),
        ("-2.5E-3", "-0.0025"),
        ("1e999999", "1e999999"),
        ("1e99999999999999999999999", "1e99999999999999999999999"),
        ("true", "true"),
        ("null", ""),
        ('"a\\u0000b\\ud83d"', "ab"),
        ('"one  line\\nand another"', "one line\nand another"),
        ('{"b": 1, "a": {"c": [1, "x"]}, "d": null}', "b: 1\na: (c: [1, x])\nd:"),
        ('[{"id": 4821, "state": "on\\nhold"}, 7, [1, 2], null]', "id: 4821, state: on hold\n7\n[1, 2]\n"),
        ("[]", ""),
        ("{}", ""),
    ],
)
def test_text(written, text):
    assert text_of(of(written)) == text


def test_digest_ignores_what_is_no_change():
    assert digest(of('{"a": 1249.50, "b": 1e3, "c": -0}')) == digest(of('{"c": 0, "b": 1000, "a": 1249.5}'))
    assert digest(of("[1, 2]")) != digest(of("[2, 1]"))
    assert digest(of("1" * 40 + "1")) != digest(of("1" * 40 + "2"))
    different = ("1", '"1"', "true", '"true"', "null", '""', "[]", "{}", "10", '"[]"')
    assert len({digest(of(v)) for v in different}) == len(different)


def test_finds():
    answer = of(ORDERS)
    state = [{"name": "orders"}, {"by": "id", "is": "4821"}, {"name": "state"}]
    assert find(answer, state).value == "shipped"
    assert find(answer, [{"name": "orders"}, {"by": "id", "is": "4822"}, {"name": "state"}]).value == "new"
    assert find(answer, [{"name": "orders"}, {"at": 0}, {"name": "state"}]).value == "new"
    left = [{"name": "orders"}, {"at": 0}, {"name": "lines"}, {"by": "sku", "is": "b"}, {"name": "left"}]
    assert find(answer, left).value == "2"
    city = [{"name": "orders"}, {"at": 1}, {"name": "address"}, {"name": "city.name"}]
    assert find(answer, city).value == "Paris"
    assert find(answer, []).value is answer
    none = find(answer, [{"name": "none"}])
    assert (none.there, none.value) == (True, None)


@pytest.mark.parametrize(
    ("path", "certain", "left_a_list"),
    [
        ([{"name": "gone"}], True, False),
        ([{"name": "orders"}, {"by": "id", "is": "1"}], True, True),
        ([{"name": "orders"}, {"by": "id", "is": "1"}, {"name": "state"}], True, True),
        ([{"name": "orders"}, {"by": "id", "is": "1"}, {"name": "address"}, {"name": "x"}], True, True),
        ([{"name": "orders"}, {"at": 2}, {"name": "state"}], True, True),
        ([{"name": "orders"}, {"at": 0}, {"name": "gone"}], True, False),
        ([{"name": "orders"}, {"at": 1}, {"name": "lines"}, {"at": 0}], True, True),
        # What it was in isn't there either
        ([{"name": "gone"}, {"name": "x"}], False, False),
        ([{"name": "gone"}, {"by": "id", "is": "4821"}], False, False),
        ([{"name": "orders"}, {"at": 0}, {"name": "address"}, {"name": "x"}], False, False),
        ([{"name": "none"}, {"name": "x"}], False, False),
        # Something else is there
        ([{"name": "orders"}, {"name": "x"}], False, False),
        ([{"name": "total"}, {"at": 0}], False, False),
        ([{"at": 0}], False, False),
    ],
)
def test_does_not_find(path, certain, left_a_list):
    found = find(of(ORDERS), path)
    assert (found.there, found.certain, found.left_a_list) == (False, certain, left_a_list)


def test_two_with_the_same_id():
    found = find(of('[{"id": 1, "a": 2}, {"id": "1", "a": 3}]'), [{"by": "id", "is": "1"}, {"name": "a"}])
    assert (found.there, found.certain) == (False, False)


@pytest.mark.parametrize(
    ("entries", "ids"),
    [
        ('[{"id": 1, "state": "new", "total": 5}, {"id": 2, "state": "new", "total": 5}]', ["id"]),
        ('[{"title": "a", "orderId": 1, "sku": "x", "name": "n"}, {"title": "b", "orderId": 2, "sku": "y", "name": "m"}]', ["sku", "orderId", "name"]),
        ('[{"_id": "x", "uuid": "a", "order_id": 1}, {"_id": "y", "uuid": "b", "order_id": 2}]', ["_id", "uuid", "order_id"]),
        ('[{"paid": 1, "valid": 3, "price": 1}, {"paid": 2, "valid": 4, "price": 2}]', []),
        ('[{"id": 1}, {"id": 1}]', []),
        ('[{"id": 1}, {"id": "1"}]', []),
        ('[{"id": 1}, 2]', []),
        ('[{"id": 1}, {"name": "x"}]', []),
        ('[{"id": true}, {"id": false}]', []),
        ('[{"id": ""}, {"id": "a"}]', []),
        ('[{"id": 1, "name": "a"}]', ["id"]),
        ('[{"name": "a", "sku": "b"}]', []),
        ("[1, 2]", []),
        ("[]", []),
    ],
)  # fmt: skip
def test_ids(entries, ids):
    assert ids_of(of(entries)) == ids


def test_entries():
    before = entries_of(
        of('[{"id": 1, "state": "new"}, {"id": 2, "state": "new"}, {"x": 1.0}, {"id": 3}, {"id": 3}]'), "id"
    )
    after = entries_of(
        of('[{"id": 1, "state": "sent"}, {"id": 2.0, "state": "new"}, {"x": 1}, {"id": 3}]'), "id"
    )
    assert [entry.text for entry in after] == ["id: 1, state: sent", "id: 2.0, state: new", "x: 1", "id: 3"]
    assert before[0].mark == after[0].mark
    assert before[2].mark == after[2].mark  # it has no id, and looks the same
    assert before[3].mark == before[4].mark != after[3].mark  # two have this id
    assert len({entry.mark for entry in after}) == 4
    by_look = [entries_of(of(f'[{{"id": 1, "state": "{state}"}}]'), "") for state in ("new", "sent")]
    assert by_look[0][0].mark != by_look[1][0].mark
