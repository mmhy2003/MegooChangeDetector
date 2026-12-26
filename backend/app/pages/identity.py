"""What the browser says about itself.

Sites compare what they hear: the user agent, the "client hints" in headers, and what scripts see. So every
context is made here, and all of it always fits together. That a program is in control stays visible to
scripts (navigator.webdriver): the app doesn't pretend to be a person.
"""

import asyncio
from contextlib import suppress
from dataclasses import dataclass
from weakref import WeakKeyDictionary

from playwright.async_api import Browser, BrowserContext, Page
from playwright.async_api import Error as PlaywrightError


@dataclass(frozen=True)
class Identity:
    user_agent: str
    brands: tuple[tuple[str, str], ...]  # name and full version


# Of contexts that say something else than the browser itself.
_identities: WeakKeyDictionary[BrowserContext, Identity] = WeakKeyDictionary()


async def new_context(
    browser: Browser, identity: Identity | None = None, *, popups: bool = False, **options
) -> BrowserContext:
    """Without an identity, the browser says what it is. See browser/server.js for that.

    `popups`: the user is there, and may open some. Their first page is loaded before `_apply` can reach
    them, so what it sends is set for the whole context. Only scripts on that first page see the browser's
    own version.
    """
    if identity and popups:
        options |= {"user_agent": identity.user_agent, "extra_http_headers": _headers(identity)}
    context = await browser.new_context(**options)
    if identity:
        _identities[context] = identity
    running: set[asyncio.Task] = set()

    def opened(page: Page) -> None:
        if now := _identities.get(context):
            task = asyncio.create_task(_quietly_apply(page, now))
            running.add(task)
            task.add_done_callback(running.discard)

    context.on("page", opened)
    return context


def _headers(identity: Identity) -> dict[str, str]:
    brands = ", ".join(f'"{name}";v="{_major(version)}"' for name, version in identity.brands)
    return {"user-agent": identity.user_agent, "sec-ch-ua": brands}


def _major(version: str) -> str:
    return version.split(".")[0]


async def new_tab(context: BrowserContext) -> Page:
    page = await context.new_page()
    if identity := _identities.get(context):
        await _apply(page, identity)
    return page


async def take_over(context: BrowserContext, identity: Identity, secure: bool) -> None:
    """Changes what an open context says from now on. `secure`: the site has https."""
    _identities[context] = identity
    headers = _headers(identity)
    if not secure:
        del headers["sec-ch-ua"]  # browsers don't send it there
    await context.set_extra_http_headers(headers)
    for page in context.pages:
        await _apply(page, identity)


def has_taken_over(context: BrowserContext) -> bool:
    """Whether it says something else than the browser itself."""
    return context in _identities


async def _quietly_apply(page: Page, identity: Identity) -> None:
    with suppress(PlaywrightError):  # it's closed already
        await _apply(page, identity)


async def _apply(page: Page, identity: Identity) -> None:
    full = [{"brand": name, "version": version} for name, version in identity.brands]
    brands = [{"brand": name, "version": _major(version)} for name, version in identity.brands]
    devtools = await page.context.new_cdp_session(page)
    await devtools.send(
        "Emulation.setUserAgentOverride",
        {
            "userAgent": identity.user_agent,
            "platform": "Linux x86_64",
            "userAgentMetadata": {
                "brands": brands,
                "fullVersionList": full,
                "platform": "Linux",
                "platformVersion": "",
                "architecture": "x86",
                "model": "",
                "mobile": False,
            },
        },
    )
