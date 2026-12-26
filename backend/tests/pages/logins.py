"""Signing in to the test site without the app, for tests of what comes after."""

from uuid import uuid4

from app.logins.sessions import capture, new_page, open_context

SITE = "http://testsite:8000"
PASSWORD = "correct horse"
STORAGE_KINDS = ["cookie", "renewing", "local", "indexeddb", "session", "session-renewing"]


class Person:
    """Someone with an account at the test site. Each test has its own."""

    def __init__(self, client, browser, kind):
        self.client, self.browser, self.kind = client, browser, kind
        self.name = f"demo-{uuid4().hex[:12]}"
        self.sign_in_url = f"{SITE}/{kind}/login"
        self.path = "/same" if kind == "same" else f"/{kind}/orders"
        self.url = SITE + self.path

    async def signs_in(self):
        """Gives back the session."""
        context = await open_context(self.browser, None)
        page = await new_page(context, None)
        await page.goto(self.sign_in_url)
        await page.fill("[name=username]", self.name)
        await page.fill("[name=password]", PASSWORD)
        await page.click("button")
        await page.wait_for_url(self.url)
        await page.get_by_text("Your orders").wait_for()
        session = await capture(context, None)
        await context.close()
        return session

    async def change(self, **what):
        body = {"username": self.name, **what}
        assert (await self.client.post("/control/user", json=body)).status_code == 204

    async def seen_by_site(self):
        return (await self.client.get(f"/control/user/{self.name}")).json()

    async def visits(self, path=None):
        return (await self.seen_by_site())["visits"].get(path or self.path, 0)
