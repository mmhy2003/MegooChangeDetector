from uuid import uuid4

import pytest

from app.checks.decide import AreaBefore, decide
from app.pages.reading import Reading

MISSING = Reading(None, None)


def there(text):
    return Reading(text, (0, 0, 10, 10))


def decide_one(before, reading, may_disappear=False):
    area = AreaBefore(uuid4(), "Date", before, may_disappear)
    return area.id, decide([area], [reading])


@pytest.mark.parametrize("now", ["14 January", ""])
def test_never_read_before(now):
    id, decision = decide_one(None, there(now))
    assert decision.new_texts == {id: now}
    assert not decision.changed
    assert not decision.look_again


def test_the_same():
    _, decision = decide_one("14 January", there("14 January"))
    assert (decision.changed, decision.new_texts, decision.missing, decision.look_again) == (
        [],
        {},
        [],
        False,
    )


@pytest.mark.parametrize("after", ["2 February", "١٤ يناير"])
def test_different(after):
    id, decision = decide_one("14 January", there(after))
    (changed,) = decision.changed
    assert (changed.id, changed.name, changed.before, changed.after) == (id, "Date", "14 January", after)
    assert decision.new_texts == {id: after}
    assert not decision.look_again


def test_appearing():
    _, decision = decide_one("", there("On hold"))
    assert (decision.changed[0].before, decision.changed[0].after) == ("", "On hold")
    assert not decision.look_again


def test_emptied():
    _, decision = decide_one("On hold", there(""))
    assert (decision.changed[0].before, decision.changed[0].after) == ("On hold", "")
    assert decision.look_again


@pytest.mark.parametrize("before", [None, "", "14 January"])
def test_missing(before):
    id, decision = decide_one(before, MISSING)
    assert decision.missing == [id]
    assert not decision.changed
    assert not decision.new_texts
    assert decision.look_again


def test_missing_but_it_may_disappear():
    id, decision = decide_one("On hold", MISSING, may_disappear=True)
    assert (decision.changed[0].before, decision.changed[0].after) == ("On hold", "")
    assert decision.new_texts == {id: ""}
    assert not decision.missing
    assert decision.look_again


def test_still_gone_and_it_may_disappear():
    _, decision = decide_one("", MISSING, may_disappear=True)
    assert (decision.changed, decision.missing, decision.look_again) == ([], [], False)


def test_never_seen_and_it_may_disappear():
    id, decision = decide_one(None, MISSING, may_disappear=True)
    assert decision.new_texts == {id: ""}
    assert not decision.changed


def test_a_missing_area_does_not_hide_a_change_in_another():
    date, status = (
        AreaBefore(uuid4(), "Date", "14 January", False),
        AreaBefore(uuid4(), "Status", "Ok", False),
    )
    decision = decide([date, status], [there("2 February"), MISSING])
    assert [c.id for c in decision.changed] == [date.id]
    assert decision.missing == [status.id]
    assert decision.look_again
