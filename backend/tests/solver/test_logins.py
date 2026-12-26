"""Logins behind the challenge, with the real FlareSolverr."""

import pytest

from app.changes.models import Change
from app.cloudflare.solver import Solver
from app.config import get_settings
from tests.logins.test_bridge import server  # noqa: F401
from tests.pages.test_checks_with_login import push, setup  # noqa: F401
from tests.pages.test_cloudflare import _folder, doors, gate, sessions  # noqa: F401
from tests.pages.test_cloudflare_with_login import behind  # noqa: F401
from tests.pages.test_login_browser import opened, person  # noqa: F401


@pytest.fixture
def solver():
    return Solver(get_settings().solver_address)


@pytest.mark.parametrize("mode", ["passes", "same_browser_only"])
@pytest.mark.parametrize("kind", ["cookie", "renewing"])
async def test_a_page_behind_both(behind, kind, mode):  # noqa: F811
    s = await behind(kind, mode)
    watch = await s.check(3)
    assert (watch["areas"][0]["text"], watch["problem"]) == ("14 January", None)
    assert (await s.state(), await s.rows(Change)) == ("ready", [])
    await s.gate.mode("off")
    assert await s.still_works()


async def test_signing_in(opened, person, gate, doors):  # noqa: F811
    await gate.mode("passes")
    screen = await opened(f"{gate.start}/cookie/login", doors=doors)
    await screen.page.locator("[name=username]").wait_for(timeout=60_000)
    await screen.fill_in(person)
    await screen.at(f"/gate/{gate.name}/cookie/orders")
    assert (await screen.save())["t"] == "saved"
