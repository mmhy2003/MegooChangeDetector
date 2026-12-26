import httpx2
import pytest
import pytest_asyncio
from playwright.async_api import async_playwright

from sessions import flaresolverr_identity

SITE = "http://testsite:8000"


@pytest.fixture
async def browser():
    async with async_playwright() as p:
        browser = await p.chromium.connect("ws://browser:3000/")
        yield browser
        await browser.close()


@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def user_agent():
    return await flaresolverr_identity()


@pytest.fixture
async def site():
    async with httpx2.AsyncClient(base_url=SITE) as client:
        await client.post("/control/reset")
        yield client


async def sign_in(page, kind):
    await page.goto(f"{SITE}/{kind}/login")
    await page.fill("[name=username]", "demo")
    await page.fill("[name=password]", "correct horse")
    await page.click("text=Log in")
    await page.wait_for_selector("text=Your orders")
