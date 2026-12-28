"""What differences between pictures mean."""

from uuid import uuid4

import pytest
from PIL import Image, ImageDraw

from app.checks.decide import AreaBefore, decide
from app.checks.rules import Rule
from app.pages.reading import Reading, Target
from app.pages.shots import Shot
from tests.pictures.photos import BLUE, RED, jpeg, product

MISSING = Reading(None, None, seen=False)
SIZE = (800, 400)


def surface(percent, colour="red"):
    """White, with that much of it in another colour, from the left."""
    image = Image.new("RGB", SIZE, "white")
    if percent:
        ImageDraw.Draw(image).rectangle((0, 0, round(SIZE[0] * percent / 100) - 1, SIZE[1]), fill=colour)
    return jpeg(image)


def looks(image, **more):
    if isinstance(image, int):
        image = surface(image)
    return Reading("", (0, 0, *SIZE), shot=Shot(image, SIZE, **more))


class Part:
    """One part from check to check."""

    def __init__(self, code="looks", level="clearly", may_disappear=False):
        self.rule, self.may_disappear = Rule(code, level if code == "looks" else None), may_disappear
        self.id, self.text, self.known, self.picture = uuid4(), None, None, None

    @property
    def before(self):
        return AreaBefore(
            self.id, "Banner", self.text, self.may_disappear, self.rule, self.known, picture=self.picture
        )

    def check(self, *readings, browser="1"):
        """Loads the page again with the last reading, if that's necessary. What is told, or the problem."""
        self.loads = 1
        readings = [looks(r) if isinstance(r, (int, bytes)) else r for r in readings]
        decision = decide([self.before], readings[:1], browser=browser)
        if decision.look_again:
            self.loads = 2
            decision = decide([self.before], readings[-1:], readings[:1], browser=browser)
        self.decision = decision
        self.known = decision.known.get(self.id, self.known)
        self.text = decision.new_texts.get(self.id, self.text)
        if self.id in decision.new_shots:
            self.picture = decision.new_shots[self.id].image
        if decision.troubles:
            assert not decision.changed
            return decision.troubles[self.id]
        return decision.changed[0].outcome.said if decision.changed else None


def test_the_first_time_the_page_is_loaded_twice():
    part = Part()
    assert part.check(10) is None
    assert (part.loads, part.picture) == (2, surface(10))
    assert part.check(10) is None
    assert part.loads == 1


@pytest.mark.parametrize(
    ("level", "near_miss", "enough", "said"),
    [("little", 0, 1, "1%"), ("clearly", 4, 6, "6%"), ("very", 24, 26, "26%")],
)
def test_each_level_with_a_near_miss(level, near_miss, enough, said):
    part = Part(level=level)
    part.check(0)
    assert part.check(near_miss) is None
    assert part.loads == 1
    assert part.check(enough) == f"Banner looks different ({said})"
    assert part.loads == 2
    outcome = part.decision.changed[0].outcome
    assert (outcome.decides, outcome.before, outcome.after) == ("yes", "", "")
    ((left, _, width, height),) = outcome.places
    assert (left, height) == (0, 400) and abs(width - enough * 8) <= 8
    assert part.check(enough) is None  # it's what everything is compared with now


def test_small_steps_add_up():
    part = Part()
    part.check(0)
    assert [part.check(percent) for percent in (2, 4, 6, 8, 10)] == [
        None,
        None,
        "Banner looks different (6%)",
        None,
        None,
    ]


def test_another_picture():
    part = Part("replaced")
    red, blue = jpeg(product(RED)), jpeg(product(BLUE))
    assert part.check(red) is None
    assert part.check(jpeg(product(RED), 40, (200, 150))) is None
    assert part.loads == 1
    assert part.check(blue) == "Banner is different"
    assert part.decision.changed[0].outcome.places == ()
    assert part.check(blue) is None


def test_a_difference_is_only_believed_when_it_stays():
    part = Part()
    assert part.check(0, 50) == "part_moves"  # from the first check on
    assert part.picture is None
    part.check(0)
    assert part.check(50, 0) is None  # the page wasn't complete the first time
    assert part.check(50, looks(surface(50, "blue"))) == "part_moves"
    assert part.picture == surface(0)
    assert part.check(0) is None


def test_a_little_that_is_always_different():
    """Such as a counter of visitors in a large banner."""
    part = Part(level="clearly")
    assert part.check(0, 2) is None
    assert part.check(1) is None
    part = Part(level="little")
    assert part.check(0, 2) == "part_moves"


def test_a_new_browser_draws_a_little_differently():
    part = Part(level="little")
    part.check(0)
    assert part.check(3, browser="2") is None
    assert (part.picture, part.loads) == (surface(3), 1)
    assert part.check(3 + 2, browser="2") == "Banner looks different (2%)"
    assert part.check(5 + 8, browser="3") == "Banner looks different (8%)"
    # Without any difference, it's known all the same.
    part.check(13, browser="4")
    assert part.check(16, browser="4") == "Banner looks different (3%)"


def test_something_in_the_way():
    part = Part()
    part.check(0)
    assert part.check(looks(80, covered=(("popup", 20),))) == "part_covered"
    assert part.loads == 2
    assert part.check(looks(80, covered=(("popup", 20),)), looks(0)) is None  # only the first time
    assert part.check(0) is None


def test_something_that_was_in_the_way_when_it_was_chosen():
    part = Part()
    assert part.check(looks(80, covered=(("popup", 20),))) is None
    assert part.check(looks(81, covered=(("popup", 20),))) is None
    assert part.loads == 1
    assert part.check(0) is None  # that's how it looks without it
    assert part.picture == surface(0)
    assert part.check(looks(80, covered=(("popup", 20),))) == "part_covered"


def test_a_popup_over_a_part_that_something_else_covers_anyway():
    """Such as a header that stays in its place."""
    part, header = Part(), (("header", 5),)
    part.check(looks(0, covered=header))
    assert part.check(looks(0, covered=header)) is None
    assert part.check(looks(80, covered=(("div.popup", 20), ("header", 5)))) == "part_covered"
    assert part.check(looks(50, covered=header)) == "Banner looks different (50%)"


def test_a_popup_without_a_name_over_something_else_without_one():
    part, chat = Part(), (("div", 6),)
    part.check(looks(5, covered=chat))
    assert part.check(looks(6, covered=(("div", 9),))) is None  # a little more or less is the same one
    assert part.check(looks(80, covered=(("div", 25),))) == "part_covered"
    assert part.check(looks(5, covered=chat)) is None


def test_a_popup_that_comes_only_sometimes_while_choosing():
    part = Part()
    assert part.check(looks(80, covered=(("popup", 20),)), 0) is None
    assert part.picture == surface(0)
    part = Part()
    assert part.check(0, looks(80, covered=(("popup", 20),))) == "part_covered"


@pytest.mark.parametrize("code", ["looks", "replaced"])
def test_not_loaded(code):
    missing = Reading("", (0, 0, *SIZE), shot=Shot(None, SIZE, "not_loaded"))
    part = Part(code)
    assert part.check(missing) == "not_loaded"
    assert part.loads == 2
    assert part.check(missing, 0) is None
    assert part.picture == surface(0)
    assert part.check(missing, 0) is None
    assert part.check(missing) == "not_loaded"
    assert part.check(0) is None


def test_an_image_in_it_that_is_missing():
    part, missing = Part(), ("/photo",)
    part.check(0)
    assert part.check(looks(40, missing=missing)) == "not_loaded"
    assert part.loads == 2
    assert part.check(looks(40, missing=missing), 0) is None
    assert part.check(0) is None
    # One that wasn't there from the start is none of our business. Until it's there.
    part = Part()
    part.check(looks(0, missing=missing))
    assert part.picture == surface(0)
    assert part.check(looks(30, missing=missing)) == "Banner looks different (30%)"
    assert part.check(looks(80, missing=(*missing, "/other"))) == "not_loaded"
    assert part.check(60) is None
    assert part.picture == surface(60)


@pytest.mark.parametrize(
    ("first", "code"),
    [
        (Reading("", (0, 0, *SIZE), shot=Shot(None, SIZE, "not_loaded")), "not_loaded"),
        (Reading("", (0, 0, *SIZE), shot=Shot(None, SIZE, "moves")), "part_moves"),
        (looks(90, covered=(("div.popup", 20),)), "part_covered"),
        (looks(90, missing=("/photo",)), "not_loaded"),
    ],
    ids=["not loaded", "moving", "covered", "without an image"],
)
def test_a_difference_after_trouble_is_not_confirmed(first, code):
    part = Part()
    part.check(0)
    before = part.before
    decision = decide([before], [looks(50)], [first], browser="1")
    assert (decision.troubles, decision.changed) == ({part.id: code}, [])


def test_a_part_that_is_another_one_at_random():
    """Such as a banner of which there are two. Both loads can show the same one."""
    part = Part()
    part.check(0)
    assert part.check(50, 0) is None  # so it varies
    assert [part.check(50), part.check(50), part.check(0), part.check(50)] == [None] * 4
    assert [part.check(50), part.check(50)] == [None, "Banner looks different (50%)"]  # it stays
    # After a while without that, a difference is believed at once again.
    part = Part()
    part.check(0)
    part.check(50, 0)
    assert [part.check(0) for _ in range(20)] == [None] * 20
    assert part.check(50) == "Banner looks different (50%)"


def test_moving_is_known_without_loading_the_page_again():
    part = Part()
    part.check(0)
    moves = Reading("", (0, 0, *SIZE), shot=Shot(None, SIZE, "moves"))
    assert part.check(moves) == "part_moves"
    assert part.loads == 1


def test_a_damaged_picture_counts_as_none():
    part = Part()
    part.check(0)
    part.picture = b"half of it"
    assert part.check(50) is None
    assert part.picture == surface(50)


@pytest.mark.parametrize("now", [0, 50])
def test_a_damaged_picture_from_a_moment_ago_confirms_nothing(now):
    """It's read from a file, if the check before was in doubt."""
    part = Part()
    first = decide([part.before], [looks(0)], [looks(b"half of it")], browser="1")
    assert part.id in first.new_shots
    part.check(0)
    decision = decide([part.before], [looks(now)], [looks(b"half of it")], browser="1")
    assert (list(decision.troubles.values()), decision.changed) == (["not_loaded"] if now else [], [])


@pytest.mark.parametrize("may_disappear", [False, True])
def test_a_part_that_is_not_there(may_disappear):
    part = Part(may_disappear=may_disappear)
    part.check(0)
    nothing = Reading("", (0, 0, 0, 0))  # there, but with no size
    expected = None if may_disappear else "area_missing"
    assert [part.check(MISSING), part.check(nothing)] == [expected, expected]
    assert part.check(0) is None
    assert part.check(30) == "Banner looks different (30%)"


def test_only_what_is_the_same_is_not_looked_at_again():
    part = Part()
    shot = looks(0).shot
    assert not part.before.looks_same(shot)
    part.check(0)
    assert part.before.looks_same(shot) and part.before.looks_same(looks(4).shot)
    for other in (looks(6), looks(0, covered=(("popup", 20),)), looks(None, trouble="moves")):
        assert not part.before.looks_same(other.shot)


def test_several_parts_and_which_problem_is_shown():
    text = AreaBefore(uuid4(), "Price", "10", False)
    parts = [Part() for _ in range(4)]
    for part in parts:
        part.check(0)
    trouble = [
        looks(None, trouble="moves"),
        Reading("", (0, 0, *SIZE), shot=Shot(None, SIZE, "not_loaded")),
        looks(50, covered=(("popup", 20),)),
        MISSING,
    ]
    readings = [Reading("9", (0, 0, 1, 1)), *trouble]
    decision = decide([text, *(part.before for part in parts)], readings, browser="1")
    assert [changed.name for changed in decision.changed] == ["Price"]
    assert list(decision.troubles.values()) == ["part_moves", "not_loaded", "part_covered", "area_missing"]
    assert decision.missing == [parts[3].id]
    codes = []
    while decision.troubles:
        code, ids = decision.problem
        codes.append(code)
        for id in ids:
            del decision.troubles[id]
    assert codes == ["area_missing", "part_covered", "not_loaded", "part_moves"]
    assert decision.problem is None


def test_what_the_browser_is_asked():
    part = Part()
    assert part.before.target(None, True, [1, 2, 30, 40]) == Target(
        None, True, box=(1, 2, 30, 40), shot="seen", first=True, level="clearly"
    )
    part.check(0)
    assert not part.before.target("#a", True, None).first
    assert Part("replaced").before.target("#a", True, None).shot == "image"
