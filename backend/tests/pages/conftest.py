"""These tests use the real browser and the test site. Each has pages of its own, so they run side by side."""

from contextlib import asynccontextmanager
from uuid import uuid4

import httpx2
import pytest

from app.config import get_settings
from app.pages import preview
from app.pages.browser import Chrome
from app.pages.loading import open_page
from app.pages.reading import read

SITE = "http://testsite:8000"


@pytest.fixture(autouse=True)
def _nothing_moves(monkeypatch):
    """Finding out what moves on a page takes seconds. The tests that are about that set it themselves."""
    monkeypatch.setattr(preview, "MOVES_AFTER", ())


@pytest.fixture
async def chrome():
    async with Chrome(get_settings().browser_url) as chrome:
        yield chrome


class Site:
    """One page of the test site."""

    def __init__(self, client):
        self.client = client
        self.name = uuid4().hex
        self.url = f"{SITE}/page/{self.name}"

    async def shows(self, html, name=None, **answer):
        body = {"name": name or self.name, "html": html, **answer}
        assert (await self.client.post("/control/page", json=body)).status_code == 204

    async def has_picture(self, jpeg, name="photo", **how):
        """And gives back its address."""
        own = f"{self.name}-{name}"
        answer = await self.client.put(f"/control/picture/{own}", content=jpeg, params=how)
        assert answer.status_code == 204
        return f"/picture/{own}"

    async def count(self, name="taps"):
        """How often something on the test's pages was tapped, see `tapped`."""
        return (await self.client.get(f"/control/count/{self.name}-{name}")).json()

    def tapped(self, name="taps"):
        """What a page does to have that counted."""
        return f"navigator.sendBeacon('/count/{self.name}-{name}')"

    async def visits(self, name=None):
        return (await self.client.get(f"/control/visits/{name or self.name}")).json()


@pytest.fixture
async def site():
    async with httpx2.AsyncClient(base_url=SITE) as client:
        yield Site(client)


@pytest.fixture
def opened(chrome, site):
    """Opens the test's page."""

    @asynccontextmanager
    async def opened(url=None, *, quickly=False, limit=45):
        async with open_page(await chrome.browser(), url or site.url, quickly, limit) as page:
            yield page

    return opened


@pytest.fixture
def load(opened, site):
    """Shows some HTML, opens it and reads parts of it."""

    async def load(html, *selectors, quickly=False, picture=False, **answer):
        await site.shows(html, **answer)
        async with opened(quickly=quickly) as page:
            return await read(page, list(selectors) or [None], picture=picture, wait=not quickly)

    return load
