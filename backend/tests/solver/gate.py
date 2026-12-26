"""A page of the test site behind its pretend Cloudflare."""

from uuid import uuid4

SITE = "http://testsite:8000"
# What both our browser and FlareSolverr's say when a script asks for more. Chromium leaves it empty when it
# has been told its user agent.
SAYS_NO_MORE = {
    "architecture": "",
    "bitness": "",
    "formFactors": [],
    "fullVersionList": [],
    "mobile": False,
    "model": "",
    "platform": "Linux",
    "platformVersion": "",
    "uaFullVersion": "",
    "wow64": False,
}


class Gate:
    def __init__(self, client):
        self.client = client
        self.name = uuid4().hex
        self.start = f"{SITE}/gate/{self.name}"
        self.url = f"{self.start}/page/{self.name}"

    async def mode(self, mode):
        """Also makes everyone prove it again."""
        body = {"name": self.name, "mode": mode}
        assert (await self.client.post("/control/challenge", json=body)).status_code == 204

    async def shows(self, html):
        body = {"name": self.name, "html": html}
        assert (await self.client.post("/control/page", json=body)).status_code == 204

    async def seen(self):
        return (await self.client.get(f"/control/challenge/{self.name}")).json()
