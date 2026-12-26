"""Signing in through the app: a screen, the API, the job in the checker, and the real browser."""

import asyncio
import json
from io import BytesIO

import aiohttp
import pytest
from PIL import Image
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.jobs import queue
from app.jobs.models import Job
from app.logins import service
from app.logins.job import SignIns
from app.logins.signed_in import Verdict
from tests.logins.test_bridge import server  # noqa: F401
from tests.pages.logins import PASSWORD, SITE, Person
from tests.pages.test_logins import verdict


async def until(condition, seconds=15):
    async with asyncio.timeout(seconds):
        while not (value := await condition()):
            await asyncio.sleep(0.05)
        return value


class Screen:
    """A phone that shows the login browser."""

    def __init__(self, sign_ins, socket):
        self.sign_ins, self.socket = sign_ins, socket
        self.picture, self.pictures, self.messages = None, 0, []
        self.reading = asyncio.create_task(self._read())

    @property
    def page(self):
        return self.sign_ins.open.page

    async def _read(self):
        async for message in self.socket:
            if message.type == aiohttp.WSMsgType.BINARY:
                self.picture = message.data
                self.pictures += 1
                await self.send(t="seen")
            else:
                self.messages.append(json.loads(message.data))

    async def send(self, **message):
        await self.socket.send_json(message)

    def last(self, kind):
        return next((m for m in reversed(self.messages) if m["t"] == kind), None)

    async def wait_for(self, kind, seconds=60):
        async def there():
            return self.last(kind)

        return await until(there, seconds)

    async def tap(self, selector, frame=None):
        element = (frame or self.page).locator(selector).first
        await element.scroll_into_view_if_needed()
        box = await element.bounding_box()
        self.messages.clear()
        await self.send(t="tap", x=box["x"] + box["width"] / 2, y=box["y"] + box["height"] / 2)

    async def type(self, text):
        assert (await self.wait_for("focus"))["editable"]
        await self.send(t="text", s=text)

    async def at(self, path):
        async def there():
            return self.sign_ins.open and self.page and self.page.url.split("?")[0] == SITE + path

        await until(there)
        await self.page.wait_for_load_state()

    async def fill_in(self, person, frame=None):
        await self.tap("[name=username]", frame)
        await self.type(person.name)
        await self.tap("[name=password]", frame)
        assert (await self.wait_for("focus"))["secret"]
        await self.type(PASSWORD)
        await self.send(t="key", k="Enter")

    async def save(self):
        self.messages.clear()
        await self.send(t="save")

        async def answered():
            return self.last("saved") or self.last("not_saved")

        return await until(answered, 90)


@pytest.fixture
def sessions(db):
    return async_sessionmaker(db.bind, expire_on_commit=False)


@pytest.fixture
async def person(site, chrome):
    return Person(site.client, await chrome.browser(), "cookie")


@pytest.fixture
async def opened(signed_in, server, sessions, chrome, clock):  # noqa: F811
    """Opens the login browser of a new login, the way the app and the checker do."""
    http, running, screens = aiohttp.ClientSession(cookies=dict(signed_in.cookies.items())), [], []

    async def opened(address, size=(280, 560), login=None, **limits):
        if login is None:
            body = {"name": "Shop", "sign_in_url": address}
            login = (await signed_in.post("/api/logins", json=body)).json()
        assert (await signed_in.post(f"/api/logins/{login['id']}/browser", json={})).status_code == 202
        sign_ins = SignIns(sessions, chrome, clock, server, **limits)
        async with sessions.begin() as db:
            job = await queue.take(db, clock(), queue.SIGN_INS)
        running.append(asyncio.create_task(sign_ins.run(job)))

        async def connect(size=size):
            address = f"{server}/api/logins/{login['id']}/browser"
            socket = await http.ws_connect(address, headers={"Origin": server})
            screen = Screen(sign_ins, socket)
            screens.append(screen)
            await screen.send(t="size", w=size[0], h=size[1])

            async def shown():
                return screen.picture

            await until(shown)
            return screen

        screen = await connect()
        screen.login, screen.connect, screen.task = login, connect, running[-1]
        return screen

    yield opened
    for screen in screens:
        screen.reading.cancel()
        await screen.socket.close()
    for task in running:
        task.cancel()
    await asyncio.gather(*running, return_exceptions=True)
    await http.close()


async def works(screen, sessions, chrome, person):
    """Whether the saved session really is one."""
    async with sessions() as db:
        login = await service.get(db, screen.login["id"], session=True)
    assert login.state == "ready"
    session, marks = service.read_session(login), service.read_marks(login)
    person.url = login.test_url
    return (await verdict(await chrome.browser(), session, person, marks))[0] == Verdict.SIGNED_IN


@pytest.mark.parametrize("kind", ["cookie", "renewing", "indexeddb", "session", "same"])
async def test_sign_in_and_save(kind, opened, person, sessions, chrome):
    screen = await opened(f"{SITE}/{kind}/login")
    await screen.fill_in(person)
    await screen.at("/same" if kind == "same" else f"/{kind}/orders")
    await screen.page.get_by_text("Your orders").wait_for()
    assert (await screen.save())["t"] == "saved"
    assert await works(screen, sessions, chrome, person)
    await asyncio.wait_for(screen.task, 10)  # and the browser is closed


async def test_nothing_typed_reaches_a_log(opened, person, caplog):
    caplog.set_level("DEBUG")
    screen = await opened(f"{SITE}/cookie/login")
    await screen.fill_in(person)
    await screen.at("/cookie/orders")
    assert (await screen.save())["t"] == "saved"
    assert PASSWORD not in caplog.text
    assert person.name not in caplog.text  # the site's cookie starts with it as well


async def test_two_steps(opened, person):
    screen = await opened(f"{SITE}/two-step/login")
    await screen.tap("[name=username]")
    await screen.type(person.name)
    await screen.send(t="key", k="Enter")
    await screen.at("/two-step/user")
    await screen.tap("[name=password]")
    await screen.type(PASSWORD)
    await screen.send(t="key", k="Enter")
    await screen.at("/two-step/orders")
    assert (await screen.save())["t"] == "saved"


async def test_a_code_in_boxes_that_react_to_keys(opened, person):
    screen = await opened(f"{SITE}/codes/login")
    await screen.fill_in(person)
    await screen.page.get_by_text("Enter your code").wait_for()
    await screen.tap(".box")
    for digit in "123456":  # a phone's keyboard sends them one by one
        await screen.type(digit)
    await screen.at("/codes/orders")
    assert (await screen.save())["t"] == "saved"


async def test_a_form_and_a_dropdown_in_a_frame(opened, person):
    screen = await opened(f"{SITE}/framed/login")

    async def loaded():
        return len(screen.page.frames) > 1 and await screen.page.frames[1].locator("select").count()

    await until(loaded)
    frame = screen.page.frames[1]
    await screen.tap("select", frame)
    options = (await screen.wait_for("options"))["options"]
    assert [option["label"] for option in options] == ["Choose a region", "Europe"]
    await screen.send(t="select", value="eu")
    await screen.fill_in(person, frame)
    await screen.at("/framed/orders")
    assert (await screen.save())["t"] == "saved"


async def test_a_dropdown_and_a_pop_up(opened, person):
    screen = await opened(f"{SITE}/tricky/login")
    await screen.tap("[name=region]")
    await screen.wait_for("options")
    await screen.send(t="select", value="eu")
    await screen.tap("#continue")
    await screen.at("/tricky/popup")
    assert (await screen.wait_for("page"))["url"] == f"{SITE}/tricky/popup"
    await screen.fill_in(person)
    await screen.at("/tricky/orders")
    await until(lambda: asyncio.sleep(0, (screen.last("page") or {}).get("url") == f"{SITE}/tricky/orders"))
    assert (await screen.save())["t"] == "saved"


async def test_the_picture_has_twice_the_pixels(opened):
    screen = await opened(f"{SITE}/cookie/login")
    assert Image.open(BytesIO(screen.picture)).size == (560, 1120)


async def test_the_page_survives_a_lost_connection_and_unfolding(opened):
    screen = await opened(f"{SITE}/cookie/login")
    await screen.tap("[name=username]")
    await screen.type("half a na")
    await until(lambda: screen.page.evaluate("username.value === 'half a na'"))
    await screen.socket.close()
    again = await screen.connect((720, 800))
    assert (await again.wait_for("page"))["url"] == f"{SITE}/cookie/login"
    await until(lambda: again.page.evaluate("innerWidth === 720"))
    assert await again.page.evaluate("username.value") == "half a na"
    await until(lambda: asyncio.sleep(0, Image.open(BytesIO(again.picture)).size == (1440, 1600)))


async def test_pictures_wait_for_a_slow_phone(opened, site):
    await site.shows("<p id=n></p><script>setInterval(() => n.textContent = Math.random(), 20)</script>")
    screen = await opened(site.url)
    screen.reading.cancel()
    await asyncio.sleep(0.2)
    # Nothing is confirmed from here on, so hardly anything may be on its way.
    waiting = 0
    with pytest.raises(TimeoutError):
        async with asyncio.timeout(1.5):
            while True:
                await screen.socket.receive()
                waiting += 1
    assert waiting <= 3


async def test_questions_of_the_page(opened, site, signed_in):
    await site.shows(
        """<button onclick="this.textContent = confirm('Really?') ? 'yes' : 'no'">Ask</button>"""
    )
    for ok, text in ((True, "yes"), (False, "no")):
        screen = await opened(site.url)
        await screen.tap("button")
        question = await screen.wait_for("question")
        assert (question["text"], question["can_cancel"]) == ("Really?", True)
        await screen.send(t="answer", ok=ok)
        await until(lambda text=text, screen=screen: screen.page.get_by_text(text, exact=True).count())
        await signed_in.delete(f"/api/logins/{screen.login['id']}/browser")
        await asyncio.wait_for(screen.task, 10)


async def test_closes_after_a_while_without_input(opened, sessions):
    screen = await opened(f"{SITE}/cookie/login", idle=1.5)
    assert (await screen.wait_for("closed"))["code"] == "idle"
    await asyncio.wait_for(screen.task, 10)
    async with sessions() as db:
        assert await db.scalar(select(Job.id).where(Job.kind == "sign_in")) is None


async def test_a_page_that_anyone_can_see_is_not_saved(opened, sessions):
    screen = await opened(f"{SITE}/cookie/login")
    answer = await screen.save()
    assert (answer["t"], answer["code"]) == ("not_saved", "not_signed_in")
    async with sessions() as db:
        assert (await service.get(db, screen.login["id"])).state == "new"
    await screen.tap("[name=username]")  # and it goes on
    await screen.type("a")


async def test_a_site_that_ties_the_session_to_the_window(opened, site, person):
    """What makes this page private is only in its memory, so it's lost when it's opened again."""
    private = "document.body.innerHTML = '<p>Hello Sam</p><p>Sign out</p><p>Your orders</p>'"
    await site.shows(f'<p>Welcome</p><button onclick="{private}">Log in</button>')
    screen = await opened(site.url)
    await screen.tap("button")
    await screen.page.get_by_text("Hello Sam").wait_for()
    assert (await screen.save())["code"] == "not_reusable"


async def test_signing_in_again_starts_where_the_old_session_was(opened, person, sessions, chrome, signed_in):
    """With the old test page, wherever the user is when saving."""
    screen = await opened(f"{SITE}/cookie/login")
    await screen.fill_in(person)
    await screen.at("/cookie/orders")
    assert (await screen.save())["t"] == "saved"
    await asyncio.wait_for(screen.task, 10)
    await person.change(expire=True)
    login = (await signed_in.get(f"/api/logins/{screen.login['id']}")).json()
    again = await opened(None, login=login)
    again.login = login
    await again.fill_in(person)
    await again.at("/cookie/orders")
    await again.page.goto(f"{SITE}/whoami")
    assert (await again.save())["t"] == "saved"
    assert await works(again, sessions, chrome, person)


async def test_saving_starts_the_waiting_watches(opened, person, sessions, signed_in):
    screen = await opened(f"{SITE}/cookie/login")
    areas = [{"name": "Date", "selector": "#delivery-date"}]
    body = {"url": person.url, "areas": areas, "login_id": screen.login["id"]}
    watch = (await signed_in.post("/api/watches", json=body)).json()
    assert watch["next_check_at"] is None
    await screen.fill_in(person)
    await screen.at("/cookie/orders")
    assert (await screen.save()) == {"t": "saved", "watches": 1}
    assert (await signed_in.get(f"/api/watches/{watch['id']}")).json()["next_check_at"] is not None


async def test_an_address_that_does_not_load(opened):
    screen = await opened("http://nobody.invalid/login")
    assert (await screen.wait_for("problem"))["title"] == "The site doesn't answer"


async def test_closes_when_its_job_is_gone(opened, sessions):
    """Nobody else can sign in as long as it's open."""
    screen = await opened(f"{SITE}/cookie/login", look_every=0.2)
    async with sessions.begin() as db:
        await db.execute(delete(Job))
    await asyncio.wait_for(screen.task, 10)


async def test_deleting_the_login_closes_it(opened, signed_in):
    screen = await opened(f"{SITE}/cookie/login")
    assert (await signed_in.delete(f"/api/logins/{screen.login['id']}")).status_code == 204
    await asyncio.wait_for(screen.task, 10)


async def test_says_when_the_site_itself_moves_to_a_password_field(opened, person, site):
    """Without a tap, for example after Enter. The phone's keyboard mustn't learn what's typed there."""
    await site.shows("""<input id="name" autofocus><script>
      document.getElementById('name').addEventListener('keydown', (event) => {
        if (event.key !== 'Enter') return;
        setTimeout(() => {
          document.body.innerHTML = '<input id="secret" type="password">';
          secret.focus();
        }, 300);
      });</script>""")
    screen = await opened(site.url)
    await screen.tap("#name")
    focus = await screen.wait_for("focus")
    assert (focus["secret"], focus["tapped"]) == (False, True)
    screen.messages.clear()
    await screen.send(t="key", k="Enter")
    expected = {"t": "focus", "editable": True, "secret": True, "tapped": False}
    await until(lambda: asyncio.sleep(0, screen.last("focus") == expected), 10)


async def test_a_problem_while_saving_is_said(opened, person, monkeypatch):
    screen = await opened(f"{SITE}/cookie/login")
    await screen.fill_in(person)
    await screen.at("/cookie/orders")

    async def fails(_):
        raise RuntimeError("the database is away")

    monkeypatch.setattr(screen.sign_ins.open, "_store", fails)
    assert (await screen.save())["code"] == "unexpected"
    monkeypatch.undo()
    await screen.tap("h1")  # and it goes on
    await screen.wait_for("focus")


async def test_a_job_that_was_interrupted_does_not_open_it_again(opened, sessions, chrome, clock, signed_in):
    """The API and the checker were both restarted."""
    body = {"name": "Shop", "sign_in_url": f"{SITE}/cookie/login"}
    login = (await signed_in.post("/api/logins", json=body)).json()
    await signed_in.post(f"/api/logins/{login['id']}/browser", json={})
    async with sessions.begin() as db:
        await queue.take(db, clock(), queue.SIGN_INS)
    clock.advance(minutes=3)
    async with sessions.begin() as db:
        job = await queue.take(db, clock(), queue.SIGN_INS)
    await SignIns(sessions, chrome, clock, "http://nobody.invalid").run(job)
    async with sessions() as db:
        assert await db.scalar(select(Job.id).where(Job.kind == "sign_in")) is None
