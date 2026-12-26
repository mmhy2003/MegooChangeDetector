import pytest

from app.alerts.text import shorten


def fits(size):
    return lambda text: len(text.encode()) <= size


def test_leaves_short_texts_alone():
    assert shorten("a → b", fits(100)) == "a → b"


@pytest.mark.parametrize(
    ("text", "size", "expected"),
    [
        ("abcdefgh", 7, "abcd…"),
        ("a👍🏽b", 9, "a…"),  # not without its colour
        ("a👨‍👩‍👧b", 19, "a…"),  # a family is one character, made of several
        ("a🇸🇦🇫🇷", 12, "a🇸🇦…"),
        ("cafe\u0301 au lait", 8, "caf…"),
        ("مُؤَكَّد", 9, "مُ…"),
        ("❤️❤️❤️", 15, "❤️❤️…"),
    ],
)
def test_cuts_between_whole_characters(text, size, expected):
    assert shorten(text, fits(size)) == expected


def test_nothing_fits():
    assert shorten("abc", fits(1)) == ""
