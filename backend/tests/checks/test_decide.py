from uuid import uuid4

import pytest

from app.checks.decide import AreaBefore, decide
from app.checks.rules import Rule
from app.pages.reading import Lost, Reading

MISSING = Reading(None, None, seen=False)
UNSURE = Reading(None, None, seen=False, unsure=True)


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
    assert (changed.id, changed.name) == (id, "Date")
    assert (changed.outcome.before, changed.outcome.after) == ("14 January", after)
    assert decision.new_texts == {id: after}
    assert not decision.look_again


def test_appearing():
    _, decision = decide_one("", there("On hold"))
    assert (decision.changed[0].outcome.before, decision.changed[0].outcome.after) == ("", "On hold")
    assert not decision.look_again


def test_emptied():
    _, decision = decide_one("On hold", there(""))
    assert (decision.changed[0].outcome.before, decision.changed[0].outcome.after) == ("On hold", "")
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
    assert (decision.changed[0].outcome.before, decision.changed[0].outcome.after) == ("On hold", "")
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


RULES = ["changes", "contains", "lacks", "below", "above", "gone", "added", "word", "picture", "appears"]
KNOWN = {
    "gone": {"seen": True, "ever": True},
    "contains": {"had": False},
    "lacks": {"had": True},
    "below": {"number": "50", "shown": "50"},
    "above": {"number": "50", "shown": "50"},
    "added": {"lines": []},
    "word": {"lines": []},
    "picture": {"pictures": []},
    "appears": {"pictures": []},
}


def with_rule(code, wanted=None, may_disappear=False, name="Date"):
    wanted = wanted or ("45" if code in ("below", "above") else "sale")
    return AreaBefore(uuid4(), name, "50", may_disappear, Rule(code, wanted), KNOWN.get(code, {}))


@pytest.mark.parametrize("code", RULES)
def test_what_can_not_be_found(code):
    for may_disappear in (False, True):
        area = with_rule(code, may_disappear=may_disappear)
        unsure, missing = decide([area], [UNSURE]), decide([area], [MISSING])
        if code == "gone":
            assert (unsure.missing, unsure.changed, unsure.known) == ([area.id], [], {})
            assert [c.outcome.said for c in missing.changed] == ["Date is gone"]
        else:
            assert bool(unsure.missing) == bool(missing.missing) == (not may_disappear)
            assert len(missing.changed) == (code in ("changes", "lacks") and may_disappear)
        assert missing.look_again


def test_what_is_worth_telling_comes_first():
    names = {"no": with_rule("below", name="no"), "ai": with_rule("changes", name="ai")}
    names["yes"] = with_rule("lacks", "50", name="yes")
    decision = decide(list(names.values()), [there("48")] * 3)
    assert [(c.name, c.outcome.decides) for c in decision.changed] == [(n, n) for n in ("yes", "ai", "no")]


def test_what_to_look_at():
    area = AreaBefore(uuid4(), "Date", "x", False, Rule("gone"), {"seen": True, "ever": True, "lost": None})
    assert area.target("#a", True).track
    lost = Lost("p", "x", (), ("main",))
    known = decide([area], [Reading("x", (0, 0, 1, 1), lost=lost)]).known[area.id]
    assert AreaBefore(uuid4(), "Date", "x", False, Rule("gone"), known).target("#a", True).lost == lost
    plain = with_rule("contains").target("#a", False)
    assert (plain.look, plain.track, plain.lost) == (False, False, None)


@pytest.mark.parametrize(
    ("code", "reading", "same"),
    [
        ("changes", there("50"), True),
        ("changes", Reading("50", (0, 0, 1, 1), pictures=("a",)), True),
        ("changes", there("51"), False),
        ("picture", there("50"), True),
        ("picture", Reading("50", (0, 0, 1, 1), pictures=("a",)), False),
        ("gone", there("50"), True),
        ("gone", Reading("50", (0, 0, 1, 1), seen=False), False),
        ("gone", MISSING, False),
    ],
)
def test_whether_it_is_the_same_as_last_time(code, reading, same):
    assert with_rule(code).is_same(reading) == same


def api_value(before, reading, rule="changes", may_disappear=False, known=None):
    area = AreaBefore(uuid4(), "State", before, may_disappear, Rule(rule), known)
    return area.id, decide([area], [reading])


GONE = Reading(None, None, seen=False, missing_as="entry_missing")
NOT_CERTAIN = Reading(None, None, seen=False, missing_as="value_missing", unsure=True)


def test_a_value_that_is_missing_says_how():
    for reading, code in ((GONE, "entry_missing"), (NOT_CERTAIN, "value_missing")):
        id, decision = api_value("shipped", reading)
        assert (decision.problem, decision.missing) == ((code, [id]), [id])
        assert decision.look_again
        assert not decision.changed


def test_a_value_that_may_disappear():
    id, decision = api_value("shipped", GONE, may_disappear=True)
    assert (decision.changed[0].outcome.before, decision.changed[0].outcome.after) == ("shipped", "")
    assert decision.look_again
    id, decision = api_value("shipped", NOT_CERTAIN, may_disappear=True)
    assert (decision.changed, decision.missing) == ([], [id])


def test_a_value_that_disappears():
    known = {"seen": True, "ever": True}
    _, decision = api_value("shipped", GONE, "gone", known=known)
    assert decision.changed[0].outcome.said == "State is gone"
    id, decision = api_value("shipped", NOT_CERTAIN, "gone", known=known)
    assert (decision.changed, decision.missing) == ([], [id])
