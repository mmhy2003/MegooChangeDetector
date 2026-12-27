import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from uuid import uuid4

import aiohttp
import pytest

SITE = "http://testsite:8000"
SCHEMA = {
    "type": "object",
    "properties": {"alert": {"type": "boolean"}, "why": {"type": "string", "enum": ["a", "b"]}},
    "required": ["alert", "why"],
    "additionalProperties": False,
}
GOOD = {"alert": True, "why": "a"}
ADDRESSES = {"openai": "/ai/v1", "anthropic": "/ai", "gemini": "/ai", "mistral": "/ai/v1", "openrouter": "/ai/v1"}
ADDRESSES |= {"ollama": "/ollama", "other": "/ai/v1"}

# Runs the server and writes down every address it looks up or connects to.
SPY = """
import runpy, sys
seen = open(sys.argv[1], "a", buffering=1)
def spy(event, args):
    if event == "socket.getaddrinfo":
        print(args[0], file=seen)
sys.addaudithook(spy)
runpy.run_path("server.py", run_name="__main__")
"""


class Server:
    def __init__(self, folder: Path, port: int):
        self.folder, self.address = folder, f"http://127.0.0.1:{port}"
        environment = os.environ | {"PORT": str(port), "STUCK_AFTER": "2"}
        spy = [sys.executable, "-c", SPY, str(folder / "looked_up")]
        with open(folder / "output", "a") as output:
            self.process = subprocess.Popen(spy, stdout=output, stderr=output, env=environment)
        for _ in range(200):
            try:
                urllib.request.urlopen(f"{self.address}/health")
                return
            except OSError:
                assert self.process.poll() is None, self.output
                time.sleep(0.1)
        raise AssertionError(self.output)

    def stop(self) -> None:
        self.process.terminate()
        self.process.wait()

    @property
    def output(self) -> str:
        return (self.folder / "output").read_text()

    @property
    def looked_up(self) -> set[str]:
        return set((self.folder / "looked_up").read_text().split())


def _port(worker_id: str) -> int:
    return 8400 + (0 if worker_id == "master" else int(worker_id.removeprefix("gw")))


@pytest.fixture(scope="session")
def shared_server(tmp_path_factory, worker_id):
    """Loading LiteLLM takes long, so the tests of one worker share a server."""
    server = Server(tmp_path_factory.mktemp("server"), _port(worker_id))
    yield server
    server.stop()


@pytest.fixture
def server(shared_server):
    return shared_server


@pytest.fixture
def server_to_break(tmp_path, worker_id):
    server = Server(tmp_path, _port(worker_id) + 100)
    yield server
    server.stop()


@pytest.fixture
async def http():
    async with aiohttp.ClientSession() as http:
        yield http


@pytest.fixture
def ask(server, http):
    async def ask(provider="other", key=None, at=server, **more):
        question = {
            "provider": provider,
            "model": key if provider == "ollama" else "gpt-of-the-day",
            "key": None if provider == "ollama" else key,
            "address": SITE + ADDRESSES[provider],
            "system": "The rules",
            "user": "TEXT-OF-THE-PAGE",
            "schema": SCHEMA,
            "seconds": 20,
            "longest_answer": 500,
        }
        async with http.post(f"{at.address}/ask", json=question | more) as response:
            assert response.status == 200
            return await response.json()

    return ask


@pytest.fixture
def pretend(http):
    """Tells the pretend model what to do, and gives back its key."""

    async def pretend(*steps, **more):
        key = f"sk-SECRET-{uuid4().hex}"
        control = {"key": key, "steps": [_step(step) for step in steps]}
        async with http.post(f"{SITE}/control/ai", json=control | more) as response:
            assert response.status == 204
        return key

    return pretend


def _step(step: dict) -> dict:
    """An answer alone will do."""
    return step if step.keys() & {"status", "text", "answer"} else {"answer": step}


@pytest.fixture
def asked(http):
    async def asked(key):
        async with http.get(f"{SITE}/control/ai/{key}") as response:
            return await response.json()

    return asked
