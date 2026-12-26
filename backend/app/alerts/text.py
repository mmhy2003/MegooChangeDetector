import unicodedata
from collections.abc import Callable

_JOINER = "\u200d"  # holds several emoji together, such as a family


def shorten(text: str, fits: Callable[[str], bool]) -> str:
    """The longest start of the text that fits, with "…" if something is missing.

    It's cut only between whole characters, as people see them. "" if nothing fits.
    """
    if fits(text):
        return text
    low, high = 0, len(text)
    while low < high:  # the longest start that fits
        middle = (low + high + 1) // 2
        if fits(text[:middle] + "…"):
            low = middle
        else:
            high = middle - 1
    while low > 0 and _is_inside(text, low):
        low -= 1
    return text[:low] + "…" if low else ""


def _is_inside(text: str, place: int) -> bool:
    """Whether cutting here would split what looks like one character."""
    if place >= len(text):
        return False
    before, after = text[place - 1], text[place]
    if _JOINER in (before, after) or unicodedata.category(after).startswith("M"):
        return True
    if "\U0001f3fb" <= after <= "\U0001f3ff":  # skin colours
        return True
    if _is_flag_half(after):  # a flag is two of these
        start = place
        while start > 0 and _is_flag_half(text[start - 1]):
            start -= 1
        return (place - start) % 2 == 1
    return False


def _is_flag_half(character: str) -> bool:
    return "\U0001f1e6" <= character <= "\U0001f1ff"
