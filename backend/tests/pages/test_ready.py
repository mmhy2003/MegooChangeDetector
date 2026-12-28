"""Getting a page ready: the API as the screen uses it, the job in the checker, and the real browser."""

import asyncio
import time

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.jobs import queue
from app.jobs.models import Job
from app.logins import service
from app.logins.models import Login
from app.pages.models import Preview
from app.pages.preview import Previews
from app.pages.ready import Ready
from app.pictures import store
from tests.pages.logins import SITE
from tests.pages.test_checks_with_login import push, setup  # noqa: F401
from tests.pages.test_login_browser import until


@pytest.fixture(autouse=True)
def _folder(monkeypatch, tmp_path):
    monkeypatch.setattr(store, "folder", lambda: tmp_path)


@pytest.fixture
def sessions(db):
    return async_sessionmaker(db.bind, expire_on_commit=False)


class Screen:
    """What someone does who gets a page ready."""

    def __init__(self, client, sessions, chrome, clock, jobs):
        self.client, self.sessions, self.chrome, self.clock, self.jobs = client, sessions, chrome, clock, jobs

    async def take(self, kinds):
        async with self.sessions.begin() as db:
            return await queue.take(db, self.clock(), kinds)

    async def load(self, url, **more):
        r = await self.client.post("/api/previews", json={"url": url} | more)
        assert r.status_code == 202, r.text
        self.at = f"/api/previews/{r.json()['id']}"
        await Previews(self.sessions, self.chrome, self.clock).run(await self.take(queue.PAGES))
        assert (await self.now())["state"] == "ready"
        return self

    async def open(self, **limits):
        assert (await self.client.post(f"{self.at}/live")).status_code == 202
        assert (await self.now())["live"] == "opening"
        self.ready = Ready(self.sessions, self.chrome, self.clock, look_every=0.05, **limits)
        self.job = await self.take(queue.READY)
        self.task = asyncio.create_task(self.ready.run(self.job))
        self.jobs.append(self.task)
        return await self.until(lambda now: now["live"] != "opening")

    async def now(self):
        return (await self.client.get(self.at)).json()

    async def until(self, condition, seconds=40):
        async def met():
            now = await self.now()
            return now if condition(now) else None

        return await until(met, seconds)

    async def act(self, do, **more):
        if do == "answer":
            more["number"] = (await self.now())["number"]
        r = await self.client.post(f"{self.at}/actions", json={"do": do} | more)
        assert r.status_code == 202, r.text
        return await self.until(lambda now: not now["busy"])

    async def tap(self, words):
        """On something that the list of the page has, or what can be tapped."""
        now = await self.now()
        for thing in now["tappable"]:
            if thing["words"] == words:
                return await self.act("tap", x=thing["x"], y=thing["y"])
        (x, y, width, height) = next(e["box"] for e in now["elements"][::-1] if e["text"] == words)
        return await self.act("tap", x=x + width / 2, y=y + height / 2)


@pytest.fixture
async def screen(signed_in, sessions, chrome, clock):
    jobs = []
    yield lambda: Screen(signed_in, sessions, chrome, clock, jobs)
    for job in jobs:
        job.cancel()
    await asyncio.gather(*jobs, return_exceptions=True)


def said(now):
    return [step.get("words", "scroll") for step in now["steps"]]


def texts(now):
    return [e["text"] for e in now["elements"]]


POPUP = """<div class="pop" style="position:fixed;inset:0;background:#fff;z-index:9">
  <button onclick="this.closest('.pop').remove()">No thanks</button></div>"""
MORE = """<button onclick="this.insertAdjacentHTML('afterend', '<p>All of it</p>'); this.remove()">More</button>"""
ADVERT = '<div class="ad-slot" style="width:300px;height:100px">Buy shoes</div>'


async def test_close_a_popup_then_show_more_then_hide(screen, site):
    await site.shows(f"<title>Shop</title><main><p>Price</p>{MORE}{ADVERT}</main>{POPUP}")
    screen = await screen().load(site.url)
    first = await screen.open()
    assert (first["live"], first["covered"], first["steps"], first["note"]) == ("open", True, [], None)
    now = await screen.tap("No thanks")
    assert (said(now), now["steps"][0]["needed"], now["covered"]) == (["No thanks"], False, False)
    assert now["picture_id"] != first["picture_id"]
    now = await screen.tap("More")
    assert (said(now), now["steps"][1]["needed"]) == (["No thanks", "More"], True)
    assert "All of it" in texts(now)
    now = await screen.act("hide", selector="div.ad-slot")
    assert (now["steps"][2]["do"], now["steps"][2]["classes"]) == ("hide", ["ad-slot"])
    assert "Buy shoes" not in texts(now)
    now = await screen.act("scroll")
    assert now["steps"][3] == {"do": "scroll"}
    # What was written down does the same on a fresh page.
    again = await screen.load(site.url, steps=now["steps"])
    assert ("All of it" in texts(await again.now()), "Buy shoes" in texts(await again.now())) == (True, False)


async def test_a_bar_in_a_web_component(screen, site):
    """Neither the text of the page nor its list says that it's gone."""
    bar = '<div style="position:fixed;bottom:0;width:100%;height:90px"><button>Accept</button></div>'
    script = f"""const bar = document.querySelector('x-bar'), root = bar.attachShadow({{mode: 'open'}});
      root.innerHTML = '{bar}'; root.querySelector('button').onclick = () => bar.remove()"""
    await site.shows(f"<main><p>Price</p></main><x-bar></x-bar><script>{script}</script>")
    screen = await screen().load(site.url)
    await screen.open()
    now = await screen.tap("Accept")
    assert (said(now), now["note"], now["steps"][0]["needed"]) == (["Accept"], None, False)


async def test_removing_a_step_does_the_others_again(screen, site):
    await site.shows(f"<main><p>Price</p>{MORE}{ADVERT}</main>{POPUP}")
    screen = await screen().load(site.url)
    await screen.open()
    await screen.tap("No thanks")
    await screen.act("hide", selector="div.ad-slot")
    await screen.tap("More")
    now = await screen.act("remove", index=1)
    assert said(now) == ["No thanks", "More"]
    assert {"Buy shoes", "All of it"} <= set(texts(now))


async def test_whether_it_has_to_be_there_can_be_changed(screen, site, signed_in):
    await site.shows(f"<main>{MORE}</main>")
    screen = await screen().load(site.url)
    await screen.open()
    await screen.tap("More")
    assert (await signed_in.patch(f"{screen.at}/steps/0", json={"needed": False})).status_code == 204
    await screen.act("scroll")
    assert (await screen.now())["steps"][0]["needed"] is False
    assert (await signed_in.patch(f"{screen.at}/steps/1", json={"needed": False})).status_code == 404


async def test_what_can_not_be_a_step(screen, site):
    fields = "<input style='width:300px;height:40px'><p style='height:300px'>Text</p>"
    await site.shows(f'<body style="margin:0">{fields}')
    screen = await screen().load(site.url)
    await screen.open()
    assert (await screen.act("tap", x=20, y=20))["note"] == "Typing isn't possible here yet."
    now = await screen.act("tap", x=20, y=200)
    assert now["note"] == "Nothing happened, so this isn't a step."
    assert now["steps"] == []
    assert (await screen.act("tap", x=20, y=700))["note"] == "There's nothing to tap."
    assert (await screen.act("hide", selector="#gone"))["note"] == "That isn't there any more."


async def test_a_risky_tap_asks_first(screen, site):
    order = f"""<button onclick="{site.tapped()}; this.outerHTML = '<p>Ordered</p>'">Order now</button>"""
    await site.shows(f"<main>{order}</main>")
    screen = await screen().load(site.url)
    await screen.open()
    now = await screen.tap("Order now")
    assert now["question"] == {"about": "risky", "words": "Order now", "url": ""}
    assert (await site.count(), now["steps"]) == (0, [])
    now = await screen.act("answer", yes=False)
    assert (await site.count(), now["steps"], now["question"]) == (0, [], None)
    await screen.tap("Order now")
    now = await screen.act("answer", yes=True)
    assert (await site.count(), said(now), now["steps"][0]["careful"]) == (1, ["Order now"], True)
    assert "Ordered" in texts(now)


@pytest.mark.parametrize("window", [False, True])
@pytest.mark.parametrize("yes", [False, True])
async def test_a_tap_that_leads_to_another_page(screen, site, window, yes):
    await site.shows("<p>The other page</p>", name=f"{site.name}-2")
    other = f"{SITE}/page/{site.name}-2"
    target = ' target="_blank"' if window else ""
    await site.shows(f'<main><p>First</p><a href="{other}"{target}>Details</a></main>')
    screen = await screen().load(site.url)
    await screen.open()
    now = await screen.tap("Details")
    assert (now["question"]["about"], now["question"]["url"], now["steps"]) == ("other_page", other, [])
    now = await screen.act("answer", yes=yes)
    assert now["question"] is None
    if yes:
        assert (now["url"], now["steps"], "The other page" in texts(now)) == (other, [], True)
    else:
        assert (now["url"], said(now)) == (site.url, [] if window else ["Details"])
        assert ("The other page" in texts(now)) is not window


async def test_a_tap_that_leads_to_a_slow_page(screen, site):
    await site.shows("<p>The other page</p>", name=f"{site.name}-2", delay=4)
    await site.shows(f'<main><p>First</p><a href="/page/{site.name}-2">Details</a></main>')
    screen = await screen().load(site.url)
    await screen.open()
    now = await screen.tap("Details")
    assert (now["note"], now["question"]["about"]) == (None, "other_page")
    assert "The other page" in texts(now)


async def test_a_window_without_an_address(screen, site):
    html = """<main><button onclick="window.open('about:blank'); this.after('Opened')">Go</button></main>"""
    await site.shows(html)
    screen = await screen().load(site.url)
    await screen.open()
    now = await screen.tap("Go")
    assert (now["question"], now["note"]) == (None, "That address can't be watched.")


async def test_a_page_with_odd_names(screen, site):
    await site.shows(
        f'<main><div id="{"x" * 600}" class="{" ".join("c" * n for n in range(5, 40))}">Advert</div></main>'
    )
    screen = await screen().load(site.url)
    await screen.open()
    (advert,) = [e for e in (await screen.now())["elements"] if e["text"] == "Advert" and e["tag"] == "div"]
    now = await screen.act("hide", selector=advert["selector"])
    assert now["live"] == "open"
    assert (await screen.act("scroll"))["steps"][-1] == {"do": "scroll"}


async def test_an_answer_belongs_to_a_question(screen, site, signed_in):
    """Another window can still show an older one."""
    await site.shows("<main><button>Order now</button><button>Delete</button></main>")
    screen = await screen().load(site.url)
    await screen.open()
    first = await screen.tap("Order now")
    second = await screen.tap("Delete")
    assert second["question"]["words"] == "Delete"
    old = {"do": "answer", "yes": True, "number": first["number"]}
    r = await signed_in.post(f"{screen.at}/actions", json=old)
    assert (r.status_code, r.json()["detail"]["code"]) == (409, "changed")


async def test_a_link_within_the_page_is_an_ordinary_step(screen, site):
    onclick = "document.body.append('Opened')"
    await site.shows(f'<main><a href="#more" onclick="{onclick}">Tab</a></main>')
    screen = await screen().load(site.url)
    await screen.open()
    now = await screen.tap("Tab")
    assert (now["question"], said(now)) == (None, ["Tab"])


NOWHERE = {"do": "hide", "selector": "#no", "tag": "b", "id": "no", "classes": [], "words": ""}


async def test_twenty_steps_are_enough(screen, site, sessions):
    await site.shows(f"<main><p>x</p>{MORE}</main>")
    screen = await screen().load(site.url, steps=[NOWHERE] * 20)
    async with sessions.begin() as db:
        assert len((await db.scalar(select(Preview))).steps) == 20
    await screen.open()
    assert (await screen.tap("More"))["note"].startswith("That's as many steps")


async def test_one_action_at_a_time(screen, site, signed_in):
    await site.shows(f"<main>{MORE}</main>")
    screen = await screen().load(site.url)
    r = await signed_in.post(f"{screen.at}/actions", json={"do": "scroll"})
    assert (r.status_code, r.json()["detail"]["code"]) == (409, "closed")
    await screen.open()
    answers = [await signed_in.post(f"{screen.at}/actions", json={"do": "scroll"}) for _ in range(2)]
    assert [r.status_code for r in answers] == [202, 409]
    assert answers[1].json()["detail"]["code"] == "busy"
    assert (await signed_in.patch(f"{screen.at}/steps/0", json={"needed": True})).status_code == 409
    for body in ({"do": "tap"}, {"do": "hide"}, {"do": "type"}, {"do": "tap", "x": -1, "y": 0}):
        assert (await signed_in.post(f"{screen.at}/actions", json=body)).status_code == 422


# The end


async def test_it_closes_when_nobody_wants_it_any_more(screen, site, signed_in, db):
    await site.shows("<p>x</p>")
    screen = await screen().load(site.url)
    await screen.open()
    page = screen.ready.page
    assert (await signed_in.delete(f"{screen.at}/live")).status_code == 204
    await asyncio.wait_for(screen.task, 5)
    assert page.is_closed()
    now = await screen.now()
    assert (now["live"], now["note"], now["state"]) == (None, None, "ready")
    assert (await db.scalars(select(Job))).all() == []


async def test_it_closes_after_a_while(screen, site):
    await site.shows(f"<main>{MORE}</main>")
    screen = await screen().load(site.url)
    await screen.open(idle=2)
    await asyncio.sleep(1)
    await screen.tap("More")  # which starts the time over
    await asyncio.sleep(1)
    assert (await screen.now())["live"] == "open"
    now = await screen.until(lambda now: now["live"] is None)
    assert (now["note"], said(now)) == ("The page was closed after 5 minutes.", ["More"])
    now = await screen.open()  # and goes on where it was
    assert (now["note"], said(now), "All of it" in texts(now)) == (None, ["More"], True)


async def test_another_one_is_opened(screen, site):
    await site.shows("<p>x</p>")
    one, two = screen(), screen()
    await one.load(site.url)
    await two.load(site.url)
    await one.open()
    await two.open()
    await asyncio.wait_for(one.task, 5)
    now = await one.now()
    assert (now["live"], now["note"]) == (None, "This page was opened somewhere else.")
    assert (await two.now())["live"] == "open"


async def test_coming_back_to_it(screen, site, signed_in):
    await site.shows(f"<main>{MORE}</main>")
    screen = await screen().load(site.url)
    await screen.open()
    assert (await signed_in.post(f"{screen.at}/live")).status_code == 202
    assert (await screen.now())["live"] == "open"
    assert said(await screen.tap("More")) == ["More"]


async def test_the_checker_dies(screen, site, sessions, clock):
    await site.shows("<p>x</p>")
    screen = await screen().load(site.url)
    await screen.open()
    screen.task.cancel()
    await asyncio.gather(screen.task, return_exceptions=True)
    clock.advance(minutes=3)
    assert (await screen.client.post(f"{screen.at}/live")).status_code == 202  # the user starts again at once
    assert (await screen.now())["live"] == "opening"
    assert (await screen.open())["live"] == "open"
    screen.task.cancel()
    await asyncio.gather(screen.task, return_exceptions=True)
    clock.advance(minutes=3)
    job = await screen.take(queue.READY)  # or they don't, and another checker finds the job
    await Ready(sessions, screen.chrome, clock).run(job)
    now = await screen.now()
    assert (now["live"], now["note"]) == (None, "The page was closed, because the app was restarted.")


async def test_the_browser_stops(screen, site):
    await site.shows("<p>x</p>")
    screen = await screen().load(site.url)
    await screen.open()
    await screen.ready.page.context.close()
    now = await screen.until(lambda now: now["live"] is None)
    assert now["note"] == "The app's browser stopped."


async def test_a_page_that_never_finishes_loading_after_a_tap(screen, site):
    slow = f"{SITE}/page/{site.name}-slow"
    await site.shows("x", name=f"{site.name}-slow", delay=20)
    script = f"document.body.append('Opened'); setInterval(() => fetch('{slow}'), 100)"
    await site.shows(f'<main><button onclick="{script}">Go</button></main>')
    screen = await screen().load(site.url)
    await screen.open()
    assert said(await screen.tap("Go")) == ["Go"]


async def test_a_page_that_is_never_quiet_does_not_slow_down_every_tap(screen, site):
    """Adverts and counters ask for something all the time."""
    noise = "<script>setInterval(() => fetch('/count/noise'), 100)</script>"
    await site.shows(f"<main><p>x</p>{MORE}{ADVERT}</main>{noise}")
    screen = await screen().load(site.url)
    await screen.open()
    start = time.monotonic()
    await screen.tap("More")
    await screen.act("hide", selector="div.ad-slot")
    assert time.monotonic() - start < 14


async def test_what_comes_a_little_later_is_shown_too(screen, site):
    later = "setTimeout(() => document.querySelector('main').append('Late news'), 4500)"
    await site.shows(f'<main><p id="p">x</p><button onclick="p.textContent = 1; {later}">Go</button></main>')
    screen = await screen().load(site.url)
    await screen.open()
    first = await screen.tap("Go")
    assert not any("Late news" in text for text in texts(first))
    assert (await screen.client.patch(f"{screen.at}/steps/0", json={"needed": False})).status_code == 204
    now = await screen.until(lambda now: any("Late news" in text for text in texts(now)))
    assert (said(now), now["steps"][0]["needed"], now["live"]) == (["Go"], False, "open")


async def test_what_only_scrolling_loads_is_not_there_before_that_step(screen, site):
    """Taking a picture scrolls as well, but a check doesn't."""
    more = "if (n < 2) { n++; box.insertAdjacentHTML('beforeend', `<p style=height:900px>part ${n}</p>`) }"
    script = f"<script>let n = 0; onscroll = () => {{ {more} }}</script>"
    button = "<button onclick=\"this.outerHTML = '<p>Opened</p>'\">Open</button>"
    await site.shows(f'<main id="box">{button}<p style="height:1500px">start</p></main>{script}')
    screen = await screen().load(site.url)
    assert "part 1" not in texts(await screen.open())
    now = await screen.tap("Open")
    assert "Opened" in texts(now) and "part 1" not in texts(now)
    now = await screen.act("scroll")
    assert {"part 1", "part 2"} <= set(texts(now))


async def test_a_popup_that_loads_the_page_again(screen, site):
    """Many cookie bars do that. The page is another one afterwards, at the same address."""
    accept = "document.cookie = 'ok=1'; location.reload()"
    bar = f'<div class="bar" style="position:fixed;bottom:0"><button onclick="{accept}">Accept</button></div>'
    script = "<script>if (document.cookie.includes('ok')) document.querySelector('.bar').remove()</script>"
    await site.shows(f"<main><p>Price</p>{MORE}</main>{bar}{script}")
    screen = await screen().load(site.url)
    await screen.open()
    now = await screen.tap("Accept")
    assert (said(now), now["question"], now["note"]) == (["Accept"], None, None)
    now = await screen.tap("More")
    assert "All of it" in texts(now)
    again = await screen.load(site.url, steps=now["steps"])
    assert "All of it" in texts(await again.now())


async def test_nothing_that_was_tapped_is_in_a_log(screen, site, caplog):
    caplog.set_level("DEBUG")
    await site.shows(f"<main>{MORE.replace('More', 'Private words')}</main>")
    screen = await screen().load(site.url)
    await screen.open()
    assert said(await screen.tap("Private words")) == ["Private words"]
    ours = [record.getMessage() for record in caplog.records if record.name in ("checker", "uvicorn.error")]
    assert not any("Private words" in message for message in ours)


async def test_strangers_can_not_use_it(screen, site, other_client):
    await site.shows("<p>x</p>")
    screen = await screen().load(site.url)
    for method, end in (("POST", "live"), ("DELETE", "live"), ("POST", "actions"), ("PATCH", "steps/0")):
        r = await other_client.request(method, f"{screen.at}/{end}", json={"do": "scroll", "needed": True})
        assert r.status_code == 401, end


# With a login


@pytest.mark.parametrize("kind", ["cookie", "renewing"])
async def test_with_a_login(screen, setup, sessions, kind):  # noqa: F811
    watching = await setup(kind)
    await watching.check()
    screen = await screen().load(watching.person.url, login_id=watching.login)
    await screen.open()
    waiting = await watching.take()
    assert waiting is None  # its checks wait, or two visits would use up each other's session
    now = await screen.tap("14 January")
    assert now["note"].startswith("Nothing happened")
    assert (await screen.act("scroll"))["steps"] == [{"do": "scroll"}]
    await screen.act("remove", index=0)
    await screen.client.delete(f"{screen.at}/live")
    await asyncio.wait_for(screen.task, 10)
    assert await watching.still_works()
    watch = await watching.check()
    assert (watch["problem"], watch["areas"][0]["text"]) == (None, "14 January")


async def test_closing_it_in_the_middle_of_an_action(screen, setup):  # noqa: F811
    """The login's checks go on only when the page is really closed, and with what the site has renewed."""
    watching = await setup("renewing")
    await watching.check()
    screen = await screen().load(watching.person.url, login_id=watching.login)
    await screen.open()
    await screen.act("scroll")
    await screen.client.post(f"{screen.at}/actions", json={"do": "remove", "index": 0})
    await asyncio.sleep(0.3)
    assert (await screen.client.delete(f"{screen.at}/live")).status_code == 204
    assert await watching.take() is None
    await asyncio.wait_for(screen.task, 60)
    assert (await screen.now())["live"] is None
    assert await watching.still_works()
    assert (await watching.check())["problem"] is None


async def test_signed_out_meanwhile(screen, setup):  # noqa: F811
    watching = await setup("cookie")
    await watching.check()
    screen = await screen().load(watching.person.url, login_id=watching.login)
    await watching.person.change(expire=True)
    now = await screen.open()
    assert (now["live"], now["note"]) == (
        None,
        "Signed you out. Sign in again, and then load the page once more.",
    )
    assert await watching.state() == "signed_out"
    r = await screen.client.post(f"{screen.at}/live")
    assert (r.status_code, r.json()["detail"]["code"]) == (409, "sign_in_first")


async def test_a_login_whose_session_can_not_be_read(screen, setup, sessions):  # noqa: F811
    watching = await setup("cookie")
    await watching.check()
    screen = await screen().load(watching.person.url, login_id=watching.login)
    async with sessions.begin() as db:
        await db.execute(update(Login).values(session=b"broken"))
        assert service
    assert (await screen.open())["live"] is None


async def test_what_moves_on_an_open_page(screen, site, monkeypatch):
    slides = """<div class="show" style="width:600px;height:200px">Offers</div><p>Still</p><button>Nothing</button>
      <script>let i = 0; setInterval(() => document.querySelector(".show").style.background = `hsl(${i++ * 47} 90% 50%)`, 400)</script>"""
    await site.shows(slides)
    page = await screen().load(site.url)
    monkeypatch.setattr("app.pages.preview.MOVES_AFTER", (0.5, 1.5))
    now = await page.open()
    now = await page.until(lambda now: now["moving"])
    assert len(now["moving"]) == 1
    shown = next(e["selector"] for e in now["elements"] if e["text"] == "Offers")
    now = await page.act("hide", selector=shown)
    assert now["moving"] == []
    await asyncio.sleep(4)
    assert (await page.now())["moving"] == []
