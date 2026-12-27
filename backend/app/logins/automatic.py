"""Sign in for me: signs in with a stored username and password, the way the user would.

It tries once. Whatever goes wrong, the user is asked instead, because repeated attempts can lock an
account. Errors of Playwright can contain what was typed, so they never leave this module.
"""

import asyncio
import logging
import time
from contextlib import suppress
from datetime import timedelta
from urllib.parse import urlsplit

from playwright.async_api import Browser, ElementHandle, Frame, Page
from playwright.async_api import Error as PlaywrightError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.clock import Clock
from app.cloudflare.ways import Doors, MoreTime, more_of
from app.logins import service
from app.logins.service import Credentials
from app.logins.sessions import Session, SessionTooLarge, capture, new_page, open_context
from app.logins.signed_in import Verdict, check
from app.logins.visits import Access
from app.pages.browser import Chrome
from app.pages.loading import PageError, explain_error
from app.vault import VaultError

log = logging.getLogger("checker")

LONGEST = 120  # seconds for a whole try
FORM_WITHIN = 15
PATIENCE = timedelta(hours=1)  # with a sign-in page that can't be opened. An outage passes, a move doesn't
ANSWER_WITHIN = 15

REASONS = {
    "form_not_found": "The app couldn't find where to type the username and password.",
    "not_signed_in": "The site didn't let the app in. The password may be wrong, or the site "
    "asked for a code.",
    "moved": "The sign-in page is somewhere else now, so the password wasn't typed.",
    "not_secure": "The sign-in form belongs to another site without a secure connection, so the password "
    "wasn't typed.",
    "too_slow": "The site took too long.",
    "unreachable": "The sign-in page couldn't be opened for an hour.",
    "sign_in_first": "Sign in yourself first, and then turn this on.",
    "stopped": "The app was stopped while it was trying.",
}

# The last text field before the password that people can see.
NAME_BEFORE = """password => {
  const seen = e => e.checkVisibility() && !e.disabled && !e.readOnly;
  const fields = [...document.querySelectorAll('input')].filter(seen)
    .filter(e => ['text', 'email', 'tel', ''].includes(e.getAttribute('type') ?? ''))
    .filter(e => e.compareDocumentPosition(password) & Node.DOCUMENT_POSITION_FOLLOWING);
  return fields.at(-1) ?? null;
}"""
# For sites that ask for the name first, and for the password on the next page.
NAME_ALONE = """() => {
  const seen = e => e.checkVisibility() && !e.disabled && !e.readOnly;
  const fields = [...document.querySelectorAll('input')].filter(seen)
    .filter(e => ['text', 'email', 'tel', ''].includes(e.getAttribute('type') ?? ''));
  return fields.find(e => /username|email/.test(e.autocomplete) || e.type === 'email')
    ?? fields.find(e => /user|email|login/i.test(e.name + ' ' + e.id)) ?? null;
}"""


class DidNotWork(Exception):
    """`reason` is one of REASONS."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.message = REASONS[reason]


async def sign_in(
    browser: Browser, login: Access, credentials: Credentials, doors: Doors
) -> tuple[Session, str]:
    """Gives back the session, and where the password was typed.

    Raises DidNotWork, or PageError if the site has a problem and nothing was typed yet.
    """
    context, typed = None, False
    try:
        async with asyncio.timeout(LONGEST) as time_left:
            context = await open_context(browser, None)
            page = await new_page(context, None)
            await _open_form(page, login.sign_in_url, doors, more_of(time_left))
            password = await _password_field(page, 0)
            if password is None:
                name = await _find(page, NAME_ALONE)
                if name is None:
                    raise DidNotWork("form_not_found")
                frame, field = name
                _make_sure(frame, login, credentials.origin, is_name=True)
                typed = True
                await field.fill(credentials.username)
                await field.press("Enter")
                password = await _password_field(page, FORM_WITHIN)
                if password is None:
                    raise DidNotWork("form_not_found")
            frame, field = password
            origin = _make_sure(frame, login, credentials.origin)
            typed = True
            name = (await frame.evaluate_handle(NAME_BEFORE, field)).as_element()
            if name:
                await name.fill(credentials.username)
            await field.fill(credentials.password)
            await field.press("Enter")
            await _wait_for_answer(page)
            verdict = await check(page, login.test_url, login.sign_in_url, login.marks)
            if verdict != Verdict.SIGNED_IN:
                raise DidNotWork("not_signed_in")
            return await capture(context, None), origin
    except TimeoutError:
        raise DidNotWork("too_slow") from None
    except PageError:
        if typed:
            raise DidNotWork("not_signed_in") from None
        raise
    except PlaywrightError as error:
        if typed:
            raise DidNotWork("not_signed_in") from None
        raise explain_error(error, browser) from None
    finally:
        if context is not None:
            with suppress(PlaywrightError):
                await context.close()


async def _open_form(page: Page, url: str, doors: Doors, more_time: MoreTime) -> None:
    """Waits until there's something to fill in."""
    try:
        await doors.open_in(page, url, more_time=more_time)
    except PageError as error:
        if error.detail != "401":  # some sites show their form with that
            raise
    start = time.monotonic()
    while time.monotonic() - start < FORM_WITHIN:
        if await _password_field(page, 0) or await _find(page, NAME_ALONE):
            return
        await asyncio.sleep(0.25)


async def _password_field(page: Page, within: float) -> tuple[Frame, ElementHandle] | None:
    start = time.monotonic()
    while True:
        for frame in page.frames:
            with suppress(PlaywrightError):  # it's moving on
                field = await frame.query_selector("input[type=password]:visible")
                if field:
                    return frame, field
        if time.monotonic() - start >= within:
            return None
        await asyncio.sleep(0.25)


async def _find(page: Page, script: str) -> tuple[Frame, ElementHandle] | None:
    for frame in page.frames:
        with suppress(PlaywrightError):
            if field := (await frame.evaluate_handle(script)).as_element():
                return frame, field
    return None


def _make_sure(frame: Frame, login: Access, origin: str | None, is_name: bool = False) -> str:
    """That it's the right place to type something secret. Gives back its origin.

    The username can be asked for at the sign-in address itself, and the password somewhere else.
    """
    here, asked = urlsplit(frame.url), urlsplit(login.sign_in_url)
    found = f"{here.scheme}://{here.netloc}"
    asked_itself = f"{asked.scheme}://{asked.netloc}"
    if origin and found != origin and not (is_name and found == asked_itself):
        raise DidNotWork("moved")
    if here.scheme != "https" and here.netloc != asked.netloc:
        raise DidNotWork("not_secure")
    return found


async def _wait_for_answer(page: Page) -> None:
    """Until the form is gone. After a wrong password it's still there, or there again."""
    start = time.monotonic()
    await asyncio.sleep(0.5)
    while time.monotonic() - start < ANSWER_WITHIN and await _password_field(page, 0):
        await asyncio.sleep(0.25)
    with suppress(PlaywrightError):
        await page.wait_for_load_state("networkidle", timeout=5000)


class Automatic:
    """Uses it when a visit finds that the session has ended."""

    def __init__(
        self, sessions: async_sessionmaker[AsyncSession], chrome: Chrome, clock: Clock, doors: Doors
    ):
        self._doors = doors
        self._sessions = sessions
        self._chrome = chrome
        self._clock = clock

    async def recover(self, login: Access) -> bool:
        """True if it's signed in again. Raises PageError if the site has a problem and nothing was typed.

        False if the user has to do it: because that's what they chose, or because it didn't work.
        """
        async with self._sessions.begin() as db:
            row = await service.get(db, login.id, lock=True)
            ours = row.session_version == login.version and row.state == "ready"
            if not ours or row.automatic != "on" or row.automatic_failed:
                return False
            try:
                credentials = service.read_credentials(row)
            except VaultError:
                return False
            # Already now, in case the checker is stopped in the middle.
            row.automatic_failed, row.automatic_message = True, REASONS["stopped"]
        try:
            if login.marks is None:
                return False
            session, _ = await sign_in(await self._chrome.browser(), login, credentials, self._doors)
            async with self._sessions.begin() as db:
                await service.signed_in(db, login.id, session, None, None, self._clock())
        except PageError:
            async with self._sessions.begin() as db:
                row = await service.get(db, login.id, lock=True)
                row.automatic_waits_since = row.automatic_waits_since or self._clock()
                if self._clock() - row.automatic_waits_since >= PATIENCE:
                    row.automatic_message = REASONS["unreachable"]
                    return False
                row.automatic_failed, row.automatic_message = False, None
            raise
        except (DidNotWork, SessionTooLarge) as error:
            message = getattr(error, "message", REASONS["not_signed_in"])
            log.info("Signing in for the user didn't work")
            async with self._sessions.begin() as db:
                (await service.get(db, login.id, lock=True)).automatic_message = message
            return False
        return True
