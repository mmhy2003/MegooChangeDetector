import io
import time

import pytest
from PIL import Image, ImageChops, ImageDraw, ImageEnhance

from app.pictures.compare import Unusable, check, compare, is_another, is_blank
from tests.pictures.photos import BLUE, RED, jpeg, photo, product

BANNER = photo(1, 800, 400)


def with_box(image, *boxes, colour="red"):
    image = image.copy()
    for x, y, width, height in boxes:
        ImageDraw.Draw(image).rectangle((x, y, x + width - 1, y + height - 1), fill=colour)
    return image


CHANGES = {
    "nothing": jpeg(BANNER),
    "saved as a JPEG again": jpeg(Image.open(io.BytesIO(jpeg(BANNER)))),
    "moved by a pixel": jpeg(ImageChops.offset(BANNER, 1, 0)),
    "a slightly other shade": jpeg(BANNER.point(lambda value: min(255, value + 3))),
    "a badge": jpeg(with_box(BANNER, (600, 40, 100, 100))),
    "a quarter": jpeg(with_box(BANNER, (0, 0, 400, 200))),
    "everything": jpeg(photo(2, 800, 400)),
}


@pytest.mark.parametrize(
    ("change", "least", "most"),
    [
        ("nothing", 0, 0),
        ("saved as a JPEG again", 0, 0.002),
        ("moved by a pixel", 0, 0.002),
        ("a slightly other shade", 0, 0),
        ("a badge", 0.02, 0.05),
        ("a quarter", 0.24, 0.30),
        ("everything", 0.9, 1),
    ],
)
def test_how_much_differs(change, least, most):
    assert least <= compare(jpeg(BANNER), CHANGES[change]).share <= most


def test_where_it_differs():
    two = compare(jpeg(BANNER), jpeg(with_box(BANNER, (40, 40, 80, 40), (700, 300, 100, 100)))).places
    assert len(two) == 2
    for (x, y, width, height), (left, top, wide, tall) in zip(
        sorted(two), [(40, 40, 80, 40), (700, 300, 100, 100)], strict=True
    ):
        assert abs(x - left) <= 16 and abs(y - top) <= 16
        assert abs(width - wide) <= 32 and abs(height - tall) <= 32
        assert x + width <= 800 and y + height <= 400
    white = Image.new("RGB", (800, 400), "white")
    small = [(x * 80 + 20, y * 80 + 20, 16, 16) for x in range(10) for y in range(5)]
    many = compare(jpeg(white), jpeg(with_box(white, *small, (400, 100, 64, 64), colour="black")))
    assert len(many.places) == 20
    assert max(height for *_, height in many.places) >= 64  # the large one is among them


def test_other_sizes():
    tall = photo(3, 600, 402)
    assert compare(jpeg(tall), jpeg(tall.crop((0, 0, 600, 400)))).share == 0
    white = Image.new("RGB", (600, 400), "white")
    longer = compare(jpeg(white), jpeg(Image.new("RGB", (600, 440), "white")))
    assert longer.share == pytest.approx(40 / 440, abs=0.01)
    assert longer.places == [(0, 400, 600, 40)]
    assert compare(jpeg(white), jpeg(white.crop((0, 0, 600, 200)))).share == 0.5


PHOTO = photo(1)


@pytest.mark.parametrize(
    "same",
    [
        jpeg(PHOTO, size=(300, 225)),
        jpeg(PHOTO, quality=30),
        jpeg(PHOTO, 60, (120, 90)),
        jpeg(ImageEnhance.Brightness(PHOTO).enhance(1.1)),
    ],
    ids=["smaller", "worse quality", "a thumbnail", "a little brighter"],
)
def test_the_same_image(same):
    assert not is_another(jpeg(PHOTO), same)


@pytest.mark.parametrize(
    ("one", "other"),
    [
        (PHOTO, photo(2)),
        (product(RED), product(BLUE)),
        (product(RED), product(RED, right=60)),
        (PHOTO, with_box(PHOTO, (0, 0, 260, 90))),
    ],
    ids=["another photo", "another colour", "moved", "a label in it"],
)
def test_another_image(one, other):
    assert is_another(jpeg(one), jpeg(other))


def _claims(width, height):
    """A small picture that says it's a large one."""
    good = bytearray(jpeg(Image.new("RGB", (100, 50))))
    at = good.index(b"\xff\xc0") + 5
    good[at : at + 4] = height.to_bytes(2) + width.to_bytes(2)
    return bytes(good)


def _png():
    file = io.BytesIO()
    BANNER.save(file, "PNG")
    return file.getvalue()


GOOD = jpeg(BANNER)


@pytest.mark.parametrize(
    "bad",
    [b"", b"<svg/>", _png(), GOOD[: len(GOOD) // 2], _claims(60_000, 60_000), _claims(9000, 9000)],
    ids=["nothing", "text", "another format", "half a file", "huge", "large"],
)
def test_what_it_refuses(bad):
    with pytest.raises(Unusable):
        check(bad, (800, 400))
    with pytest.raises(Unusable):
        compare(GOOD, bad)
    with pytest.raises(Unusable):
        is_another(bad, GOOD)


def test_the_size_has_to_be_the_one_that_was_asked_for():
    check(GOOD, (800, 400))
    with pytest.raises(Unusable):
        check(GOOD, (800, 401))


def test_the_size_is_known_before_it_is_unpacked(monkeypatch):
    monkeypatch.setattr(Image.Image, "convert", None)
    with pytest.raises(Unusable):
        check(GOOD, (800, 401))


def test_whether_there_is_anything_to_see():
    white = Image.new("RGB", (200, 100), "white")
    assert is_blank(jpeg(white))
    assert not is_blank(jpeg(with_box(white, (90, 40, 20, 20), colour="#ccc")))


def test_it_is_quick():
    one, other = jpeg(photo(1, 1280, 4000)), jpeg(photo(2, 1280, 4000))
    start = time.process_time()
    assert compare(one, other).share > 0.9
    assert time.process_time() - start < 5
