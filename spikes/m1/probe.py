"""Try each way of loading the sites in sites.local.json, and record what works.

python probe.py once
python probe.py watch --minutes 30 --hours 24
"""

import argparse
import asyncio
import json
import re
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from html import unescape
from pathlib import Path
from typing import Literal

from playwright.async_api import Browser, async_playwright

from flaresolverr import (
    CHALLENGE_TITLE, SolveFailed, add_clearance, add_cookies, solve, to_flaresolverr_cookies,
)
from sessions import PageState, SavedSession, check, flaresolverr_identity
from viewer import write_private

Outcome = Literal["ok", "challenged", "signed_out", "error"]
OUTCOMES: dict[PageState, Outcome] = {
    PageState.SIGNED_IN: "ok",
    PageState.SIGNED_OUT: "signed_out",
    PageState.CHALLENGED: "challenged",
    PageState.ERROR: "error",
}


@dataclass
class Site:
    label: str
    url: str
    login_url: str | None
    expected_text: str
    session: SavedSession | None = None  # kept up to date, because sites renew their cookies
    session_file: Path | None = None

    def renew(self, session: SavedSession):
        self.session = session
        if self.session_file:
            write_private(self.session_file, session)


async def direct(browser: Browser, site: Site) -> Outcome:
    """Our browser, with the saved session."""
    result = await check(browser, site.session, site.url, site.login_url, site.expected_text)
    if result.state == PageState.SIGNED_IN:
        site.renew(result.session)
    if result.state == PageState.SIGNED_OUT and not site.login_url:
        return "error"  # nothing to sign in to, so the site is refusing us
    return OUTCOMES[result.state]


async def handoff(browser: Browser, site: Site) -> Outcome:
    """FlareSolverr passes the challenge, then our browser uses its clearance."""
    try:
        solved = await solve(site.url)
    except SolveFailed as failure:
        return "challenged" if failure.blocked else "error"
    site.session = add_clearance(site.session, solved.cookies)
    return await direct(browser, site)


async def flaresolverr_page(browser: Browser, site: Site) -> Outcome:
    """FlareSolverr loads the page itself, with the login's cookies."""
    try:
        solved = await solve(site.url, to_flaresolverr_cookies(site.session, site.url))
    except SolveFailed as failure:
        return "challenged" if failure.blocked else "error"
    title = re.search(r"<title>(.*?)</title>", solved.html, re.DOTALL | re.IGNORECASE)
    if title and unescape(title[1]).strip() == CHALLENGE_TITLE:
        return "challenged"
    if site.expected_text in unescape(solved.html):
        site.renew(add_cookies(site.session, solved.cookies))
        return "ok"
    if site.login_url and (solved.url.startswith(site.login_url) or 'type="password"' in solved.html):
        return "signed_out"
    return "error"


async def prepare(site: Site):
    if site.session is None:
        site.session = SavedSession({"cookies": [], "origins": []}, {}, await flaresolverr_identity())


async def probe(browser: Browser, site: Site) -> dict[str, Outcome]:
    await prepare(site)
    # One at a time: each way may renew the session that the next one needs.
    return {way.__name__: await way(browser, site) for way in (direct, handoff, flaresolverr_page)}


async def watch(sites: list[Site], interval_seconds: float, rounds: int, results: Path):
    """Keep checking the way the real app would, to see how long sessions and clearance last."""
    results.mkdir(parents=True, exist_ok=True)
    for number in range(rounds):
        if number:
            await asyncio.sleep(interval_seconds)
        async with connected() as browser:
            for site in sites:
                await prepare(site)
                for way in (direct, handoff):
                    outcome = await way(browser, site)
                    line = {"time": datetime.now(UTC).isoformat(timespec="seconds"),
                            "label": site.label, "way": way.__name__, "outcome": outcome}
                    with (results / f"{site.label}.jsonl").open("a") as file:
                        file.write(json.dumps(line) + "\n")
                    if outcome != "challenged":
                        break


@asynccontextmanager
async def connected():
    async with async_playwright() as p:
        browser = await p.chromium.connect("ws://browser:3000/")
        try:
            yield browser
        finally:
            await browser.close()


def load_sites(path: Path) -> list[Site]:
    sites = []
    for entry in json.loads(path.read_text()):
        file = Path(entry["session"]) if entry["session"] else None
        session = SavedSession.from_json(file.read_text()) if file else None
        sites.append(Site(entry["label"], entry["url"], entry["login_url"], entry["expected_text"], session, file))
    return sites


async def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--sites", type=Path, default=Path("sites.local.json"))
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("once")
    watching = commands.add_parser("watch")
    watching.add_argument("--minutes", type=float, default=30)
    watching.add_argument("--hours", type=float, default=24)
    args = parser.parse_args()
    sites = load_sites(args.sites)
    if args.command == "watch":
        rounds = int(args.hours * 60 / args.minutes) + 1
        await watch(sites, args.minutes * 60, rounds, Path("results"))
        return
    async with connected() as browser:
        print(f"Our Chromium: {browser.version}\nFlareSolverr: {await flaresolverr_identity()}\n")
        print(f"{'site':<12}{'direct':<14}{'handoff':<14}flaresolverr_page")
        for site in sites:
            outcomes = await probe(browser, site)
            print(f"{site.label:<12}{outcomes['direct']:<14}{outcomes['handoff']:<14}{outcomes['flaresolverr_page']}")


if __name__ == "__main__":
    asyncio.run(main())
