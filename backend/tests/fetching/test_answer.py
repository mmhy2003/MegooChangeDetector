import time

import pytest

from app.fetching.answer import excerpt_of, for_screen, hidden, parse, shape_of, trouble_with
from app.fetching.client import ApiError, Raw
from app.fetching.values import text_of

KEY = "abcd/efgh-1234"
DOTS = "••••••••"


def of(written, secrets=(), charset=None):
    return parse(Raw(written if isinstance(written, bytes) else written.encode(), charset), secrets)


def code_of(written):
    with pytest.raises(ApiError) as error:
        of(written)
    return error.value


@pytest.mark.parametrize(
    "written", ["<p>Hello</p>", '{"a": 1', "1 2", "NaN", '{"a": Infinity}', "", "  ", "{'a': 1}"]
)
def test_not_json(written):
    error = code_of(written)
    assert (error.code, error.said) == ("not_json", written.strip())


def test_an_excerpt_can_be_saved():
    with pytest.raises(ApiError) as error:
        parse(Raw(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\xff" * 100), [])
    assert "PNG" in error.value.said and "\x00" not in error.value.said
    assert len(error.value.said) <= 500


def test_a_key_at_the_end_of_an_excerpt():
    for length in range(470, 500):
        assert "abcd" not in excerpt_of("x" * length + KEY, [KEY])


def test_a_web_page_says_so():
    with pytest.raises(ApiError) as error:
        parse(Raw(b"<p>", None, is_page=True), [])
    assert error.value.is_page


def test_too_deep():
    assert text_of(of("[" * 100 + "]" * 100))
    begin = time.monotonic()
    assert code_of("[" * 101 + "]" * 101).code == "answer_too_large"
    assert code_of("[" * 1_900_000).code == "answer_too_large"
    assert time.monotonic() - begin < 1


def test_a_large_answer_is_read_quickly():
    entry = '{"id": %d, "name": "Something with a name", "price": 12.50, "tags": ["a", "b"]},'
    written = "[" + "".join(entry % i for i in range(24_000))[:-1] + "]"
    assert 1_500_000 < len(written) < 2_000_000
    begin = time.monotonic()
    for_screen(of(written, [KEY, "a-second-secret"]))
    assert time.monotonic() - begin < 10  # 1 or 2, when the computer has time


def test_encodings():
    assert of(b'\xef\xbb\xbf{"a": "\xc3\xbc"}') == {"a": "ü"}
    assert of(b'"\xfc"', charset="iso-8859-1") == "ü"


def test_dots():
    answer = of(
        f'{{"you sent": "Key {KEY}!", "{KEY}": 1, "same": "abcd\\/efgh-1234", "n": 1234567890}}',
        [KEY, "1234567890"],
    )
    assert answer == {"you sent": f"Key {DOTS}!", DOTS: "1", "same": DOTS, "n": DOTS}


def test_dots_for_a_key_by_itself():
    assert of('"it is abcdefgh"', ["Bearer abcdefgh"]) == f"it is {DOTS}"
    assert of('"Bearer abcdefgh"', ["Bearer abcdefgh"]) == DOTS
    assert of('"Bearer, 2 of 12"', ["Bearer x", "2", "Bearer"]) == "Bearer, 2 of 12"


def test_an_excerpt_has_dots_too():
    for written in (
        KEY,
        KEY.replace("/", "\\/"),
        KEY.replace("/", "%2F"),
        'q"uo\\"te-1234',
        'q\\"uo\\\\\\"te-1234',
    ):
        assert hidden(f"<{written}>", [KEY, 'q"uo\\"te-1234']) == f"<{DOTS}>"


def shape(written):
    return shape_of(of(written))


GOOD = shape('{"status": "ok", "total": 3}')


def test_shapes():
    assert GOOD == {"kind": "group", "names": ["status", "total"], "error": False}
    assert (shape("[1]")["kind"], shape("1")["kind"], shape("null")["kind"]) == ("list", "value", "value")
    assert len(shape("{" + ",".join(f'"n{i}": 1' for i in range(300)) + "}")["names"]) == 200


@pytest.mark.parametrize(
    ("written", "trouble"),
    [
        ('{"status": "ok", "total": 4}', None),
        ('{"status": "ok", "new": 4}', None),
        ('{"error": "no such thing"}', "api_error"),
        ('{"status": "ok", "total": 3, "errors": [{"message": "x"}]}', "api_error"),
        ('{"status": "ok", "error": null}', None),
        ('{"status": "ok", "error": false, "errors": []}', None),
        ('{"status": "ok", "error": "", "errors": {}}', None),
        ('{"message": "x"}', "another_shape"),
        ("{}", "another_shape"),
        ("[]", "another_shape"),
        ('"x"', "another_shape"),
        ("null", "another_shape"),
    ],
)
def test_trouble(written, trouble):
    assert trouble_with(of(written), GOOD, []) == trouble
    assert trouble_with(of(written), GOOD, [[], [{"name": "total"}]]) == trouble
    assert trouble_with(of(written), None, []) is None


def test_no_trouble():
    failed = of('{"status": "ok", "error": "x"}')
    assert trouble_with(failed, GOOD, [[{"name": "error"}]]) is None  # that's what is watched
    assert trouble_with(failed, GOOD, [[{"name": "errors"}]]) == "api_error"
    inside = [{"name": "errors"}, {"at": 0}, {"name": "message"}]
    assert trouble_with(of('{"status": "ok", "errors": [{"message": "x"}]}'), GOOD, [inside]) is None
    assert trouble_with(failed, shape_of(failed), []) is None
    assert trouble_with(of('{"a": 1}'), shape("{}"), []) is None
    assert trouble_with(of("[]"), shape("[1]"), []) is None
    assert trouble_with(of("null"), shape("1"), []) is None


def test_for_the_screen():
    written = '{"10": "x", "2": 1249.50, "__proto__": true, "a": [{"id": 1}, {"id": 2}], "price": "79,90 €", "e": null}'
    assert for_screen(of(written)) == {
        "g": [
            ["10", "x"],
            ["2", {"n": "1249.50"}],
            ["__proto__", True],
            ["a", {"l": [{"g": [["id", {"n": "1"}]]}, {"g": [["id", {"n": "2"}]]}], "ids": ["id"]}],
            ["price", {"t": "79,90 €", "number": {"value": "79.90", "other": None, "point": ","}}],
            ["e", None],
        ]
    }
