"""Sessions, and telling whether they're still good, with the real browser and the test site."""

import pytest

from app.logins.sessions import capture, new_page, open_context
from app.logins.signed_in import Verdict, check, compare, look
from app.pages.loading import PageError
from tests.pages.logins import STORAGE_KINDS, Person


@pytest.fixture
async def browser(chrome):
    return await chrome.browser()


@pytest.fixture
def person(site, browser):
    return lambda kind="cookie": Person(site.client, browser, kind)


async def view(browser, session, url):
    context = await open_context(browser, session)
    try:
        page = await new_page(context, session)
        return await look(page, url), await capture(context, session)
    finally:
        await context.close()


async def verdict(browser, session, person, marks):
    context = await open_context(browser, session)
    try:
        page = await new_page(context, session)
        return await check(page, person.url, person.sign_in_url, marks), await capture(context, session)
    finally:
        await context.close()


@pytest.mark.parametrize("kind", [*STORAGE_KINDS, "same"])
async def test_a_saved_session_is_recognised_and_so_is_its_end(person, browser, kind):
    person = person(kind)
    session = await person.signs_in()
    inside, session = await view(browser, session, person.url)
    outside, _ = await view(browser, None, person.url)
    marks = compare(inside, outside)
    for _ in range(3):  # sites that renew the session need the newest one each time
        result, session = await verdict(browser, session, person, marks)
        assert result == Verdict.SIGNED_IN
    await person.change(expire=True)
    result, _ = await verdict(browser, session, person, marks)
    assert result == Verdict.SIGNED_OUT


async def test_a_renewed_token_is_not_undone_by_restoring(person, browser):
    person = person("session-renewing")
    session = await person.signs_in()
    context = await open_context(browser, session)
    page = await new_page(context, session)
    for _ in range(3):  # each visit swaps the token for a new one
        await page.goto(person.url)
        await page.get_by_text("Your orders").wait_for()
    await context.close()


async def test_a_page_that_anyone_can_see_has_no_marks(browser, site):
    clock = "<p>Prices</p><p id=t></p><script>t.textContent = 'It is ' + performance.timeOrigin</script>"
    await site.shows(clock)
    inside, _ = await view(browser, None, site.url)
    outside, _ = await view(browser, None, site.url)
    assert compare(inside, outside, live=("Prices", "It is 12")) is None


async def test_a_slow_page_does_not_look_signed_out(browser, site):
    """The menu says "Log in" until the page has found out who you are."""
    await site.shows("<p>Prices</p><p>Log in</p>")
    outside, _ = await view(browser, None, site.url)
    slow = """<p>Prices</p><p id=who>Log in</p>
    <script>setTimeout(() => { who.textContent = 'Sign out' }, 3000)</script>"""
    await site.shows(slow)
    inside, _ = await view(browser, None, site.url)
    marks = compare(inside, outside)
    assert marks.inside == ["Sign out"]
    context = await open_context(browser, None)
    page = await new_page(context, None)
    assert await check(page, site.url, "http://testsite:8000/login", marks) == Verdict.SIGNED_IN
    await context.close()


@pytest.mark.parametrize(("status", "code"), [(403, "refused"), (429, "refused"), (503, "site_error")])
async def test_a_refusal_is_not_a_verdict(person, browser, status, code):
    person = person()
    session = await person.signs_in()
    inside, _ = await view(browser, session, person.url)
    outside, _ = await view(browser, None, person.url)
    await person.change(refuse=status)
    with pytest.raises(PageError) as caught:
        await verdict(browser, session, person, compare(inside, outside))
    assert caught.value.code == code


async def test_not_knowing_takes_a_while_but_ends(browser, site, person):
    await site.shows("<p>A page that has nothing to do with it</p>")
    marks = compare(await seen(browser, site, "<p>Sign out</p>"), await seen(browser, site, "<p>Log in</p>"))
    await site.shows("<p>Something new</p>")
    context = await open_context(browser, None)
    page = await new_page(context, None)
    assert await check(page, site.url, "http://testsite:8000/login", marks, within=3) == Verdict.UNCLEAR
    await context.close()


async def seen(browser, site, html):
    await site.shows(html)
    return (await view(browser, None, site.url))[0]
