"""Makes a small JPEG of a picture: from stdin to stdout, with its width and height in front.

It's a process of its own for each one. A picture that is made to do harm only breaks this, and there's nothing
in here worth having.
"""

import io
import resource
import struct
import sys

MOST_MEMORY = 900_000_000  # bytes. The largest WebP needs 650 MB for a moment
MOST_SECONDS = 20
MOST_PIXELS = 40_000_000
LARGEST = 1600  # pixels on each side of the copy
FORMATS = ("JPEG", "PNG", "WEBP", "GIF", "AVIF", "BMP")
TOO_LARGE = 3  # the exit code. Everything else but 0 means that it can't be read


def unpack(data: bytes) -> tuple[bytes, int, int]:
    from PIL import AvifImagePlugin, Image, ImageOps

    AvifImagePlugin.DEFAULT_MAX_THREADS = 1  # each takes a part of the memory
    Image.MAX_IMAGE_PIXELS = None  # we have a limit of our own
    image = Image.open(io.BytesIO(data), formats=FORMATS)
    if image.width * image.height > MOST_PIXELS:
        raise SystemExit(TOO_LARGE)
    if image.mode.startswith("I"):  # grey, in 16 bits. Pillow would make all of it white
        image = image.point(lambda value: value * (1 / 256) + 0).convert("L")
        image.info.pop("transparency", None)  # that was one of the old values
    is_clear = image.mode in ("LA", "PA", "RGBA", "RGBa", "La") or "transparency" in image.info
    if is_clear and image.mode != "RGBA":
        image = image.convert("RGBA")
    elif image.mode in ("1", "P"):
        image = image.convert("RGB")
    image.thumbnail((LARGEST, LARGEST))  # for a JPEG, it isn't even unpacked at its full size
    image = ImageOps.exif_transpose(image)
    copy = Image.new("RGB", image.size, "white")
    copy.paste(image, mask=image.getchannel("A") if is_clear else None)
    out = io.BytesIO()
    copy.save(out, "JPEG", quality=85)  # without what was hidden in the old one
    return out.getvalue(), copy.width, copy.height


if __name__ == "__main__":
    resource.setrlimit(resource.RLIMIT_AS, (MOST_MEMORY, MOST_MEMORY))
    resource.setrlimit(resource.RLIMIT_CPU, (MOST_SECONDS, MOST_SECONDS))
    try:
        jpeg, width, height = unpack(sys.stdin.buffer.read())
    except Exception:
        raise SystemExit(1) from None  # without a word about what it was
    sys.stdout.buffer.write(struct.pack(">II", width, height) + jpeg)
