import pytest

from conftest import SITE, sign_in
from sessions import PageState, SavedSession, capture, check, open_context, open_page

ALL_KINDS = ["cookie", "renewing", "local", "indexeddb", "session", "session-renewing"]


async def sign_in_and_capture(browser, user_agent, kind):
    context = await open_context(browser, user_agent)
    await sign_in(await context.new_page(), kind)
    saved = await capture(context, user_agent)
    await context.close()
    return saved


async def check_orders(browser, saved, kind):
    return await check(browser, saved, f"{SITE}/{kind}/orders", f"{SITE}/{kind}/login", "Your orders")


@pytest.mark.parametrize("kind", ALL_KINDS)
async def test_session_works_in_a_new_browser(browser, user_agent, site, kind):
    saved = await sign_in_and_capture(browser, user_agent, kind)
    saved = SavedSession.from_json(saved.to_json())
    for _ in range(3):
        result = await check_orders(browser, saved, kind)
        assert result.state == PageState.SIGNED_IN
        saved = result.session
    assert (await site.get("/control/state")).json()["login_attempts"] == 1


@pytest.mark.parametrize("kind", ALL_KINDS)
async def test_expired_session_is_signed_out_and_not_saved(browser, user_agent, site, kind):
    saved = await sign_in_and_capture(browser, user_agent, kind)
    await site.post("/control/expire")
    result = await check_orders(browser, saved, kind)
    assert result.state == PageState.SIGNED_OUT
    assert result.session == saved


async def test_page_that_does_not_load_is_an_error(browser, user_agent, site):
    saved = await sign_in_and_capture(browser, user_agent, "cookie")
    result = await check(
        browser, saved, "http://testsite:8999/orders", "http://testsite:8999/login", "Your orders"
    )
    assert result.state == PageState.ERROR
    assert result.session == saved


async def test_challenge_is_not_signed_out(browser, user_agent, site):
    saved = await sign_in_and_capture(browser, user_agent, "cookie")
    result = await check_orders(browser, saved, "guarded")
    assert result.state == PageState.CHALLENGED


async def test_token_renewed_during_a_visit_is_kept(browser, user_agent, site):
    saved = await sign_in_and_capture(browser, user_agent, "session")
    context = await open_context(browser, user_agent, saved)
    page = await open_page(context, saved)
    await page.goto(f"{SITE}/whoami")
    await page.evaluate("sessionStorage.setItem('token', 'renewed')")
    await page.reload()
    assert await page.evaluate("sessionStorage.getItem('token')") == "renewed"
    again = await capture(context, user_agent, saved)
    assert again.session_storage[SITE] == {"token": "renewed"}


async def test_site_that_clears_storage_to_renew_its_token(browser, user_agent, site):
    saved = await sign_in_and_capture(browser, user_agent, "session-renewing")
    context = await open_context(browser, user_agent, saved)
    page = await open_page(context, saved)
    for _ in range(3):
        await page.goto(f"{SITE}/session-renewing/orders")
        await page.wait_for_selector("text=Your orders", timeout=3000)


async def test_signing_out_during_a_visit_is_not_undone(browser, user_agent, site):
    saved = await sign_in_and_capture(browser, user_agent, "session")
    context = await open_context(browser, user_agent, saved)
    page = await open_page(context, saved)
    await page.goto(f"{SITE}/whoami")
    assert await page.evaluate("Object.keys(sessionStorage)") == ["token"]
    await page.evaluate("sessionStorage.clear()")
    await page.reload()
    assert await page.evaluate("sessionStorage.length") == 0


# Single-page apps often sign in at the address the app itself lives under.
@pytest.mark.parametrize("login_path", ["/local", "/local/orders"])
async def test_slow_page_is_not_signed_out(browser, user_agent, site, login_path):
    saved = await sign_in_and_capture(browser, user_agent, "local")
    await site.post("/control/slow", json={"seconds": 1.5})
    result = await check(browser, saved, f"{SITE}/local/orders", SITE + login_path, "Your orders")
    assert result.state == PageState.SIGNED_IN


async def test_browser_presents_flaresolverr_identity(browser, user_agent, site):
    page = await (await open_context(browser, user_agent)).new_page()
    assert (await (await page.goto(f"{SITE}/whoami")).json())["user-agent"] == user_agent
    assert await page.evaluate("navigator.userAgent") == user_agent
