import re
from pathlib import Path

import pytest

from app.checks.decide import TROUBLES
from app.checks.problems import PROBLEMS, explain
from app.cloudflare import ways
from app.fetching import answer, client, request
from app.logins import visits
from app.pages import browser, loading, preview, ready, steps


def test_every_code_has_wording():
    used = set()
    for module in (browser, loading, preview, ready, steps, visits, ways, answer, client, request):
        used |= set(re.findall(r'(?:Page|Api)Error\(\s*"(\w+)"', Path(module.__file__).read_text()))
    used |= {*client.CODES.values(), *(client._code(status) for status in range(300, 600)), "api_cloudflare"}
    used -= {"not_playable"}  # that isn't a watch's problem, see playing.py
    used |= {"api_error", "another_shape"}  # see trouble_with in fetching/answer.py
    assert used | set(TROUBLES) == set(PROBLEMS)


@pytest.mark.parametrize("code", PROBLEMS)
def test_wording(code):
    problem = explain(code, "Delivery date")
    assert problem.title and not problem.title.endswith(".")
    assert problem.advice.endswith(".")
    assert "{" not in problem.title + problem.advice


def test_names_the_missing_area():
    assert explain("area_missing", "Delivery date").title == "Can't find “Delivery date”"


def test_mentions_the_status():
    assert explain("site_error", "503").title == "The site has a problem (503)"
