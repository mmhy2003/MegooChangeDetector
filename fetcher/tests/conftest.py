import base64
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from uuid import uuid4

import aiohttp
import pytest

SITE, OTHER, OWN = "http://testsite:8000", "http://other.testsite:8000", "http://db:8000"


class Server:
    def __init__(self, folder: Path, port: int):
        self.folder, self.address = folder, f"http://127.0.0.1:{port}"
        environment = os.environ | {"PORT": str(port), "LIMIT": "2", "QUIET": "1", "PAUSED": "1"}
        with open(folder / "output", "a") as output:
            command = [sys.executable, "server.py"]
            self.process = subprocess.Popen(command, stdout=output, stderr=output, env=environment)
        for _ in range(100):
            try:
                urllib.request.urlopen(f"{self.address}/health")
                return
            except OSError:
                assert self.process.poll() is None, self.output
                time.sleep(0.1)
        raise AssertionError(self.output)

    @property
    def output(self) -> str:
        return (self.folder / "output").read_text()

    @property
    def most_memory(self) -> int:
        """In MB, since it started."""
        status = Path(f"/proc/{self.process.pid}/status").read_text()
        return int(status.split("VmHWM:")[1].split()[0]) // 1024


@pytest.fixture
def server(tmp_path, worker_id):
    server = Server(tmp_path, 8500 + (0 if worker_id == "master" else int(worker_id.removeprefix("gw"))))
    yield server
    server.process.terminate()
    server.process.wait()


@pytest.fixture
async def http():
    async with aiohttp.ClientSession() as http:
        yield http


@pytest.fixture
def fetch(server, http):
    async def fetch(url, **more):
        question = {"url": url, "method": "GET", "headers": [], "params": [], "body": None} | more
        async with http.post(f"{server.address}/fetch", json=question) as response:
            assert response.status == 200
            answer = await response.json()
        if "body" in answer:
            answer["body"] = base64.b64decode(answer["body"])
        return answer

    return fetch


class Api:
    """One API of a site, with a name of its own."""

    def __init__(self, http, site):
        self.http, self.site, self.name = http, site, uuid4().hex
        self.url = f"{site}/api-of/{self.name}"

    async def answers(self, *steps):
        async with self.http.post(f"{self.site}/control/api", json={"name": self.name, "steps": steps}) as r:
            assert r.status == 204, await r.text()

    async def redirects_to(self, url, status=302):
        await self.answers({"status": status, "text": "", "headers": {"Location": url}})

    async def asked(self):
        async with self.http.get(f"{self.site}/control/api/{self.name}") as r:
            return await r.json()


@pytest.fixture
def api(http):
    return Api(http, SITE)


@pytest.fixture
def make_api(http):
    return lambda site=SITE: Api(http, site)


class Media:
    """One file of a site, with a name of its own."""

    def __init__(self, http, site):
        self.http, self.site, self.name = http, site, uuid4().hex
        self.url = f"{site}/media/{self.name}"

    async def has(self, data=b"", **how):
        how = {name: str(value).lower() if isinstance(value, bool) else str(value) for name, value in how.items()}
        async with self.http.put(f"{self.site}/control/media/{self.name}", params=how, data=data) as r:
            assert r.status == 204, await r.text()

    async def asked(self):
        async with self.http.get(f"{self.site}/control/media/{self.name}") as r:
            return await r.json()


@pytest.fixture
def media(http):
    return Media(http, SITE)


@pytest.fixture
def make_media(http):
    return lambda site=SITE: Media(http, site)
