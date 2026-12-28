"""How much two screenshots differ, and where. Nothing here knows about pages or watches."""

import io
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from PIL import Image, ImageChops, ImageFilter

Level = Literal["little", "clearly", "very"]
# From which part of the surface on it's that different
LEVELS: dict[Level, float] = {"little": 0.005, "clearly": 0.05, "very": 0.25}
ALIKE = 0.005  # with less than this, it's the same look


def calm(level: Level | None) -> float:
    """How much of it can differ between two looks that count as the same. A small counter in a banner doesn't
    matter to someone who wants to know when that looks very different."""
    return max(ALIKE, LEVELS[level] / 2) if level else ALIKE


MOST_PIXELS = 1280 * 10_000
CELL = 8  # pixels each way
DIFFERS = 12  # of 255, on average in a cell
EDGE = 2  # pixels that one of them may be larger
MOST_PLACES = 20
# For images by themselves
SMALL = (32, 32)
OTHER_COLOUR = 32  # of 255
ANOTHER = 0.03  # of the surface

type Place = tuple[int, int, int, int]  # x, y, width, height


class Unusable(Exception):
    """It isn't a picture that our browser has made, or it's damaged."""


@dataclass(frozen=True)
class Difference:
    share: float  # of the surface, from 0 to 1
    places: list[Place]  # around what differs, in the larger one of the two


def check(jpeg: bytes, size: tuple[int, int]) -> None:
    """Whether it can be used, and has the size that was asked for."""
    _open(jpeg, size)


def compare(before: bytes, after: bytes) -> Difference:
    """By what can be seen. Something that has moved by a pixel, or whose edges are drawn a little
    differently, is the same."""
    one, other = _open(before), _open(after)
    both = min(one.width, other.width), min(one.height, other.height)
    whole = max(one.width, other.width), max(one.height, other.height)
    if whole[0] - both[0] <= EDGE and whole[1] - both[1] <= EDGE:
        whole = both
    one, other = (image if image.size == both else image.crop((0, 0, *both)) for image in (one, other))
    cells = _difference(one, other).reduce(CELL).point(lambda value: 255 if value >= DIFFERS else 0)
    if whole != both:
        # What only one of them has is different too.
        all_cells = Image.new("L", tuple(-(-side // CELL) for side in whole), 255)
        all_cells.paste(cells, (0, 0))
        cells = all_cells
    count = cells.histogram()[255]
    return Difference(count / (cells.width * cells.height), _places(cells, whole) if count else [])


def is_another(before: bytes, after: bytes) -> bool:
    """Whether two images are of something else. Their size, quality and format don't matter."""
    one, other = (_open(jpeg).resize(SMALL, Image.Resampling.BOX) for jpeg in (before, after))
    others = sum(_strongest(ImageChops.difference(one, other)).histogram()[OTHER_COLOUR + 1 :])
    return others >= ANOTHER * SMALL[0] * SMALL[1]


def is_blank(jpeg: bytes) -> bool:
    """Whether it's of one colour, or nearly so."""
    return all(most - least < OTHER_COLOUR for least, most in _open(jpeg).getextrema())


def _open(jpeg: bytes, size: tuple[int, int] | None = None) -> Image.Image:
    try:
        image = Image.open(io.BytesIO(jpeg), formats=["JPEG"])
        # Both are known before anything is unpacked.
        if image.width * image.height > MOST_PIXELS or (size and image.size != size):
            raise Unusable
        return image.convert("RGB")
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise Unusable from None


def _strongest(image: Image.Image) -> Image.Image:
    """Of the three colours."""
    red, green, blue = image.split()
    return ImageChops.lighter(ImageChops.lighter(red, green), blue)


def _difference(one: Image.Image, other: Image.Image) -> Image.Image:
    """For each pixel, how far it's from all that are within one step of its place in the other picture."""
    return _strongest(ImageChops.lighter(_beyond(one, other), _beyond(other, one)))


def _beyond(one: Image.Image, other: Image.Image) -> Image.Image:
    brightest, darkest = _spread(other, ImageChops.lighter), _spread(other, ImageChops.darker)
    return ImageChops.lighter(ImageChops.subtract(one, brightest), ImageChops.subtract(darkest, one))


def _spread(image: Image.Image, which: Callable[[Image.Image, Image.Image], Image.Image]) -> Image.Image:
    """The brightest or the darkest within one step. Pillow's own filters take five times as long."""
    for x, y in ((1, 0), (0, 1)):
        image = which(which(image, ImageChops.offset(image, x, y)), ImageChops.offset(image, -x, -y))
    return image


def _places(cells: Image.Image, size: tuple[int, int]) -> list[Place]:
    """Rectangles around cells that differ and are close to each other."""
    width, height = cells.size
    differs = cells.tobytes()
    near = cells.filter(ImageFilter.MaxFilter(3)).tobytes()
    seen = bytearray(len(near))
    found = []
    for start in range(len(near)):
        if not near[start] or seen[start]:
            continue
        seen[start] = 1
        waiting, count = [start], 0
        left, top, right, bottom = width, height, -1, -1
        while waiting:
            cell = waiting.pop()
            y, x = divmod(cell, width)
            if differs[cell]:
                count += 1
                left, top, right, bottom = min(left, x), min(top, y), max(right, x), max(bottom, y)
            for next_x, next_y in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
                next_cell = next_y * width + next_x
                if 0 <= next_x < width and 0 <= next_y < height and near[next_cell] and not seen[next_cell]:
                    seen[next_cell] = 1
                    waiting.append(next_cell)
        end = min((right + 1) * CELL, size[0]), min((bottom + 1) * CELL, size[1])
        found.append((count, (left * CELL, top * CELL, end[0] - left * CELL, end[1] - top * CELL)))
    largest = sorted(found, reverse=True)[:MOST_PLACES]
    return sorted((place for _, place in largest), key=lambda place: (place[1], place[0]))
