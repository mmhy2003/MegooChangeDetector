import pytest

from app.errors import AppError
from app.fetching.request import Pair, RequestIn, Saved, open_saved, same_site, to_save
from app.pages.loading import PageError

KEY = RequestIn(
    headers=[Pair(name="Authorization", value="Bearer abc")], params=[Pair(name="k", value="def")]
)


def test_only_names_are_readable():
    saved = to_save(KEY, None)
    assert saved.request == {"method": "GET", "body": "", "headers": ["Authorization"], "params": ["k"]}
    assert b"abc" not in saved.values
    opened = open_saved("https://a.example/", saved)
    assert (opened.headers, opened.params) == ([("Authorization", "Bearer abc")], [("k", "def")])
    for shown in (repr(opened), repr(saved), str(KEY), repr(KEY)):
        assert "abc" not in shown
        assert "a.example" not in shown


def test_nothing_secret():
    saved = to_save(RequestIn(), None)
    assert saved == Saved({"method": "GET", "body": "", "headers": [], "params": []}, None)
    assert open_saved("https://a.example/", saved).headers == []


def test_a_value_that_is_not_sent_again_stays():
    first = to_save(KEY, None)
    params = [Pair(name="new", value="1"), Pair(name="k", value=None)]
    changed = RequestIn(headers=[Pair(name="authorization", value=None)], params=params)
    opened = open_saved("https://a.example/", to_save(changed, first))
    assert opened.headers == [("authorization", "Bearer abc")]
    assert opened.params == [("new", "1"), ("k", "def")]


@pytest.mark.parametrize("saved", [None, to_save(RequestIn(), None)])
def test_a_value_that_is_not_known(saved):
    with pytest.raises(AppError) as error:
        to_save(RequestIn(headers=[Pair(name="X-Key", value=None)]), saved)
    assert (error.value.status, error.value.code) == (422, "secret_missing")


def test_another_key(monkeypatch):
    saved = to_save(KEY, None)
    broken = Saved(saved.request, saved.values[:-1] + b"x")
    with pytest.raises(PageError) as error:
        open_saved("https://a.example/", broken)
    assert error.value.code == "key_unreadable"


@pytest.mark.parametrize(
    ("old", "new", "same"),
    [
        ("https://a.example/x", "https://A.example:443/y?z", True),
        ("http://a.example/", "https://a.example/", True),
        ("https://a.example/", "http://a.example/", False),
        ("http://a.example:8080/", "https://a.example/", False),
        ("https://a.example/", "https://a.example:8443/", False),
        ("https://a.example/", "https://b.example/", False),
        ("https://a.example/", "https://api.a.example/", False),
    ],
)
def test_same_site(old, new, same):
    assert same_site(old, new) is same


def code_of(**request):
    with pytest.raises(AppError) as error:
        RequestIn(**request)
    return error.value.code


FORBIDDEN = [
    "Host", "content-length", "Transfer-Encoding", "Connection", "Keep-Alive", "Upgrade", "TE", "Trailer",
    "Proxy-Authorization", "Expect", "Accept-Encoding",
]  # fmt: skip


def test_what_is_not_accepted():
    for name in FORBIDDEN:
        assert code_of(headers=[{"name": name, "value": "x"}]) == "header_not_allowed"
    for name in ("", "X Key", "X:Key", "Schlüssel", "X\nKey"):
        assert code_of(headers=[{"name": name, "value": "x"}]) == "unusable_header"
    for value in ("a\nb", "a\r\nX: y", "a\x00", "x" * 8001):
        assert code_of(headers=[{"name": "X-Key", "value": value}]) == "unusable_header"
    assert code_of(params=[{"name": "", "value": "x"}]) == "unusable_header"
    assert code_of(headers=[{"name": "a", "value": "1"}, {"name": "A", "value": "2"}]) == "unusable_header"
    many = [{"name": f"n{i}", "value": "x"} for i in range(11)]
    assert code_of(headers=many[:10], params=many) == "too_many_values"
    assert code_of(method="POST", body="x" * 10_001) == "too_long_to_send"


def test_what_is_tidied():
    request = RequestIn(body="left over", headers=[Pair(name=" X-Key ", value=" abc \n")])
    assert request.body == ""  # it's a GET
    assert (request.headers[0].name, request.headers[0].value) == ("X-Key", "abc")


def test_which_values_are_worth_hiding():
    pairs = [("Accept", "application/json"), ("user-agent", "Mozilla/5.0"), ("Content-Type", "text/plain")]
    pairs += [("Accept-Language", "de-DE,de"), ("X-Key", "abcdefgh")]
    request = RequestIn(headers=[Pair(name=n, value=v) for n, v in pairs], params=KEY.params)
    assert open_saved("https://a.example/", to_save(request, None)).secrets == ["abcdefgh", "def"]
