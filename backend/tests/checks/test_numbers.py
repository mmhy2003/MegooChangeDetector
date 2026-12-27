import time
from decimal import Decimal

import pytest

from app.checks.numbers import numbers_in


@pytest.mark.parametrize(
    ("text", "values"),
    [
        ("€49.00", ["49.00"]),
        ("49,00 €", ["49.00"]),
        ("$1,299.00", ["1299.00"]),
        ("1.299,00 €", ["1299.00"]),
        ("1 299,00 €", ["1299.00"]),
        ("1\u202f299 €", ["1299"]),
        ("1\u00a0299\u00a0500", ["1299500"]),
        ("CHF 1'299.–", ["1299"]),
        ("1,234,567", ["1234567"]),
        ("1,234,567.89", ["1234567.89"]),
        ("1.299,–", ["1299"]),
        ("0.999", ["0.999"]),
        ("12.5%", ["12.5"]),
        ("-5 °C", ["-5"]),
        ("−5", ["-5"]),
        ("10-20", ["10", "20"]),
        ("A-5", ["5"]),
        ("\u200e٤٩٫٥٠ ر.س", ["49.50"]),
        ("١٬٢٩٩", ["1299"]),
        ("3 for 10", ["3", "10"]),
        ("€49.00 €69.00", ["49.00", "69.00"]),
        ("49.00 69.00", ["49.00", "69.00"]),
        ("49\n299", ["49", "299"]),  # two lines are two numbers
        ("14 January", ["14"]),
        ("14.01.2027", ["14", "1", "2027"]),  # not one number
        ("1.299.50", ["1", "299", "50"]),
        ("4821 299", ["4821", "299"]),
        ("Sold out", []),
        ("", []),
    ],
)
def test_numbers(text, values):
    assert [number.value for number in numbers_in(text)] == [Decimal(value) for value in values]


@pytest.mark.parametrize(
    ("text", "point", "value", "other"),
    [
        ("1.299", None, "1299", "1.299"),
        ("1,299", None, "1299", "1.299"),
        ("-1,299", None, "-1299", "-1.299"),
        ("1.299", ".", "1.299", None),
        ("1.299", ",", "1299", None),
        ("1,299", ".", "1299", None),
        ("999,00", ".", "999.00", None),  # can't be thousands
        ("49.00", None, "49.00", None),
        ("1.299,00", None, "1299.00", None),
    ],
)
def test_unclear_numbers(text, point, value, other):
    (number,) = numbers_in(text, point)
    assert (number.value, number.other) == (Decimal(value), other and Decimal(other))


@pytest.mark.parametrize(
    ("text", "point"),
    [
        ("$1,299.00", "."),
        ("1.299,00", ","),
        ("49,00", ","),
        ("1,234,567", "."),
        ("1 299,00", ","),
        ("49", None),
        ("1 299", None),
        ("1.299", None),
        ("٤٩٫٥٠", None),
    ],
)
def test_a_clear_number_shows_the_sign(text, point):
    assert numbers_in(text)[0].point == point


@pytest.mark.parametrize("text", ["1" * 200_000, "1." * 100_000, "1 " * 100_000, "1.234" * 40_000])
def test_long_texts_take_no_time(text):
    start = time.monotonic()
    assert len(numbers_in(text)) <= 100
    assert time.monotonic() - start < 0.5
