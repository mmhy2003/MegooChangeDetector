import asyncio
import base64
import io
import json
import struct
import time
import zlib

import pytest
from conftest import OWN
from PIL import Image

RED, BLUE = (200, 30, 40), (20, 60, 200)


def file(size=(60, 40), format="JPEG", colour=RED, mode="RGB", **how):
    out = io.BytesIO()
    Image.new(mode, size, colour).save(out, format, **how)
    return out.getvalue()


@pytest.fixture
def picture(server, http):
    async def picture(url):
        async with http.post(f"{server.address}/picture", json={"url": url}) as response:
            assert response.status == 200
            answer = await response.json()
        if "jpeg" not in answer:
            return answer
        image = Image.open(io.BytesIO(base64.b64decode(answer["jpeg"])))
        assert (image.format, image.size) == ("JPEG", (answer["width"], answer["height"]))
        return image

    return picture


def nearly(pixel, colour):
    return all(abs(a - b) <= 12 for a, b in zip(pixel, colour, strict=True))


@pytest.mark.parametrize("format", ["JPEG", "PNG", "WEBP", "GIF", "AVIF", "BMP"])
async def test_formats(picture, media, format):
    await media.has(file(format=format), type="application/octet-stream")
    image = await picture(f"{media.url}/avatar?sig=1")
    assert image.size == (60, 40)
    assert nearly(image.getpixel((30, 20)), RED)
    (asked,) = await media.asked()
    assert asked["headers"]["user-agent"] == "Change Detector"
    assert "x-key" not in asked["headers"] and asked["query"] == "sig=1"


async def test_a_large_one_gets_smaller(picture, media):
    await media.has(file((3000, 1000)))
    assert (await picture(media.url)).size == (1600, 533)


async def test_transparent_parts_become_white(picture, media):
    for format in ("PNG", "WEBP"):
        await media.has(file(format=format, mode="RGBA", colour=(*RED, 0)))
        assert nearly((await picture(media.url)).getpixel((5, 5)), (255, 255, 255))
    out = io.BytesIO()
    Image.new("P", (60, 40), 0).save(out, "GIF", transparency=0)
    await media.has(out.getvalue())
    assert nearly((await picture(media.url)).getpixel((5, 5)), (255, 255, 255))


async def test_the_first_picture_of_an_animation(picture, media):
    out = io.BytesIO()
    first, second = Image.new("RGB", (60, 40), RED), Image.new("RGB", (60, 40), BLUE)
    first.save(out, "GIF", save_all=True, append_images=[second], duration=100)
    await media.has(out.getvalue())
    assert nearly((await picture(media.url)).getpixel((5, 5)), RED)


async def test_what_is_hidden_in_it(picture, media):
    exif = Image.Exif()
    exif[0x0112], exif[0x010E] = 6, "SECRET-PLACE"  # it has to be turned
    await media.has(file(exif=exif, comment=b"SECRET"))
    image = await picture(media.url)
    assert image.size == (40, 60)
    assert not image.getexif() and not {"exif", "icc_profile", "comment"} & image.info.keys()


async def test_other_colours(picture, media):
    for mode, colour in (("L", 128), ("CMYK", (0, 200, 200, 20)), ("1", 1), ("I;16", 30000)):
        await media.has(file(format="JPEG" if mode == "CMYK" else "PNG", mode=mode, colour=colour))
        assert (await picture(media.url)).mode == "RGB"


async def test_grey_in_16_bits(picture, media):
    row = struct.pack("<H", 60 * 256) * 30 + struct.pack("<H", 180 * 256) * 30
    image = Image.frombytes("I;16", (60, 40), row * 40)
    out = io.BytesIO()
    image.save(out, "PNG")
    await media.has(out.getvalue())
    copy = await picture(media.url)
    assert nearly(copy.getpixel((10, 20)), (60, 60, 60))
    assert nearly(copy.getpixel((50, 20)), (180, 180, 180))


async def test_the_largest_ones(server, picture, media):
    for format in ("PNG", "JPEG", "WEBP"):
        await media.has(file((8000, 5000), format))
        assert (await picture(media.url)).size == (1600, 1000), format
    assert server.most_memory < 200


@pytest.mark.parametrize(
    ("data", "error"),
    [
        (file((8001, 5125), "PNG"), "too_large"),
        (b"\xff\xd8" + bytes(10_000_000), "too_large"),
        (b"<h1>Hello</h1>", "not_a_picture"),
        (b'<svg xmlns="http://www.w3.org/2000/svg"/>', "not_a_picture"),
        (file((300, 300), "PNG")[:200], "not_a_picture"),
        (file(format="TIFF"), "not_a_picture"),
    ],
)
async def test_refused(picture, media, data, error):
    await media.has(data, type="image/png")
    assert (await picture(media.url))["error"] == error


async def test_a_file_that_is_not_there(picture, media):
    await media.has(file(), status=403)
    assert await picture(media.url) == {"error": "not_accepted", "detail": "403"}
    assert (await picture("http://testsite:8000/media/none"))["detail"] == "404"


async def test_too_slow(picture, media):
    await media.has(file(), delay=5)
    assert (await picture(media.url))["error"] == "too_slow"


def huge(width, height):
    """A PNG of one colour, a few hundred KB large."""

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    packer = zlib.compressobj(9)
    row = bytes(width // 8 + 1)
    rows = b"".join(packer.compress(row * 100) for _ in range(height // 100)) + packer.flush()
    header = struct.pack(">IIBBBBB", width, height, 1, 0, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", rows) + chunk(b"IEND", b"")


async def test_a_small_file_that_unpacks_to_a_huge_one(server, picture, media):
    await media.has(huge(30_000, 30_000))
    begin = time.monotonic()
    assert (await picture(media.url))["error"] == "too_large"
    assert time.monotonic() - begin < 4
    assert server.most_memory < 200


async def test_one_that_breaks_does_not_stop_others(server, picture, media, make_media, http, monkeypatch):
    """Many at once, of which most are broken in the middle."""
    good = make_media()
    await good.has(file())
    whole = file((4000, 4000), "PNG")
    await media.has(whole[: len(whole) // 2])
    answers = await asyncio.gather(*(picture(media.url) for _ in range(5)), picture(good.url))
    assert [answer["error"] for answer in answers[:5]] == ["not_a_picture"] * 5
    assert answers[5].size == (60, 40)
    async with http.get(f"{server.address}/health") as r:
        assert r.status == 200


async def test_own_addresses(picture, media, make_media):
    own = make_media(OWN)
    await own.has(file())
    assert (await picture(own.url))["error"] == "own_address"
    await media.has(file(), status=302, headers=json.dumps({"location": own.url}))
    assert (await picture(media.url))["error"] == "own_address"
    assert await own.asked() == []


async def test_not_a_question(server, http):
    for body in (b"x", b"[]", b'{"url": 5}', b"{}"):
        for path in ("picture", "play"):
            async with http.post(f"{server.address}/{path}", data=body) as r:
                assert r.status == 400
