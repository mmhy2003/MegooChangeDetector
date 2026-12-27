"""The examples with which a real model can be tried out. Here with a pretend one."""

import re

import pytest

from app.ai.examples import CASES, PAGES, as_elements, try_all
from tests.ai.conftest import failed, judged


@pytest.fixture
async def model(add_model):
    return await add_model(name="Luna")


@pytest.fixture
def knows(container):
    """AI gets everything right, apart from the cases with these names."""

    def knows(*unknown):
        def answer(request):
            text = request.json["user"]
            for page in PAGES:
                if "[1] " in text and f"when: {page.wish}\n" in text and has_all(text, page):
                    parts = [int(re.search(rf"\[(\d+)\] [^\n]*{re.escape(r)}", text)[1]) for r in page.right]
                    areas = [{"part": n, "name": "x", "may_disappear": False} for n in parts]
                    return {"answer": {"areas": areas}, "tokens_in": 1, "tokens_out": 1}
            asked = [c for c in CASES if f"when: {c.wish}\n" in text and shows(text, c)]
            case = max(asked, key=lambda c: len(changed_lines(c)))  # some are a part of others
            right = case.matters != (case.name in unknown)
            return judged("yes" if right else "no")

        container.answers[:] = [answer]

    return knows


def has_all(text, page):
    return all(part[2][:30] in text for part in page.parts if part[1] == "h1")


def changed_lines(case):
    before, after = case.before.split("\n"), case.after.split("\n")
    removed = [f"- {line}" for line in before if line not in after]
    return [
        line for line in removed + [f"+ {line}" for line in after if line not in before] if line.strip("+- ")
    ]


def shows(text, case):
    """Whether the question is about this case."""
    return all(line in text for line in changed_lines(case))


async def test_a_good_model(model, knows, asker, capsys):
    knows()
    assert await try_all(asker, model) == 0
    printed = capsys.readouterr().out
    assert "Missed: 0. Too many alerts: 0. Wrong parts of pages: 0. Failed: 0." in printed


async def test_a_model_that_misses_something(model, knows, asker, capsys):
    knows("below the limit", "a clock ticks")
    assert await try_all(asker, model) == 1
    printed = capsys.readouterr().out
    assert "MISSED    below the limit" in printed and "too many  a clock ticks" in printed


async def test_a_model_that_does_not_answer(model, says, asker, capsys):
    says(failed("refused_key"))
    assert await try_all(asker, model) == len(CASES) + len(PAGES)
    assert f"Failed: {len(CASES) + len(PAGES)}." in capsys.readouterr().out


def test_the_examples_cover_what_can_go_wrong():
    assert len(CASES) == 20 and len(PAGES) == 6
    assert {case.matters for case in CASES} == {True, False}
    for page in PAGES:
        texts = [e["text"] for e in as_elements(page)]
        assert all(right in texts for right in page.right)
