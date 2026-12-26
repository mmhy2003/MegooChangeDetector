"""Taking a session out of a browser, and putting it into a new one."""

import json
from dataclasses import asdict, dataclass, replace
from operator import itemgetter
from typing import Self

from playwright.async_api import Browser, BrowserContext, Page
from playwright.async_api import Error as PlaywrightError

from app.cloudflare.ways import is_cloudflares
from app.pages.identity import new_context, new_tab
from app.pages.loading import HEIGHT, WIDTH, Pass

LARGEST = 10_000_000  # characters


class SessionTooLarge(Exception):
    """The site keeps too much in the browser."""


@dataclass(frozen=True)
class Session:
    """What keeps someone signed in. All of it is secret."""

    storage_state: dict  # cookies, local storage and IndexedDB, the way Playwright gives them
    session_storage: dict[str, dict[str, str]]  # origin -> items. Playwright leaves these out

    def __repr__(self) -> str:
        return "Session(…)"  # so that it can't end up in a log

    def to_json(self) -> str:
        text = json.dumps(asdict(self), sort_keys=True)
        if len(text) > LARGEST:
            raise SessionTooLarge
        return text

    @classmethod
    def from_json(cls, text: str) -> Self:
        return cls(**json.loads(text))


EMPTY = Session({"cookies": [], "origins": []}, {})


async def open_context(
    browser: Browser,
    session: Session | None,
    *,
    width: int = WIDTH,
    height: int = HEIGHT,
    scale: float = 1,
    popups: bool = False,
    with_: Pass | None = None,
) -> BrowserContext:
    """A new visitor, or one with a session. Its session storage comes with new_page."""
    context = await new_context(
        browser,
        with_.identity if with_ else None,
        popups=popups,
        viewport={"width": width, "height": height},
        device_scale_factor=scale,
        accept_downloads=False,
        service_workers="block",
        storage_state=session.storage_state if session else None,
    )
    if with_:
        await context.add_cookies(with_.cookies)
    return context


async def new_page(context: BrowserContext, session: Session | None) -> Page:
    """A tab with the session storage already in it.

    Session storage belongs to one tab, so it's filled in through an empty page at the site's address,
    before the site itself runs. That happens once: doing it on every page would undo what the site
    changes, such as a renewed token.
    """
    page = await new_tab(context)
    for origin, items in (session.session_storage if session else {}).items():
        empty = f"{origin}/__megoo_restore"
        await page.route(empty, lambda route: route.fulfill(content_type="text/html", body=""))
        await page.goto(empty)
        fill = "items => Object.entries(items).forEach(([k, v]) => sessionStorage.setItem(k, v))"
        await page.evaluate(fill, items)
        await page.unroute(empty)
    return page


async def capture(context: BrowserContext, before: Session | None) -> Session:
    """The session as it is now. `before` has the session storage of sites that aren't open at the moment."""
    session_storage = dict(before.session_storage) if before else {}
    for page in context.pages:
        try:
            origin, items = await page.evaluate("[location.origin, {...sessionStorage}]")
        except PlaywrightError:
            continue  # blank pages and errors have no storage
        if items:
            session_storage[origin] = items
        else:
            session_storage.pop(origin, None)
    state = await context.storage_state(indexed_db=True)
    # They'd be renewed with every visit, and each time the login would have to be confirmed.
    state["cookies"] = [cookie for cookie in state["cookies"] if not is_cloudflares(cookie["name"])]
    return Session(state, session_storage)


def with_cookies(session: Session, cookies: list[dict]) -> Session:
    """The session with what the site has changed in another browser."""
    key = itemgetter("name", "domain", "path")
    known = {key(cookie): cookie for cookie in session.storage_state["cookies"]}
    for cookie in cookies:
        # The others come back without the date on which they expire.
        if key(cookie) not in known or known[key(cookie)]["value"] != cookie["value"]:
            known[key(cookie)] = cookie
    return replace(session, storage_state=session.storage_state | {"cookies": list(known.values())})
