import pytest

from app.changes.describe import describe
from app.changes.models import ChangedText


def changed(name, before, after):
    return ChangedText(name=name, before=before, after=after)


@pytest.mark.parametrize(
    ("before", "after", "expected"),
    [
        ("14 January", "2 February", "Date: 14 January → 2 February"),
        ("", "On hold", "Date appeared: “On hold”"),
        ("On hold", "", "Date is gone"),
        ("", "x" * 61, f"Date appeared: “{'x' * 59}…”"),
        ("a\nb\nc", "a\nd\nc\ne", "Date changed: 2 added, 1 removed"),
        ("a\nb", "b\na", "Date changed: 1 added, 1 removed"),
        ("x" * 61, "y", "Date changed: 1 added, 1 removed"),
        ("a\nb", "a\nb\nc", "Date changed: 1 added"),
        ("a\nb\nc", "a\nb", "Date changed: 1 removed"),
        ("مؤكد", "معلق", "Date: مؤكد → معلق"),
    ],
)
def test_one_area(before, after, expected):
    assert describe([changed("Date", before, after)]) == expected


def test_several_areas():
    date, status, note = changed("Date", "1", "2"), changed("Status", "a", "b"), changed("Note", "", "x")
    assert describe([date, status]) == "Date: 1 → 2 and 1 more"
    assert describe([date, status, note]) == "Date: 1 → 2 and 2 more"


def test_a_rule_has_its_own_sentence():
    price, date = changed("Price", "€50", "€44"), changed("Date", "1", "2")
    price.said = "Price: €50 → €44, below 45"
    assert describe([price, date]) == "Price: €50 → €44, below 45 and 1 more"
