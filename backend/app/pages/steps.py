"""Finds and does the steps that get a page ready, for the user and before every check.

If it isn't certain that something is what the user tapped on, it isn't tapped.
"""

import asyncio
import re
import time
import unicodedata
from collections.abc import Sequence
from contextlib import suppress
from dataclasses import dataclass, field
from typing import Literal

from playwright.async_api import ElementHandle, Frame, Page, Request
from playwright.async_api import Error as PlaywrightError
from playwright.async_api import TimeoutError as PlaywrightTimeout
from pydantic import TypeAdapter

from app.pages.loading import HEIGHT, PageError, runs_scripts
from app.pages.script import about, call
from app.pages.script import keep as hold
from app.pages.step import Hide, Hop, Scroll, Step, Tap

LOADED_WITHIN = 10  # seconds
NEEDED_WITHIN = 10
OTHERS_WITHIN = 5  # for all that don't have to be there, together
TAPPED_WITHIN = 2
CALM_WITHIN = 3
MOVED_WITHIN = 20  # until the page is there to which a tap leads
LONGEST_SCROLL = 15
END_FOR = 1.5  # seconds without anything new at the end of the page
A_MOMENT = 250  # milliseconds


class AlreadyDone(Exception):
    """The page was loaded again, and a careful tap may not be repeated. So it can't be got ready again."""


@dataclass
class Prepared:
    """What has happened in a check so far, also if it loads the page more than once."""

    used: set[int] = field(default_factory=set)  # steps for things that were there
    done: set[int] = field(default_factory=set)  # careful taps. Never again in this check


_STEPS = TypeAdapter(list[Step])


def steps_from(saved: list[dict]) -> list[Step]:
    return _STEPS.validate_python(saved)


def needs_browser(steps: Sequence[Step]) -> bool:
    """Hiding also works on a page without scripts."""
    return any(not isinstance(step, Hide) for step in steps)


def hide(steps: Sequence[Step]) -> list[Hide]:
    return [step for step in steps if isinstance(step, Hide)]


async def prepare(
    page: Page, steps: Sequence[Step], prepared: Prepared, keep: Sequence[str | None] = ()
) -> None:
    """Does what the user did, in order. Raises PageError if something that has to be there isn't.

    `keep`: selectors of what is watched, and so never hidden.
    """
    left = float(OTHERS_WITHIN)
    has_scripts = runs_scripts(page)
    if has_scripts and needs_browser(steps):
        try:  # the frames too, in which many popups are
            await page.wait_for_load_state("load", timeout=LOADED_WITHIN * 1000)
        except PlaywrightTimeout:
            pass
    for i, step in enumerate(steps):
        await _hide(page, steps, prepared, keep)
        if isinstance(step, Scroll) and has_scripts:
            await scroll_to_the_end(page)
        if not isinstance(step, Tap):
            continue
        if i in prepared.done:
            raise AlreadyDone
        start = time.monotonic()
        worked = False
        if has_scripts:
            if step.careful:
                prepared.done.add(i)  # before, because nobody knows what happens if it's cut off
            wait = NEEDED_WITHIN if step.needed else left
            worked = await tap(page, step, wait)
            if not worked and step.needed and await _close_late_ones(page, steps, prepared):
                worked = await tap(page, step, 0)  # something had come in front of it
        if worked:
            prepared.used.add(i)
        elif step.needed:
            raise PageError("step_failed", step.words or step.label)
        else:
            left = max(0, left - (time.monotonic() - start))
    await _hide(page, steps, prepared, keep)


async def finish(
    page: Page, steps: Sequence[Step], prepared: Prepared, keep: Sequence[str | None] = ()
) -> bool:
    """Right before reading: popups can be late. Whether there was one."""
    closed = runs_scripts(page) and await _close_late_ones(page, steps, prepared)
    await _hide(page, steps, prepared, keep)
    return closed


async def _close_late_ones(page: Page, steps: Sequence[Step], prepared: Prepared) -> bool:
    closed = False
    for i, step in enumerate(steps):
        if isinstance(step, Tap) and not step.needed and i not in prepared.used | prepared.done:
            if await tap(page, step, 0):
                prepared.used.add(i)
                closed = True
                if step.careful:
                    prepared.done.add(i)
    return closed


async def _hide(page: Page, steps: Sequence[Step], prepared: Prepared, keep: Sequence[str | None]) -> None:
    places = [i for i, step in enumerate(steps) if isinstance(step, Hide)]
    if places:
        parts = [steps[i].model_dump() for i in places]
        found = await call(page, "hide", {"parts": parts, "keep": list(keep)})
        prepared.used |= {i for i, there in zip(places, found, strict=True) if there}


# Tapping


async def tap(page: Page, step: Tap, wait: float, windows: list[str] | None = None) -> bool:
    """False if it isn't there, or something is in front of it. `wait` is in seconds.

    New windows are closed. Their addresses go into `windows`.
    """
    end = time.monotonic() + wait
    while True:
        element = None
        try:
            element = await _find(page, step)
            if element:
                x, y = step.place or (None, None)
                place = {"position": {"x": x, "y": y}} if step.place else {}
                # First only whether nothing is in front of it. What takes long after that is the page that
                # the tap leads to, and not the tap.
                await element.click(timeout=TAPPED_WITHIN * 1000, trial=True, **place)
                await _tapped(page, element, place, windows)
                return True
        except PlaywrightTimeout:
            pass  # something is in front of it, or it keeps moving
        except PlaywrightError:
            if page.is_closed():
                raise
            # The page has just moved on. What was looked for may be there in a moment.
        if time.monotonic() >= end:
            return False
        await page.wait_for_timeout(A_MOMENT)


async def is_there(page: Page, step: Tap) -> bool:
    return await _find(page, step) is not None


async def _tapped(page: Page, element: ElementHandle, place: dict, windows: list[str] | None) -> None:
    """From here on, it counts as done."""
    leaving, arrived = asyncio.Event(), asyncio.Event()

    def asked(request: Request) -> None:
        if request.is_navigation_request() and request.frame == page.main_frame:
            leaving.set()

    def failed(request: Request) -> None:  # such as a download
        if request.is_navigation_request() and request.frame == page.main_frame:
            arrived.set()

    listeners = {"request": asked, "requestfailed": failed, "domcontentloaded": lambda _: arrived.set()}
    for event, listener in listeners.items():
        page.on(event, listener)
    try:
        with suppress(PlaywrightTimeout):
            await element.click(timeout=TAPPED_WITHIN * 1000, no_wait_after=True, **place)
        await _calm(page, windows)
        if leaving.is_set():
            with suppress(TimeoutError):  # a site that doesn't answer
                await asyncio.wait_for(arrived.wait(), MOVED_WITHIN)
            await _calm(page, windows)
    finally:
        for event, listener in listeners.items():
            page.remove_listener(event, listener)


async def _calm(page: Page, windows: list[str] | None) -> None:
    """Waits for what the tap has set off."""
    await page.wait_for_timeout(300)
    for other in page.context.pages:
        if other is not page:
            if windows is not None:
                with suppress(PlaywrightTimeout):
                    await other.wait_for_url(lambda url: url != "about:blank", timeout=CALM_WITHIN * 1000)
                windows.append(other.url)
            await other.close()
    try:
        await page.wait_for_load_state("networkidle", timeout=CALM_WITHIN * 1000)
    except PlaywrightTimeout:
        pass  # some pages never stop


async def _find(page: Page, step: Tap) -> ElementHandle | None:
    """The element at its place if it's still the same one, or else the only one like it."""
    what = step.model_dump(include={"tag", "words", "label"})
    frame, here = page.main_frame, []
    for hop in step.path:
        here.append(hop.model_dump())
        if hop.into == "frame":
            around = (await hold(frame, "follow", here)).as_element()
            frame, here = (await around.content_frame() if around else None), []
            if frame is None:
                break
    if frame:
        found = (await hold(frame, "atItsPlace", {"path": here, **what})).as_element()
        if found:
            return found
        only = await _only_one([frame], what)
        if only:
            return only
    return await _only_one(page.frames, what)


async def _only_one(frames: Sequence[Frame], what: dict) -> ElementHandle | None:
    found = []
    for frame in frames:
        try:
            alike = await hold(frame, "lookAlikes", what)
            count = await alike.evaluate("all => all.length")
            if count:
                found += [(await alike.get_property("0")).as_element()] * count
        except PlaywrightError:
            continue  # an advert that is still loading
    return found[0] if len(found) == 1 else None


# What the user taps on


@dataclass(frozen=True)
class NoTap:
    """Why a tap there can't be a step."""

    reason: Literal["typing", "unreachable", "nothing"]


@dataclass(frozen=True)
class Hit:
    step: Tap
    front: bool  # it lies in front of the page, like a popup
    sends: bool  # it sends a form


async def at(page: Page, x: float, y: float) -> Hit | NoTap:
    """What's at this place of the whole page."""
    behind = y >= HEIGHT  # bars that are fixed to the window are only at the top of the picture
    await page.evaluate("y => scrollTo({ top: y, behavior: 'instant' })", y - HEIGHT / 2 if behind else 0)
    x, y = x - await page.evaluate("scrollX"), y - await page.evaluate("scrollY")
    frame, path, front = page.main_frame, [], False
    while True:
        what = "([source, x, y, behind]) => source.deepest(x, y, { behind })"
        source = await hold(frame, "itself")
        element = (await frame.evaluate_handle(what, [source, x, y, behind])).as_element()
        inner = await element.content_frame() if element else None
        if inner is None:
            break
        hops = await about(element, "pathTo")
        path += [Hop(**hop) for hop in hops[:-1]] + [Hop(selector=hops[-1]["selector"], into="frame")]
        front |= (await about(element, "tapOn")).get("front", False)
        left, top = await element.evaluate(
            "e => { const r = e.getBoundingClientRect(); return [r.x + e.clientLeft, r.y + e.clientTop] }"
        )
        x, y, frame, behind = x - left, y - top, inner, False
    if element is None:
        return NoTap("nothing")
    found = await about(element, "tapOn")
    if "reason" in found:
        return NoTap(found["reason"])
    place = None
    if found["isLarge"]:
        place = (round(x - found["box"][0]), round(y - found["box"][1]))
    path += [Hop(**hop) for hop in found["path"]]
    step = Tap(path=path, tag=found["tag"], words=found["words"], label=found["label"], place=place)
    front |= found["front"]
    return Hit(step.model_copy(update={"needed": not front}), front, found["sends"])


# "Order now" is risky, "Sort order" and "Your orders" aren't. Whole words, without accents.
_RISKY = """
    buy, order, (place|submit) (your |my |the |a )?(order|bid), purchase, pay( now)?, check ?out, donate,
    send, submit, delete, remove, cancel (my |your |the )?(order|subscription|account|booking|membership),
    subscribe, unsubscribe, sign (up|out|off), log ?(out|off), book( now)?, reserve, vote, bid,
    add to (your |my |the )?(cart|basket|bag|trolley),
    kaufen, bestellen, (be)?zahlen, spenden, senden, absenden, abschicken, loschen, entfernen, kundigen,
    stornieren, abonnieren, abbestellen, abmelden, ausloggen, buchen, reservieren, bieten, abstimmen,
    in den (warenkorb|einkaufswagen),
    acheter, commander, payer, envoyer, supprimer, resilier, s'?abonner, se desabonner, reserver, donner,
    voter, se deconnecter, deconnexion, annuler (ma|la|mon|l')? ?(commande|abonnement), ajouter au panier,
    comprar, pedir, pagar, enviar, eliminar, borrar, suscribir(se|me), darse de baja, reservar, donar, votar,
    cerrar sesion, cancelar (mi |el |la )?(pedido|suscripcion), (anadir|agregar) al? (la )?(carrito|cesta),
    اشتر, اشتري, شراء, اطلب, طلب, ادفع, دفع, ارسل, ارسال, احذف, حذف, اشترك, اشتراك, احجز, تبرع, صوت,
    (اضف|اضافه|اضافة) الى (السلة|السله|العربة), تسجيل الخروج, الغاء (الطلب|الاشتراك)
"""
_RISKY_WORDS = re.compile(
    rf"(?<!\w)(?:{'|'.join(word.strip() for word in _RISKY.split(',') if word.strip())})(?!\w)"
)
_NOT_RISKY = re.compile(
    r"(?<!\w)(?:sort|in|by|reverse|without|not?|ohne|sans|sin)\s+(?:\w+\s+)?(?:order|\w+ing)(?!\w)"
)
# Agreeing to cookies often sends a form.
_HARMLESS = re.compile(
    r"accept|agree|allow|reject|decline|cookie|akzept|zustimm|ablehn|erlaub|refuse|autoris|acept|rechaz"
    r"|permit|قبول|موافق|رفض|اوافق"
)


def risky_words(words: str) -> bool:
    text = unicodedata.normalize("NFKD", words)
    text = "".join(c for c in text if not unicodedata.category(c).startswith("M")).casefold()
    return bool(_RISKY_WORDS.search(_NOT_RISKY.sub(" ", text)))


def is_risky(hit: Hit) -> bool:
    """Whether the user should think about having this done again and again. It can't know everything."""
    words = f"{hit.step.words} {hit.step.label}"
    plain = unicodedata.normalize("NFKD", words).casefold()
    return risky_words(words) or (hit.sends and not _HARMLESS.search(plain))


# Scrolling


async def scroll_to_the_end(page: Page) -> None:
    """Down for as long as there's more, and back up."""
    start = since = time.monotonic()
    before = 0
    while time.monotonic() - start < LONGEST_SCROLL:
        height, at_the_end = await call(page, "scrollOn")
        if height != before or not at_the_end:
            before, since = height, time.monotonic()
        elif time.monotonic() - since > END_FOR:
            break
        await page.wait_for_timeout(A_MOMENT)
    await call(page, "scrollBack")
