import pytest

from app.logins.signed_in import Marks, Seen, Verdict, compare, judge

TEST, SIGN_IN = "https://x.com/orders", "https://x.com/login"
MENU = ("Products", "Help", "Acme Trading")
INSIDE = Seen(200, TEST, (*MENU, "Hello Sam", "Sign out", "Order 1", "Order 2"))
OUTSIDE = Seen(200, SIGN_IN, (*MENU, "Password", "Log in"))


def test_marks_are_what_only_one_of_them_sees():
    marks = compare(INSIDE, OUTSIDE)
    assert marks.inside == ["Hello Sam", "Sign out", "Order 1", "Order 2"]
    assert marks.outside == ["Password", "Log in"]
    assert (marks.outside_url, marks.outside_status) == (SIGN_IN, 200)


def test_a_page_that_is_the_same_for_everyone_has_no_marks():
    assert compare(INSIDE, Seen(200, TEST, INSIDE.lines)) is None


def test_what_changes_by_itself_is_no_mark():
    """A clock, or an advertisement: the page the user sees and the page opened again differ in it."""
    opened_again = Seen(200, TEST, (*MENU, "It is 10:43"))
    assert compare(opened_again, Seen(200, TEST, (*MENU, "It is 10:44")), live=(*MENU, "It is 10:42")) is None
    assert compare(INSIDE, OUTSIDE, live=(*MENU, "Sign out", "Order 3")).inside == ["Sign out"]


def test_there_are_not_too_many_and_no_long_ones():
    many = Seen(200, TEST, (*[f"line {i}" for i in range(500)], "x" * 61))
    assert len(compare(many, OUTSIDE).inside) == 50
    assert compare(Seen(200, TEST, ("x" * 61,)), OUTSIDE) is None


@pytest.mark.parametrize(
    ("seen", "verdict"),
    [
        (INSIDE, Verdict.SIGNED_IN),
        (Seen(200, TEST + "?page=1", (*MENU, "Sign out", "Order 8", "Order 9")), Verdict.SIGNED_IN),
        (OUTSIDE, Verdict.SIGNED_OUT),
        (Seen(200, SIGN_IN + "?next=%2Forders", INSIDE.lines), Verdict.SIGNED_OUT),
        (Seen(200, TEST, (*MENU, "Log in", "Password")), Verdict.SIGNED_OUT),  # at the same address
        (Seen(200, TEST, (*MENU, "Order 1", "Log in", "Password")), Verdict.SIGNED_OUT),
        (Seen(200, TEST, (*MENU, "Something new")), Verdict.UNCLEAR),
        (Seen(200, TEST, ()), Verdict.UNCLEAR),
        (Seen(401, TEST, ()), Verdict.SIGNED_OUT),
    ],
)
def test_judging(seen, verdict):
    assert judge(seen, TEST, SIGN_IN, compare(INSIDE, OUTSIDE)) == verdict


def test_the_sign_in_page_can_be_the_test_page():
    marks = compare(Seen(200, "https://x.com/", ("Sign out",)), Seen(200, "https://x.com/", ("Log in",)))
    assert marks.outside_url is None
    assert (
        judge(Seen(200, "https://x.com/", ("Sign out",)), "https://x.com", "https://x.com/", marks)
        == "signed_in"
    )


def test_a_site_that_answers_strangers_with_an_error():
    """Some say that a page doesn't exist, to those who may not know about it."""
    marks = compare(INSIDE, Seen(404, TEST, ()))
    assert judge(Seen(404, TEST, ()), TEST, SIGN_IN, marks) == Verdict.SIGNED_OUT
    assert judge(INSIDE, TEST, SIGN_IN, marks) == Verdict.SIGNED_IN


def test_marks_can_be_stored():
    marks = compare(INSIDE, OUTSIDE)
    assert Marks.from_json(marks.to_json()) == marks
