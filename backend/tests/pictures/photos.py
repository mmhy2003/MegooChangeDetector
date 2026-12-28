"""Pictures to compare, made up."""

import io
import random

from PIL import Image, ImageDraw

RED, BLUE = (200, 40, 40), (40, 40, 200)


def photo(seed: int, width: int = 800, height: int = 600) -> Image.Image:
    """Something like a photo: soft noise at several scales, with a few things in it."""
    some = random.Random(seed)  # noqa: S311
    image = Image.new("RGB", (width, height), tuple(some.randrange(60, 200) for _ in range(3)))
    for size, strength in ((4, 0.5), (12, 0.3), (60, 0.15)):
        noise = Image.frombytes("RGB", (size, size), some.randbytes(size * size * 3))
        image = Image.blend(image, noise.resize((width, height), Image.Resampling.BICUBIC), strength)
    draw = ImageDraw.Draw(image)
    for _ in range(6):
        x, y, r = some.randrange(width), some.randrange(height), some.randrange(width // 12, width // 4)
        draw.ellipse((x - r, y - r, x + r, y + r), fill=tuple(some.randrange(256) for _ in range(3)))
    return image


def product(colour: tuple[int, int, int], *, right: int = 0) -> Image.Image:
    """Something on white, the way shops show it."""
    image = Image.new("RGB", (800, 600), "white")
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((300 + right, 150, 500 + right, 480), 30, fill=colour)
    draw.ellipse((340 + right, 90, 460 + right, 200), fill=tuple(c * 2 // 3 for c in colour))
    return image


def jpeg(image: Image.Image, quality: int = 90, size: tuple[int, int] | None = None) -> bytes:
    file = io.BytesIO()
    (image.resize(size, Image.Resampling.LANCZOS) if size else image).save(file, "JPEG", quality=quality)
    return file.getvalue()
