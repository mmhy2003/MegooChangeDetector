import asyncio
from io import BytesIO

import pytest
from PIL import Image
from playwright.async_api import Page
from playwright.async_api import TimeoutError as PlaywrightTimeout
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.jobs import queue
from app.jobs.queue import PAGES
from app.pages import preview as preview_module
from app.pages.preview import Previews
from app.pictures import store


@pytest.fixture
def finish(monkeypatch, tmp_path, db, chrome, clock):
    """Does what the checker does with the job of a preview."""
    monkeypatch.setattr(store, "folder", lambda: tmp_path)
    sessions = async_sessionmaker(db.bind, expire_on_commit=False)

    async def finish():
        async with sessions.begin() as session:
            job = await queue.take(session, clock(), PAGES)
        await Previews(sessions, chrome, clock).run(job)

    return finish


async def ask(client, url):
    r = await client.post("/api/previews", json={"url": url})
    assert r.status_code == 202
    return f"/api/previews/{r.json()['id']}"


async def test_preview(signed_in, site, finish):
    await site.shows('<title>Order 4821</title><p id="date">14 January</p>')
    address = await ask(signed_in, site.url)
    assert (await signed_in.get(address)).json()["state"] == "working"
    await finish()
    preview = (await signed_in.get(address)).json()
    assert (preview["state"], preview["title"], preview["shortened"]) == ("ready", "Order 4821", False)
    (element,) = [e for e in preview["elements"] if e["text"] == "14 January" and e["selector"] == "#date"]
    assert len(element["box"]) == 4
    picture = await signed_in.get(f"/api/pictures/{preview['picture_id']}")
    assert picture.headers["content-type"] == "image/jpeg"
    assert preview["width"] == 1280


async def test_a_page_that_is_data(signed_in, site, finish):
    await site.shows("<p>Hello")
    page = await ask(signed_in, site.url)
    await finish()
    assert (await signed_in.get(page)).json()["is_data"] is False
    data = await ask(signed_in, "http://testsite:8000/control/state")
    await finish()
    assert (await signed_in.get(data)).json()["is_data"] is True


async def test_preview_says_what_is_left_out(signed_in, site, finish):
    await site.shows("<p>" + "word " * 50_000)  # long text, and tall
    address = await ask(signed_in, site.url)
    await finish()
    preview = (await signed_in.get(address)).json()
    assert (preview["shortened"], preview["text_shortened"]) == (True, True)


async def test_preview_of_a_page_that_fails_says_why(signed_in, site, finish):
    await site.shows("", status=404)
    address = await ask(signed_in, site.url)
    await finish()
    preview = (await signed_in.get(address)).json()
    assert (preview["state"], preview["problem"]["title"]) == ("failed", "The page is gone")


async def test_preview_of_an_unusable_address(signed_in):
    r = await signed_in.post("/api/previews", json={"url": "file:///etc/passwd"})
    assert r.json()["detail"]["code"] == "unusable_address"


async def picture_of(client, preview):
    answer = await client.get(f"/api/pictures/{preview['picture_id']}")
    return Image.open(BytesIO(answer.content)).convert("RGB")


async def test_a_tall_page_keeps_its_layout(signed_in, site, finish):
    lines = "<p>line</p>" * 400
    await site.shows(
        f'<body style="margin:0"><div id="hero" style="height:100vh;background:#00f"></div>{lines}'
    )
    address = await ask(signed_in, site.url)
    await finish()
    preview = (await signed_in.get(address)).json()
    assert (preview["width"], preview["height"], preview["shortened"]) == (1280, 10_000, True)
    image = await picture_of(signed_in, preview)
    assert image.size == (1280, 10_000)
    assert image.getpixel((600, 790))[2] > 200
    assert image.getpixel((600, 830))[0] > 200  # white: the banner is as tall as the window, and no taller


async def test_pictures_further_down_are_loaded_and_boxes_fit(signed_in, site, finish):
    # An image without a size pushes everything down once it's there.
    images = "".join(
        f'<img loading="lazy" style="display:block" src="/picture/{n}?size=700" alt="Number {n}">'
        for n in range(13)
    )
    await site.shows(
        f'<body style="margin:0">{images}<p style="height:60px;margin:0;background:#0f0">end</p>'
    )
    address = await ask(signed_in, site.url)
    await finish()
    preview = (await signed_in.get(address)).json()
    image = await picture_of(signed_in, preview)
    assert image.size == (1280, 9160)
    end = next(e for e in preview["elements"] if e["text"] == "end")
    assert end["box"] == [0, 9100, 1280, 60]
    assert image.getpixel((600, 9130))[1] > 200
    assert image.getpixel((300, 8800)) != image.getpixel((900, 8800))  # the last image is there


async def test_what_only_appears_by_scrolling_is_not_offered(signed_in, site, finish):
    # A check doesn't scroll, so it would never find it.
    await site.shows("""<div id="a" style="height:3000px">top</div><script>
      addEventListener('scroll', () => document.body.insertAdjacentHTML('beforeend', '<p>later</p>'), {once: true})
    </script>""")
    address = await ask(signed_in, site.url)
    await finish()
    texts = [e["text"] for e in (await signed_in.get(address)).json()["elements"]]
    assert texts == ["top"]


async def test_if_the_tall_picture_fails_there_is_a_shorter_one(signed_in, site, finish, monkeypatch):
    await site.shows('<body style="margin:0"><div style="height:9000px">x</div>')
    take = Page.screenshot

    async def screenshot(self, **options):
        if options.get("full_page"):
            raise PlaywrightTimeout("Timeout")
        return await take(self, **options)

    monkeypatch.setattr(Page, "screenshot", screenshot)
    address = await ask(signed_in, site.url)
    await finish()
    preview = (await signed_in.get(address)).json()
    assert (preview["state"], preview["height"], preview["shortened"]) == ("ready", 4000, True)


def step(words, **more):
    return {"do": "tap", "path": [{"selector": "#n"}], "tag": "button", "words": words, "label": ""} | more


POPUP = """<div class="pop" style="position:fixed;inset:0;background:#fff">
  <button onclick="this.closest('.pop').remove()">Later</button></div>"""


async def test_a_page_after_its_steps(signed_in, site, finish):
    await site.shows(f"<main><p>14 January</p><a href='#x'>Home</a></main>{POPUP}")
    found = []
    for steps in ([], [step("Later")], [step("Never")]):
        r = await signed_in.post("/api/previews", json={"url": site.url, "steps": steps})
        await finish()
        preview = (await signed_in.get(f"/api/previews/{r.json()['id']}")).json()
        assert preview["state"] == "ready"
        assert [s["words"] for s in preview["steps"]] == [s["words"] for s in steps]
        texts = [e["text"] for e in preview["elements"]]
        things = [thing["words"] for thing in preview["tappable"]]
        found.append((preview["covered"], preview["step_problem"], "Later" in texts, things))
    assert found == [
        (True, None, True, ["Later"]),
        (False, None, False, ["Home"]),
        (True, "Never", True, ["Later"]),
    ]


# What moves by itself

SHOW = """<body style="margin:0"><h1 style="margin:0;height:100px">Shop</h1>
  <div id="show" style="width:600px;height:200px">Offers</div><div style="height:3000px;background:#def">Still</div>
  <script>let i = 0; setInterval(() => show.style.background = `hsl(${i++ * 47} 90% 50%)`, 400)</script>"""


async def test_what_moves_on_a_page(signed_in, site, finish, monkeypatch):
    monkeypatch.setattr("app.pages.preview.MOVES_AFTER", (1, 3))
    await site.shows(SHOW)
    address = await ask(signed_in, site.url)
    job = asyncio.create_task(finish())
    while (preview := (await signed_in.get(address)).json())["state"] == "working":
        await asyncio.sleep(0.1)
    assert (preview["state"], preview["moving"], job.done()) == ("ready", [], False)  # nobody waits for it
    await job
    ((x, y, width, height),) = (await signed_in.get(address)).json()["moving"]
    assert (x, width) == (0, 600) and 96 <= y <= 104 and 192 <= height <= 208


async def test_what_moves_is_left_out_if_the_page_is_opened_meanwhile(signed_in, site, finish, monkeypatch):
    monkeypatch.setattr("app.pages.preview.MOVES_AFTER", (1, 3))
    await site.shows(SHOW)
    address = await ask(signed_in, site.url)
    job = asyncio.create_task(finish())
    while (await signed_in.get(address)).json()["state"] == "working":
        await asyncio.sleep(0.1)
    assert (await signed_in.post(f"{address}/live")).status_code == 202
    await job
    now = (await signed_in.get(address)).json()
    assert (now["moving"], now["live"], now["state"]) == ([], "opening", "ready")


async def test_a_page_that_closes_while_it_is_watched_for_moving(signed_in, site, finish, monkeypatch):
    monkeypatch.setattr("app.pages.preview.MOVES_AFTER", (0.5, 1))

    async def fails(*args, **options):
        raise PlaywrightTimeout("too slow")

    await site.shows("<p>Still</p>")
    address = await ask(signed_in, site.url)
    real = preview_module.photograph
    calls = []

    async def once(*args, **options):
        calls.append(1)
        return await (real if len(calls) == 1 else fails)(*args, **options)

    monkeypatch.setattr(preview_module, "photograph", once)
    await finish()
    now = (await signed_in.get(address)).json()
    assert (now["state"], now["moving"]) == ("ready", [])
