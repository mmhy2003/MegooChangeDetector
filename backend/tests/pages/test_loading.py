import asyncio

import pytest

from app.config import get_settings
from app.pages.browser import Chrome
from app.pages.loading import PageError, go, open_page


async def code_of(opened, *args, **options):
    with pytest.raises(PageError) as caught:
        async with opened(*args, **options):
            pass
    return caught.value.code


@pytest.mark.parametrize("quickly", [True, False], ids=["quickly", "fully"])
@pytest.mark.parametrize(
    ("answer", "code"),
    [
        ({"status": 404}, "not_there"),
        ({"status": 410}, "not_there"),
        ({"status": 503}, "site_error"),
        ({"status": 403}, "refused"),
        ({"status": 429}, "refused"),
        ({"status": 403, "headers": {"cf-mitigated": "challenge"}}, "cloudflare"),
        ({"headers": {"content-type": "application/pdf"}}, "not_a_page"),
        ({"headers": {"content-type": "application/zip"}}, "not_a_page"),
        ({"headers": {"content-disposition": "attachment"}}, "not_a_page"),
        ({"delay": 6}, "too_slow"),
    ],
    ids=str,
)
async def test_page_errors(opened, site, answer, code, quickly):
    await site.shows("<h1>x</h1>", **answer)
    assert await code_of(opened, quickly=quickly, limit=3) == code


@pytest.mark.parametrize(
    "url", ["http://no-such-host.invalid/", "http://testsite:9999/", "https://testsite:8000/"]
)
async def test_no_answer(opened, url):
    assert await code_of(opened, url) == "no_answer"


async def test_plain_text_can_be_watched(opened, site):
    await site.shows("just text", headers={"content-type": "text/plain"})
    async with opened() as page:
        assert await page.inner_text("body") == "just text"


async def test_a_page_that_opens_after_a_script_ran(opened, site):
    await site.shows("<h1>In</h1>", wall=True)
    assert await code_of(opened, quickly=True) == "refused"
    async with opened() as page:
        assert await page.inner_text("h1") == "In"


async def test_the_browser_does_not_say_it_is_automated(opened, site):
    await site.shows("<h1>x</h1>")
    async with opened() as page:
        agent = await page.evaluate("navigator.userAgent")
    assert "Headless" not in agent
    assert "Chrome/161.0.0.0 " in agent


async def test_visits_do_not_remember_each_other(opened, site):
    await site.shows(
        "<script>localStorage.n = (+localStorage.n || 0) + 1; document.title = localStorage.n</script>"
    )
    for _ in range(2):
        async with opened() as page:
            assert await page.title() == "1"


async def test_messages_and_new_windows_do_not_get_in_the_way(opened, site):
    await site.shows("<h1>x</h1><script>alert('hi'); window.open('/page/other'); confirm('?')</script>")
    async with opened(limit=5) as page:
        assert await page.inner_text("h1") == "x"


async def test_browser_comes_back_after_stopping(site):
    await site.shows("<h1>x</h1>")
    async with Chrome(get_settings().browser_url) as chrome:
        browser = await chrome.browser()
        with pytest.raises(PageError) as caught:
            async with open_page(browser, site.url, False) as page:
                await browser.close()
                await page.title()
        assert caught.value.code == "browser_stopped"
        async with open_page(await chrome.browser(), site.url, False) as page:
            assert await page.inner_text("h1") == "x"


async def test_no_browser_at_all():
    async with Chrome("ws://testsite:9999/nothing") as chrome:
        with pytest.raises(PageError) as caught:
            await chrome.browser()
        assert caught.value.code == "browser_stopped"


async def test_pages_cannot_control_the_browser(opened, site):
    await site.shows("""<script>
      window.opened = [];
      for (const host of ['127.0.0.1', 'localhost', 'browser'])
        for (const path of ['', 'secret-path', 'playwright']) {
          const socket = new WebSocket(`ws://${host}:3000/${path}`);
          socket.onopen = () => opened.push(socket.url);
        }
    </script>""")
    async with opened() as page:
        await asyncio.sleep(2)
        assert await page.evaluate("window.opened") == []


async def test_the_browser_cannot_reach_the_database(opened):
    assert await code_of(opened, "http://db:5432/") == "no_answer"


async def test_the_next_page_after_one_that_failed(opened, site):
    """The browser shows an error page of its own, sometimes only when the next page is on its way."""
    await site.shows("<p>fine</p>")
    await site.shows("", name=f"{site.name}-bad", status=500)
    async with opened() as page:
        for n in range(20):
            for _ in range(1 + n % 2):
                with pytest.raises(PageError):
                    await go(page, f"{site.url}-bad", 20)
            await go(page, site.url, 20)
            assert await page.inner_text("p") == "fine"
