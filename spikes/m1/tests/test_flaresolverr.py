import json
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from conftest import SITE, sign_in
import flaresolverr
from flaresolverr import SolveFailed, solve, to_flaresolverr_cookies, to_playwright_cookies
from probe import Site, probe, watch
from sessions import PageState, SavedSession, capture, check, open_context


def session_with_cookies(*cookies):
    state = {"cookies": [{"name": n, "value": "v", "domain": d, "path": "/"} for n, d in cookies], "origins": []}
    return SavedSession(state, {}, "agent")


def public_site(url):
    return Site("Site A", url if url.startswith("http") else SITE + url, None, "Your orders")


async def signed_in_site(browser, user_agent, kind):
    context = await open_context(browser, user_agent)
    await sign_in(await context.new_page(), "cookie" if kind == "guarded" else kind)
    saved = await capture(context, user_agent)
    await context.close()
    return Site("Site B", f"{SITE}/{kind}/orders", f"{SITE}/{kind}/login", "Your orders", saved)


def test_cookie_conversion():
    cookie = {"name": "a", "value": "1", "domain": "x.com", "path": "/"}
    assert to_playwright_cookies([{**cookie, "expiry": 99}])[0]["expires"] == 99
    assert to_playwright_cookies([cookie])[0]["expires"] == -1


def test_only_this_sites_cookies_are_sent():
    saved = session_with_cookies(
        ("mine", ".shop.com"), ("sub", "www.shop.com"),
        ("other", "bank.com"), ("lookalike", "notshop.com"), ("sibling", "api.shop.com"),
    )
    names = {c["name"] for c in to_flaresolverr_cookies(saved, "https://www.shop.com/orders")}
    assert names == {"mine", "sub"}


CHROME_DID_NOT_START = {
    "status": "error",
    "message": "Error: Error solving the challenge. Message: session not created: cannot connect to chrome",
}
SITE_REFUSED = {"status": "error", "message": "Error: Error solving the challenge. Message: net::ERR_CONNECTION_REFUSED"}
SOLVED = {"status": "ok", "solution": {"url": "http://x/", "response": "<p>Hi</p>", "cookies": [], "userAgent": "A"}}


@contextmanager
def flaresolverr_that_answers(monkeypatch, *answers):
    """Stands in for FlareSolverr, whose Chrome fails to start too rarely to test for real."""
    waiting = list(answers)

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            body = json.dumps(waiting.pop(0)).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(flaresolverr, "ADDRESS", f"http://127.0.0.1:{server.server_port}/v1")
    yield waiting
    server.shutdown()


async def test_tries_again_when_its_chrome_did_not_start(monkeypatch):
    with flaresolverr_that_answers(monkeypatch, CHROME_DID_NOT_START, SOLVED):
        assert (await solve("http://x/")).html == "<p>Hi</p>"


async def test_tries_again_only_once_and_only_for_that(monkeypatch):
    with flaresolverr_that_answers(monkeypatch, CHROME_DID_NOT_START, CHROME_DID_NOT_START, SOLVED) as unused:
        with pytest.raises(SolveFailed):
            await solve("http://x/")
        assert unused == [SOLVED]
    with flaresolverr_that_answers(monkeypatch, SITE_REFUSED, SOLVED) as unused:
        with pytest.raises(SolveFailed):
            await solve("http://x/")
        assert unused == [SOLVED]


async def test_our_browser_is_challenged(browser, user_agent, site):
    assert (await probe(browser, public_site("/challenge/orders")))["direct"] == "challenged"


async def test_clearance_moves_to_our_browser(browser, user_agent, site):
    assert (await probe(browser, public_site("/challenge/orders")))["handoff"] == "ok"


async def test_clearance_and_login_work_together(browser, user_agent, site):
    result = await probe(browser, await signed_in_site(browser, user_agent, "guarded"))
    assert result == {"direct": "challenged", "handoff": "ok", "flaresolverr_page": "ok"}


async def test_unreachable_page_is_an_error(browser, user_agent, site):
    result = await probe(browser, public_site("http://testsite:8999/"))
    assert set(result.values()) == {"error"}


async def test_probing_does_not_sign_you_out(browser, user_agent, site):
    # Every visit to this kind of site replaces the cookie, FlareSolverr's visits included.
    renewing = await signed_in_site(browser, user_agent, "renewing")
    result = await probe(browser, renewing)
    assert set(result.values()) == {"ok"}
    again = await check(browser, renewing.session, renewing.url, renewing.login_url, "Your orders")
    assert again.state == PageState.SIGNED_IN


async def test_watching_reuses_clearance_and_does_not_name_the_site(browser, user_agent, site, tmp_path):
    await watch([public_site("/challenge/orders")], interval_seconds=0, rounds=2, results=tmp_path)
    text = (tmp_path / "Site A.jsonl").read_text()
    lines = [json.loads(line) for line in text.splitlines()]
    assert [(line["way"], line["outcome"]) for line in lines] == [
        ("direct", "challenged"), ("handoff", "ok"),  # first round
        ("direct", "ok"),  # second round: the clearance still works
    ]
    assert all(set(line) == {"time", "label", "way", "outcome"} for line in lines)
    assert "testsite" not in text
