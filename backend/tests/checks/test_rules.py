"""What each rule makes of one reading after another."""

import pytest

from app.checks.rules import Rule, judge, now
from app.pages.reading import Entry, Lost, Reading

MISSING = Reading(None, None, seen=False)
UNSURE = Reading(None, None, seen=False, unsure=True)
RULES = {
    "changes": None,
    "contains": "sale",
    "lacks": "sale",
    "below": "45",
    "above": "45",
    "gone": None,
    "added": None,
    "word": "sale",
    "picture": None,
    "appears": None,
}


def there(text="", *pictures):
    lost = Lost("p", text, pictures, ())
    return Reading(text, (0, 0, 10, 10), bool(text or pictures), pictures, lost=lost)


def outcomes(code, *readings, wanted=None, point=None, name="Price"):
    """What is told after each of these readings."""
    rule, text, known, result = Rule(code, wanted or RULES[code], point), None, None, []
    for reading in readings:
        reading = there(reading) if isinstance(reading, str) else reading
        verdict = judge(rule, name, text, known, reading)
        result.append(verdict.outcome)
        text, known = reading.text or "", verdict.known
    return result


def told(code, *readings, **options):
    """yes or ai with the sentence, no with the reason, or None."""

    def short(outcome):
        if outcome is None:
            return None
        return outcome.decides, outcome.reason or outcome.said or f"{outcome.before} → {outcome.after}"

    return [short(outcome) for outcome in outcomes(code, *readings, **options)]


# Numbers


def test_below_45():
    assert told("below", "€50.00", "€44.00", "€43.00", "€46.00", "€44.00") == [
        None,
        ("yes", "Price: €50.00 → €44.00, below 45"),
        ("no", "€43.00 was below 45 already"),
        ("no", "€46.00 isn't below 45"),
        ("yes", "Price: €46.00 → €44.00, below 45"),
    ]


def test_above_and_exactly_there():
    assert told("above", "40", "45", "45.01", "46") == [
        None,
        ("no", "45 isn't above 45"),
        ("yes", "Price: 45 → 45.01, above 45"),
        ("no", "46 was above 45 already"),
    ]


def test_a_price_that_is_sold_out_for_a_while():
    assert told("below", "€50", "Sold out", "Sold out!", "€44") == [
        None,
        ("yes", "Price has no number any more: “Sold out”"),
        None,
        ("yes", "Price: €50 → €44, below 45"),
    ]


def test_a_price_next_to_the_old_one():
    now_reduced = "€39.00 €49.00"
    assert told("below", "€49.00", now_reduced, now_reduced) == [
        None,
        ("yes", "Price has several numbers now: “€39.00 €49.00”"),
        None,
    ]


def test_the_same_number_in_other_words():
    assert told("below", "€49.00", "€49.00 incl. VAT", "49 €") == [None] * 3


def test_a_number_that_was_not_there_at_first():
    assert told("below", "Soon", "€40", "€39") == [
        None,
        ("yes", "Price: €40, below 45"),
        ("no", "€39 was below 45 already"),
    ]
    assert told("below", "Soon", "€50") == [None, ("no", "€50 isn't below 45")]


def test_a_price_that_is_away_for_a_while():
    assert told("below", "€50", MISSING, "€50") == [None] * 3  # it may disappear
    assert told("below", "€50", MISSING, "€44")[2] == ("yes", "Price: €50 → €44, below 45")
    assert told("below", "€50", "", "€50") == [None, ("yes", "Price is empty now"), None]


def test_how_the_page_writes_numbers():
    assert told("below", "€1.299", "€0.999", wanted="1", point=".")[1][0] == "yes"
    assert told("below", "€1.299", "€999", wanted="1000", point=",")[1][0] == "yes"


def test_a_long_text_around_the_number():
    ((_, reason),) = told("below", "x" * 100 + " 50", "x" * 100 + " 48")[1:]
    assert reason == "48 isn't below 45"


# Words


def test_words_cross():
    texts = ("x", "Big SALE", "Sale 2", "x", "Sälé")
    assert told("contains", *texts) == [
        None,
        ("yes", "Price: “sale” is there now"),
        None,
        None,
        ("yes", "Price: “sale” is there now"),
    ]
    gone = ("yes", "Price: “sale” isn't there any more")
    assert told("lacks", *texts) == [None, None, None, gone, None]


def test_a_word_that_is_only_missing_with_everything_else():
    for away in ("", MISSING):
        assert told("contains", "Big sale", away, "Big sale") == [None] * 3
        assert told("contains", "Shoes", away, "Big sale")[2][0] == "yes"
    assert told("contains", "Big sale", "Shoes", "", "Big sale")[3][0] == "yes"
    assert [t and t[0] for t in told("lacks", "Big sale", MISSING, MISSING)] == [None, "yes", None]


@pytest.mark.parametrize(
    ("wanted", "text"),
    [("in stock", "In\nstock"), ("مؤكد", "مُؤَكَّد"), ("50%", "now 50% off")],
)
def test_the_same_word_in_another_dress(wanted, text):
    assert told("contains", "x", text, wanted=wanted)[1][0] == "yes"


# Lists


def test_new_entries():
    assert told("added", "a\nb", "c\na\nb", "a\nb", "c\na\nb", "b\na", "b\nd\ne", name="Flats") == [
        None,
        ("ai", "New in Flats: “c”"),
        None,
        None,
        None,
        ("ai", "2 new in Flats: “d”"),
    ]
    outcome = outcomes("added", "a", "b\na\nc")[1]
    assert (outcome.before, outcome.after) == ("", "b\nc")


def test_half_a_list():
    entries = [f"Entry {n}" for n in range(20)]
    assert told("added", "\n".join(entries), "\n".join(entries[:10]), "", "\n".join(entries)) == [None] * 4


def test_the_word_in_each_new_entry():
    flats = "Flat 1, balcony"
    texts = (flats, f"Flat 2\n{flats}", f"Flat 3, Balcony\n{flats}")
    assert told("word", *texts, wanted="balcony", name="Flats") == [
        None,
        None,
        ("yes", "New in Flats: “Flat 3, Balcony”"),
    ]


def test_the_memory_of_a_list_has_an_end():
    rule = Rule("added", None, None)
    many = "\n".join(f"Entry {n}" for n in range(6000))
    known = judge(rule, "List", None, None, there(many)).known
    assert judge(rule, "List", many, known, there(many)).outcome is None  # all that's there now is kept
    known = judge(rule, "List", many, known, there("Entry 5999")).known
    assert len(known["lines"]) == 5000
    assert judge(rule, "List", "x", known, there("Entry 5998")).outcome is None
    assert judge(rule, "List", "x", known, there("Entry 0")).outcome.after == "Entry 0"


def test_a_line_that_was_cut_is_not_an_entry():
    line = "Entry " + "x" * 93 + "\n"  # 100 characters
    text = "".join(f"{n:05}{line[5:]}" for n in range(2000))[:200_000]
    shifted = ("New one\n" + text)[:200_000]  # another line is cut, and at another place
    assert outcomes("added", text[:-50], shifted)[1].after == "New one"


# Pictures


@pytest.mark.parametrize(
    ("before", "after", "sentence"),
    [
        ("ab", "abc", "A picture appeared in Shop"),
        ("ab", "ac", "A picture appeared in Shop"),
        ("ab", "abcd", "2 pictures appeared in Shop"),
        ("", "a", "A picture appeared in Shop"),
        ("ab", "abc"[:2], None),
        ("ab", "a", None),
        ("ab", "cd", None),  # the site has given all of them new addresses
        ("a", "b", None),
        ("ab", "cde", "3 pictures appeared in Shop"),
    ],
)
def test_pictures(before, after, sentence):
    for code in ("picture", "appears"):
        first, then = told(code, there("", *before), there("", *after), name="Shop")
        assert (first, then) == (None, sentence and ("yes", sentence))


def test_pictures_that_load_only_half_once():
    whole, half, none = there("", *"abcd"), there("", *"ab"), there()
    assert told("picture", whole, half, whole, none, whole) == [None] * 5


def test_a_picture_that_was_away_for_two_checks_counts_again():
    *_, back = told("picture", there("", "a"), there(), there(), there("", "a"))
    assert back[0] == "yes"
    *_, back = told("appears", there("", "a"), there(), there("", "a"))  # an empty place is quicker
    assert back[0] == "yes"


def test_an_empty_place():
    new = ("ai", "New in Slots: “Monday”")
    assert told("appears", "", "Monday", "", "Monday", "Monday\nTuesday", name="Slots") == [
        None,
        new,
        None,
        new,
        ("ai", "New in Slots: “Tuesday”"),
    ]


# There and not there


def test_gone_and_back():
    assert told("gone", "Order", "Order now", MISSING, MISSING, "Order", name="Button") == [
        None,
        None,
        ("yes", "Button is gone"),
        None,
        ("yes", "Button is back"),
    ]
    picture = there("", "shoe")
    assert told("gone", picture, there(), picture, name="Photo")[1:] == [
        ("yes", "Photo is gone"),
        ("yes", "Photo is back"),
    ]


def test_waiting_for_something_that_was_never_there():
    assert told("gone", MISSING, "On hold", name="Banner") == [None, ("yes", "Banner is there now")]


@pytest.mark.parametrize("code", RULES)
def test_the_first_reading_is_no_news(code):
    reading = there("Big sale 44", "a")
    assert outcomes(code, reading, reading) == [None, None]
    assert outcomes(code, there(), there()) == [None, None]


@pytest.mark.parametrize("code", RULES)
def test_a_second_look_when_something_is_lost(code):
    rule, before = Rule(code, RULES[code], None), there("50 sale", "a")
    known = judge(rule, "x", None, None, before).known
    assert judge(rule, "x", before.text, known, there()).look_again
    assert not judge(rule, "x", before.text, known, before).look_again


def test_what_the_rule_remembers_can_be_saved():
    import json

    for code in RULES:
        known = judge(Rule(code, RULES[code], None), "x", None, None, there("50 sale", "a")).known
        assert json.loads(json.dumps(known)) == known


@pytest.mark.parametrize(
    ("code", "text", "known", "shown"),
    [
        ("changes", None, None, None),
        ("changes", "14 January", {}, "14 January"),
        ("added", "", {}, ""),
        ("gone", "Order now", {"seen": True}, "There: Order now"),
        ("gone", "", {"seen": True}, "There"),
        ("gone", "", {"seen": False}, "Not there"),
        ("picture", "", {"pictures": ["a"]}, "1 picture"),
        ("appears", "", {"pictures": ["a", "b"]}, "2 pictures"),
        ("picture", "Summer", {"pictures": ["a", "b"]}, "Summer"),
        ("appears", "", {"pictures": []}, ""),
    ],
)
def test_what_is_shown_as_its_state(code, text, known, shown):
    assert now(Rule(code, RULES[code], None), text, known) == shown


# Values of an API


def test_becomes_true():
    missing = Reading(None, None, seen=False)
    said = ("yes", "In stock is true now")
    readings = ("false", "true", "true", "", "true", "false", missing, "true")
    expected = [None, said, None, None, said, None, None, said]
    assert told("becomes", *readings, wanted="true", name="In stock") == expected
    assert told("becomes", "true", "true", wanted="true") == [None, None]


def test_becomes_false():
    assert told("becomes", "true", "false", "false", wanted="false") == [
        None,
        ("yes", "Price is false now"),
        None,
    ]


def entries(**texts):
    """By their marks."""
    known = tuple(Entry(mark, text) for mark, text in texts.items())
    return Reading("\n".join(texts.values()), None, entries=known)


def test_entries_known_by_their_mark():
    readings = (
        entries(a="Order 1, new"),
        entries(b="Order 2, new", a="Order 1, sent"),
        entries(b="Order 2, sent"),
        entries(a="Order 1, back", b="Order 2, sent"),
    )
    assert told("added", *readings, name="Orders") == [
        None,
        ("ai", "New in Orders: “Order 2, new”"),
        None,
        None,
    ]


def test_new_entries_in_a_list_that_was_empty():
    after = outcomes("added", entries(), entries(a="One", b="Two"), name="Orders")[1]
    assert (after.said, after.after) == ("2 new in Orders: “One”", "One\nTwo")


def test_a_word_in_an_entry():
    told_a = ("yes", "New in Orders: “1, on sale”")
    told_b = ("yes", "New in Orders: “2, sale”")
    assert told(
        "word",
        entries(a="1"),
        entries(a="1, on sale"),  # it's known, and has the word now
        entries(a="1, on sale!", b="2, sale"),  # a new one with the word
        entries(a="1, on sale", b="2", c="3"),
        entries(a="1", b="2, sale"),  # once more
        entries(b="2, sale"),
        entries(a="1", b="2, sale"),
        name="Orders",
    ) == [None, told_a, told_b, None, told_b, None, None]


def media(name, file):
    return Reading(name, None, file=file)


def test_another_file():
    readings = (
        media("a.mp4", "/v/a.mp4"),
        media("clip", "/v/a.mp4"),  # only its name is written in another way
        media("b.mp4", "/v/b.mp4"),
        Reading(None, None, seen=False),
        media("b.mp4", "/v/b.mp4"),
        media("b.mp4", "/w/b.mp4"),
    )
    another = ("yes", "Latest video is another file")
    assert told("other_file", *readings, wanted="-", name="Latest video") == [
        None,
        None,
        another,
        None,
        None,
        another,
    ]
    outcome = outcomes("other_file", *readings[:3], wanted="-", name="Latest video")[2]
    assert (outcome.before, outcome.after) == ("clip", "b.mp4")
