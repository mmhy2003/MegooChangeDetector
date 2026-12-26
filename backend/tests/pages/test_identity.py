"""What the app's browser says about itself. Sites compare it, and so does Cloudflare."""

import json
import re
from pathlib import Path

import pytest

import app
from app.pages.identity import Identity, new_context, new_tab

WHOAMI = "https://testsite:8443/whoami"  # over plain http, browsers say less
OLDER = Identity(
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/152.0.0.0 Safari/537.36",
    (("Not?A_Brand", "24.0.0.0"), ("Chromium", "152.0.7977.82")),
)


def short(brands):
    return [(name, version.split(".")[0]) for name, version in brands]


async def everything(page):
    """All that a page can find out, as (where, agent, brands)."""
    found = []
    for number, frame in enumerate(page.frames):
        at = f"{page.url} frame {number}"
        headers = json.loads(await frame.text_content("#headers"))
        brands = re.findall(r'"([^"]*)";v="(\d+)"', headers["sec-ch-ua"])
        found.append((f"{at} headers", headers["user-agent"], sorted(brands)))
        for where in ("script", "worker"):
            await frame.locator(f"#{where}", has_text="agent").wait_for(state="attached")
            said = json.loads(await frame.text_content(f"#{where}"))
            # Ours is empty: that's what Chromium does with --user-agent.
            brands = said["full"] or said["brands"]
            assert sorted(short(brands)) == sorted(map(tuple, said["brands"])), where
            found.append((f"{at} {where}", said["agent"], sorted(map(tuple, brands))))
    return found


@pytest.fixture
def said(chrome):
    async def said(identity=None, popups=False):
        browser = await chrome.browser()
        context = await new_context(browser, identity, popups=popups, ignore_https_errors=True)
        page = await new_tab(context)
        await page.goto(WHOAMI)
        found = await everything(page)
        if popups:
            async with context.expect_page() as opening:
                await page.click("button")
            popup = await opening.value
            await popup.wait_for_load_state()
            found += await everything(popup)
        await context.close()
        return found

    return said


async def test_our_own_is_the_same_everywhere(said, chrome):
    major = (await chrome.browser()).version.split(".")[0]
    found = await said(popups=True)
    assert len(found) == 12  # the page, its two frames and a pop-up, each in three places
    for where, agent, brands in found:
        assert f" Chrome/{major}.0.0.0 " in agent, where
        assert ("Chromium", major) in short(brands), where
        assert "Headless" not in f"{agent}{brands}", where
    assert len({(agent, tuple(short(brands))) for _, agent, brands in found}) == 1


async def test_another_one_is_complete(said):
    for where, agent, brands in await said(OLDER):
        expected = (
            short(OLDER.brands) if "headers" in where else OLDER.brands
        )  # headers only say the major one
        assert (agent, brands) == (OLDER.user_agent, sorted(expected)), where


async def test_what_a_pop_up_sends_is_right_from_the_start(said):
    for where, agent, brands in await said(OLDER, popups=True):
        assert agent == OLDER.user_agent, where
        if "headers" in where:
            assert brands == sorted(short(OLDER.brands)), where


def test_every_context_gets_its_identity():
    """A context made any other way would say something else."""
    folder = Path(app.__path__[0])
    others = [
        f"{path.relative_to(folder)}: {made}"
        for path in folder.rglob("*.py")
        if path.name != "identity.py"
        for made in re.findall(r"\w*(?:browser|context)\.new_(?:context|page)\(", path.read_text())
    ]
    assert others == []
