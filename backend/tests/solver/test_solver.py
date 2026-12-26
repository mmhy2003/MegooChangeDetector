"""With the real FlareSolverr."""

import html
import json
import re

import aiohttp
import pytest

from app.cloudflare.solver import IDENTITY, NotSolved, Solver
from app.config import get_settings
from tests.solver.gate import SAYS_NO_MORE, Gate


@pytest.fixture
def solver():
    return Solver(get_settings().solver_address)


@pytest.fixture
def gate(site):
    return Gate(site.client)


async def test_passes_the_pretend_challenge(solver, gate):
    await gate.shows("<p>14 January</p>")
    await gate.mode("passes")
    solved = await solver.solve(gate.url, [{"name": "sid", "value": "secret-session"}])
    assert "14 January" in solved.html
    assert solved.url == gate.url
    assert {"cf_clearance", "__cf_bm", "sid"} <= {cookie["name"] for cookie in solved.cookies}


async def test_our_claim_is_what_its_browser_says(solver):
    """After updating FlareSolverr, change IDENTITY to what this says."""
    page = (await solver.solve("https://testsite:8443/whoami")).html
    said = {
        id: json.loads(html.unescape(re.search(f'<pre id="{id}">(.*?)</pre>', page)[1]))
        for id in ("headers", "script")
    }
    assert said["headers"]["user-agent"] == said["script"]["agent"] == IDENTITY.user_agent
    assert [tuple(brand) for brand in said["script"]["brands"]] == list(IDENTITY.brands)
    assert said["script"]["more"] == SAYS_NO_MORE


async def test_what_never_opens(solver, gate, monkeypatch):
    monkeypatch.setattr("app.cloudflare.solver.LONGEST", 8)
    await gate.mode("never")
    with pytest.raises(NotSolved) as caught:
        await solver.solve(gate.url, [{"name": "sid", "value": "secret-session"}])
    assert caught.value.reason == "blocked"


@pytest.mark.parametrize("port", [9999, 9])  # 9: its browser refuses, and shows an error page of its own
async def test_an_address_that_does_not_answer(solver, port):
    with pytest.raises(NotSolved) as caught:
        await solver.solve(f"http://testsite:{port}/?token=secret-address")
    assert caught.value.reason == "failed"


async def test_a_page_cannot_give_it_commands(site, gate):
    """It reaches the API, which has no password. But pages can't send JSON to other addresses."""
    command = json.dumps({"cmd": "request.get", "url": gate.url})
    ways = [{"mode": "no-cors"}, {"headers": {"Content-Type": "text/plain"}}]
    ways.append({"headers": {"Content-Type": "application/json"}})
    await gate.mode("off")
    await site.shows(f"""<script>
      for (const host of ['127.0.0.1', 'localhost', 'flaresolverr'])
        for (const way of {json.dumps(ways)}) {{
          const body = JSON.stringify({command});
          fetch(`http://${{host}}:8191/v1`, {{method: 'POST', body, ...way}}).catch(() => 0);
        }}
    </script>""")
    body = {"cmd": "request.get", "url": site.url, "waitInSeconds": 8, "maxTimeout": 30_000}
    address = f"{get_settings().solver_address}/v1"
    async with aiohttp.ClientSession() as http, http.post(address, json=body) as answer:
        assert (await answer.json())["status"] == "ok"
    assert (await gate.seen())["visits"] == 0
