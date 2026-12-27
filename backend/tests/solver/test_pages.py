"""Checks and previews with the real FlareSolverr. What can go wrong is in tests/pages/test_cloudflare.py."""

import pytest

from app.cloudflare.models import Clearance
from app.cloudflare.solver import Solver
from app.config import get_settings
from tests.pages.test_cloudflare import _folder, doors, gate, sessions, text, w  # noqa: F401


@pytest.fixture
def solver():
    return Solver(get_settings().solver_address)


@pytest.mark.parametrize(("mode", "way"), [("passes", "cookies"), ("same_browser_only", "page")])
async def test_watching_a_page_behind_the_challenge(w, mode, way):  # noqa: F811
    await w.shows("14 January", mode)
    await w.add()
    watch = await w.check(3)
    assert (text(watch), watch["problem"]) == ("14 January", None)
    assert (await w.rows(Clearance))[0].way == way
    assert (await w.gate.seen())["solved"] == (1 if way == "cookies" else 3)
    await w.shows("2 February")
    assert text(await w.check()) == "2 February"
