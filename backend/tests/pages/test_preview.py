import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.jobs import queue
from app.jobs.queue import PAGES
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
