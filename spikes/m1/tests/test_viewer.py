import asyncio
import socket
import stat

import httpx2
import pytest
import uvicorn

from conftest import SITE
from sessions import SavedSession
from viewer import create_viewer

TOKEN = "right"
PORT = 8020


async def until(condition, timeout=10):
    """Wait for an async condition to return something truthy, and return it."""
    deadline = asyncio.get_running_loop().time() + timeout
    while asyncio.get_running_loop().time() < deadline:
        if value := await condition():
            return value
        await asyncio.sleep(0.05)
    raise AssertionError("timed out waiting")


@pytest.fixture
async def viewer(browser, user_agent, site, tmp_path):
    """Start a login browser and return its address, as the remote browser sees it."""
    running = []

    def start(path, save_to=tmp_path / "unused.json", token=TOKEN, **options):
        app = create_viewer(browser, user_agent, SITE + path, "Your orders", save_to, TOKEN, **options)
        config = uvicorn.Config(app, "0.0.0.0", PORT, log_level="warning", timeout_graceful_shutdown=1)
        server = uvicorn.Server(config)
        running.append((server, asyncio.create_task(server.serve())))
        start.login_browser = app.state.login_browser
        return f"http://{socket.gethostbyname(socket.gethostname())}:{PORT}/?token={token}"

    yield start
    for server, task in running:
        server.should_exit = True
        await task


class Phone:
    """A 280 px wide touch screen showing the viewer. Touches land on the picture."""

    def __init__(self, page, viewer):
        self.page = page
        self.viewer = viewer

    @property
    def remote(self):
        return self.viewer.login_browser.page

    async def open(self, url):
        async def loaded():
            try:
                return await self.page.goto(url)
            except Exception:
                return None  # the server is still starting

        await until(loaded)
        await self.wait_for_picture()

    async def wait_for_picture(self):
        await self.page.wait_for_function("document.getElementById('picture').naturalWidth > 0")

    async def tap(self, selector):
        box = await self.remote.locator(selector).bounding_box()
        picture = await self.page.locator("#picture").bounding_box()
        scale = picture["width"] / self.remote.viewport_size["width"]
        await self.page.touchscreen.tap(
            picture["x"] + (box["x"] + box["width"] / 2) * scale,
            picture["y"] + (box["y"] + box["height"] / 2) * scale,
        )

    async def type(self, text):
        async def focused():
            return await self.remote.evaluate("document.activeElement.matches('input')")

        async def arrived():
            return (await self.remote.evaluate("document.activeElement.value")).endswith(text)

        await until(focused)
        await self.page.keyboard.type(text)
        await until(arrived)

    async def choose(self, label):
        await self.page.locator("#options").get_by_text(label).tap()

    async def save(self):
        await self.page.get_by_text("Save session").tap()

    async def message(self):
        async def finished():
            text = await self.page.locator("#message").inner_text()
            return "" if text.endswith("…") else text

        return await until(finished, timeout=20)

    async def wait_for_remote(self, path):
        async def there():
            return self.remote and self.remote.url == SITE + path

        await until(there)
        await self.remote.wait_for_load_state()

    async def reload(self):
        await self.page.reload()
        await self.wait_for_picture()

    async def resize(self, width, height):
        await self.page.set_viewport_size({"width": width, "height": height})

    async def remote_width(self):
        async def settled():
            width = await self.remote.evaluate("innerWidth")
            return width if width == self.page.viewport_size["width"] else None

        return await until(settled)

    async def remote_value(self, selector):
        return await self.remote.locator(selector).input_value()


@pytest.fixture
async def phone(browser, viewer):
    context = await browser.new_context(viewport={"width": 280, "height": 653}, has_touch=True)
    yield Phone(await context.new_page(), viewer)
    await context.close()


async def fill_in_and_log_in(phone):
    await phone.tap("[name=username]")
    await phone.type("demo")
    await phone.tap("[name=password]")
    await phone.type("correct horse")
    await phone.tap("text=Log in")


async def test_sign_in_and_save_at_280px(viewer, phone, tmp_path):
    saved_file = tmp_path / "s.json"
    await phone.open(viewer("/cookie/login", save_to=saved_file))
    await fill_in_and_log_in(phone)
    await phone.wait_for_remote("/cookie/orders")
    await phone.save()
    assert await phone.message() == "Session saved"
    assert SavedSession.from_json(saved_file.read_text()).storage_state["cookies"]
    assert stat.S_IMODE(saved_file.stat().st_mode) == 0o600


async def test_dropdown_and_popup(viewer, phone):
    await phone.open(viewer("/tricky/login"))
    await phone.tap("[name=region]")
    await phone.choose("Europe")
    await phone.tap("text=Continue")
    await phone.wait_for_remote("/tricky/popup")
    await fill_in_and_log_in(phone)
    await phone.wait_for_remote("/tricky/orders")


async def test_saving_while_signed_out_is_refused(viewer, phone, tmp_path):
    saved_file = tmp_path / "s.json"
    await phone.open(viewer("/cookie/login", save_to=saved_file))
    await phone.save()
    assert await phone.message() == "You're not signed in yet"
    assert not saved_file.exists()


async def test_reconnecting_keeps_the_page(viewer, phone):
    await phone.open(viewer("/cookie/login"))
    await phone.tap("[name=username]")
    await phone.type("demo")
    await phone.reload()
    assert await phone.remote_value("[name=username]") == "demo"

    async def address():
        return await phone.page.locator("#address").inner_text()

    assert await until(address) == f"{SITE}/cookie/login"


async def test_password_is_typed_into_a_password_field(viewer, phone):
    # Otherwise the phone's keyboard may learn the password and suggest it later.
    await phone.open(viewer("/cookie/login"))
    for field, kind in [("password", "password"), ("username", "text")]:
        await phone.tap(f"[name={field}]")

        async def matches():
            return await phone.page.locator("#typing").get_attribute("type") == kind

        await until(matches)
        await phone.type("abc")


async def test_unfolding_keeps_what_was_typed(viewer, phone):
    await phone.open(viewer("/cookie/login"))
    await phone.tap("[name=username]")
    await phone.type("demo")
    await phone.resize(720, 800)
    assert await phone.remote_width() == 720
    assert await phone.remote_value("[name=username]") == "demo"


async def test_viewer_fits_280px(viewer, phone):
    await phone.open(viewer("/cookie/login"))
    assert await phone.page.evaluate("document.documentElement.scrollWidth") == 280


async def test_wrong_token_is_refused(viewer):
    url = viewer("/cookie/login", token="wrong")
    async with httpx2.AsyncClient() as client:

        async def answered():
            try:
                return await client.get(url)
            except httpx2.TransportError:
                return None

        assert (await until(answered)).status_code == 403


async def test_backspace_corrects_typing(viewer, phone):
    await phone.open(viewer("/cookie/login"))
    await phone.tap("[name=username]")
    await phone.type("demoo")
    await phone.page.keyboard.press("Backspace")

    async def corrected():
        return await phone.remote_value("[name=username]") == "demo"

    await until(corrected)


async def test_closes_when_left_alone(viewer, phone):
    await phone.open(viewer("/cookie/login", idle_seconds=1))
    assert await phone.message() == "Closed because nothing happened for a while. Reload to start again."
    assert phone.remote is None


async def test_picture_has_enough_pixels_for_a_phone(viewer, phone):
    await phone.open(viewer("/cookie/login"))

    async def sharp():
        return await phone.page.evaluate("picture.naturalWidth") == 560

    await until(sharp)


async def test_address_shows_the_popup_while_it_is_open(viewer, phone):
    async def address():
        return await phone.page.locator("#address").inner_text()

    await phone.open(viewer("/tricky/login"))
    await phone.tap("[name=region]")
    await phone.choose("Europe")
    await phone.tap("text=Continue")
    await phone.wait_for_remote("/tricky/popup")

    async def shows_popup():
        return await address() == f"{SITE}/tricky/popup"

    await until(shows_popup)
    await phone.remote.close()

    async def shows_first_page():
        return await address() == f"{SITE}/tricky/login"

    await until(shows_first_page)
