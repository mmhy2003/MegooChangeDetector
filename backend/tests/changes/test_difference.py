import random
import time

import pytest

from app.changes.difference import Part, difference


def parts(before, after):
    return [(p.kind, p.text) for p in difference(before, after)]


def test_a_changed_word():
    assert parts("Delivery on 14 January.", "Delivery on 2 February.") == [
        ("same", "Delivery on "),
        ("removed", "14 January"),
        ("added", "2 February"),
        ("same", "."),
    ]


def test_an_added_line():
    assert parts("a\nb", "a\nnew line\nb") == [("same", "a\n"), ("added", "new line\n"), ("same", "b")]


def test_from_and_to_nothing():
    assert parts("", "On hold") == [("added", "On hold")]
    assert parts("On hold", "") == [("removed", "On hold")]
    assert parts("same", "same") == [("same", "same")]


def test_arabic():
    assert parts("موعد التسليم ١٤ يناير", "موعد التسليم ٢ فبراير") == [
        ("same", "موعد التسليم "),
        ("removed", "١٤ يناير"),
        ("added", "٢ فبراير"),
    ]


def test_long_unchanged_stretches_are_skipped():
    lines = [f"line {n}" for n in range(100)]
    before = "\n".join(lines)
    result = parts(before, before.replace("line 50\n", "line fifty\n"))
    assert [kind for kind, _ in result] == ["skipped", "same", "removed", "added", "same", "skipped"]
    assert result[0] == ("skipped", "48 lines")
    assert result[1] == ("same", "line 48\nline 49\nline ")
    assert result[4] == ("same", "\nline 51\nline 52\n")
    assert result[5] == ("skipped", "47 lines")


def test_a_few_unchanged_lines_are_shown():
    text = "a\nb\nc\nd\ne"
    assert parts(text, text + "\nf") == [("same", text), ("added", "\nf")]


def rebuild(before, after, kind):
    return "".join(p.text for p in difference(before, after, skip=False) if p.kind in ("same", kind))


@pytest.mark.parametrize("seed", range(200))
def test_nothing_gets_lost(seed):
    rng = random.Random(seed)  # noqa: S311
    words = ["one", "two", "14", "January", "،", "نعم", ".", " ", "  ", "\n", "-", "€"]
    before = "".join(rng.choices(words, k=rng.randint(0, 60)))
    after = "".join(w for w in before if rng.random() > 0.2) + "".join(
        rng.choices(words, k=rng.randint(0, 20))
    )
    assert rebuild(before, after, "removed") == before
    assert rebuild(before, after, "added") == after


@pytest.mark.parametrize("words", [8_000, 30_000])
def test_enormous_texts_finish(words):
    rng = random.Random(1)  # noqa: S311
    before = [rng.choice(["alpha", "beta", "gamma", "\n"]) for _ in range(words)]
    after = [w if rng.random() > 0.1 else "changed" for w in before]
    start = time.monotonic()
    result = difference(" ".join(before), " ".join(after))
    assert time.monotonic() - start < 3
    assert {p.kind for p in result} >= {"added", "removed"}


def test_part():
    assert Part("same", "x") == ("same", "x")
