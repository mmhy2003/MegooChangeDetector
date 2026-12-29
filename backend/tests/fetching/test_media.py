import pytest

from app.fetching.media import address_of, ending_of, file_of, name_of
from app.fetching.values import Num

BASE = "https://api.example:8443/v1/profile?x=1"
SIGNED = "https://scontent-a.cdn.example/v/t51/9523_n.jpg?oh=1&oe=6B39C24F&_nc_sid=1"


@pytest.mark.parametrize(
    ("value", "address"),
    [
        (SIGNED, SIGNED),
        (" HTTP://a.example/x ", "HTTP://a.example/x"),
        ("//cdn.example/a.jpg", "https://cdn.example/a.jpg"),
        ("/media/a.JPG?x=1", "https://api.example:8443/media/a.JPG?x=1"),
        ("/orders", None),
        ("a.jpg", None),
        ("see https://a.example/a.jpg", None),
        ("ftp://a.example/a.jpg", None),
        ("javascript:alert(1)", None),
        ("https://a.example/a.jpg\nhttps://a.example/b.jpg", None),
        ("https://", None),
        ("https://[a", None),
        ("https://a.example:x/", None),
        ("https://name:secret@a.example/a.jpg", None),
        ("https://a.example/" + "x" * 4000, None),
        (Num("5"), None),
        (["https://a.example/a.jpg"], None),
        (None, None),
        (True, None),
    ],
)
def test_address(value, address):
    assert address_of(value, BASE) == address


@pytest.mark.parametrize(
    ("one", "other", "same"),
    [
        (SIGNED, "https://scontent-b.cdn.example/v/t51/9523_n.jpg?oh=2&oe=7C", True),
        (SIGNED, SIGNED.replace("9523", "9524"), False),
        (
            "https://a.example/download?id=5&expires=1&sig=a",
            "https://a.example/download?sig=b&expires=2&id=5",
            True,
        ),
        ("https://a.example/download?id=5", "https://a.example/download?id=6", False),
        ("https://a.example/download?id=5", "https://b.example/download?id=5", False),
        (
            "https://a.example/get?x=1&X-Amz-Date=1&x-goog-x=1",
            "https://a.example/get?x=1&X-Amz-Date=2",
            True,
        ),
        ("https://a.example/v/a.mp4", "https://a.example/v/A.mp4", False),
        ("https://a.example/v/a.mp4#t=5", "http://a.example/v/a.mp4", True),
        ("https://a.example/v/a%20b.mp4", "https://a.example/v/a b.mp4", True),
        ("https://a.example/watch?v", "https://a.example/watch?w", False),
    ],
)
def test_the_same_file(one, other, same):
    assert (file_of(one) == file_of(other)) is same


def test_endings_and_names():
    assert [
        ending_of(url) for url in (SIGNED, "https://a.example/x.MP4", "https://a.example/x.php?a=b.jpg")
    ] == ["jpg", "mp4", ""]
    assert name_of(SIGNED) == "9523_n.jpg"
    assert name_of("https://a.example/my%20clip%00.mp4?x=1") == "my clip.mp4"
    assert name_of("https://a.example/download?id=5") == "a.example/download"
    assert len(name_of("https://a.example/" + "x" * 300)) == 80
