"""Fetches from APIs, for the checker. It keeps nothing, and has nothing worth stealing.

It's on a network of its own, because the user chooses the address, and any site can redirect to another one.
Its errors can contain addresses and keys, so they never leave this file.
"""

import asyncio
import base64
import json
import os
import ssl
import time
from dataclasses import dataclass, field, replace
from ipaddress import IPv4Address, IPv6Address, ip_address
from typing import Any

import aiohttp
from aiohttp import web
from aiohttp.abc import AbstractResolver
from yarl import URL

LIMIT = float(os.environ.get("LIMIT", 30))  # seconds, with all redirects
LARGEST = 2_000_000  # bytes, unpacked
MOST_REDIRECTS = 5
LARGEST_QUESTION = 1_000_000  # bytes
# The names by which the app's containers find each other. In Coolify's normal mode they're all on this network.
OWN_NAMES = ("ai", "api", "browser", "caddy", "checker", "db", "fetcher", "flaresolverr", "frontend")
LOOK_AGAIN_AFTER = 30  # seconds. The containers can get other addresses
USUAL = {"Accept": "application/json", "User-Agent": "Change Detector", "Accept-Encoding": "gzip, deflate"}
# Where some rented servers keep their own secrets. For most of them that's link-local.
METADATA = {IPv4Address("100.100.100.200"), IPv4Address("192.0.0.192"), IPv6Address("fd00:ec2::254")}
NAT64 = IPv6Address("64:ff9b::")

type Address = IPv4Address | IPv6Address


@dataclass(frozen=True)
class Question:
    url: str = field(repr=False)
    method: str
    headers: list[list[str]] = field(repr=False)
    params: list[list[str]] = field(repr=False)
    body: str | None = field(repr=False)

    @property
    def secrets(self) -> set[str]:
        return {value for _, value in (*self.headers, *self.params)}


class Failed(Exception):
    def __init__(self, code: str, detail: str = ""):
        super().__init__(code)
        self.code, self.detail = code, detail


class Forbidden(OSError):
    """An OSError, so that aiohttp passes it on as a failed connection."""


# What may be reached


def _plain(address: str) -> Address:
    """The IPv4 address, if that's what an IPv6 address leads to."""
    ip = ip_address(address.split("%")[0])
    if isinstance(ip, IPv6Address):
        if ip.ipv4_mapped:
            return ip.ipv4_mapped
        if int(ip) >> 32 == int(NAT64) >> 32:
            return IPv4Address(int(ip) & 0xFFFFFFFF)
    return ip


def is_forbidden(address: str, own: frozenset[Address] = frozenset()) -> bool:
    """Addresses in the home network are fine."""
    ip = _plain(address)
    nobody = ip.is_loopback or ip.is_link_local or ip.is_unspecified or ip.is_multicast
    return nobody or ip == IPv4Address("255.255.255.255") or ip in METADATA or ip in own


async def look_up(host: str) -> list[str]:
    found = await asyncio.get_running_loop().getaddrinfo(host, None, type=1)
    return list(dict.fromkeys(str(address[0]) for *_, address in found))


class Resolver(AbstractResolver):
    """Gives aiohttp only addresses that may be reached. It connects to these, and doesn't ask again."""

    def __init__(self, own: frozenset[Address]):
        self._own = own

    async def resolve(self, host: str, port: int = 0, family: int = 0) -> list[dict[str, Any]]:
        found = await look_up(host)
        allowed = [address for address in found if not is_forbidden(address, self._own)]
        if found and not allowed:
            raise Forbidden
        return [
            {"hostname": host, "host": a, "port": port, "family": 10 if ":" in a else 2, "proto": 0, "flags": 0}
            for a in allowed
        ]

    async def close(self) -> None:
        pass


# Where a redirect leads


def _is_same_site(old: URL, new: URL) -> bool:
    if (old.host or "").lower() != (new.host or "").lower():
        return False
    if (old.scheme, old.port) == (new.scheme, new.port):
        return True
    return (old.scheme, old.port, new.scheme, new.port) == ("http", 80, "https", 443)


def _next(question: Question, url: URL, status: int, location: str | None) -> tuple[Question, URL]:
    try:
        new = url.join(URL(location, encoded=True)) if location else None
        usable = new is not None and new.scheme in ("http", "https") and bool(new.host)
    except ValueError:
        usable = False
    if not usable:
        raise Failed("not_accepted", str(status))
    if status in (301, 302, 303) and question.method == "POST":
        rest = [pair for pair in question.headers if pair[0].lower() != "content-type"]
        question = replace(question, method="GET", headers=rest, body=None)
    if not _is_same_site(url, new):
        # The other site gets nothing that was meant for this one, not even if this one put it into the address.
        kept = [(name, value) for name, value in new.query.items() if value not in question.secrets]
        if len(kept) < len(new.query):
            new = new.with_query(kept)
        question = replace(question, headers=[], params=[], body=None)
    return question, new


def _with_params(url: URL, params: list[list[str]]) -> URL:
    """Without touching the rest, which can be signed."""
    there = set(url.query.items())
    more = URL.build(query=[(n, v) for n, v in params if (n, v) not in there]).raw_query_string
    if not more:
        return url
    query = f"{url.raw_query_string}&{more}" if url.raw_query_string else more
    return URL(f"{url.with_query(None).with_fragment(None)}?{query}", encoded=True)


def _headers(question: Question) -> list[tuple[str, str]]:
    usual = USUAL | ({"Content-Type": "application/json"} if question.body is not None else {})
    given = {name.lower() for name, _ in question.headers}
    return [
        *((name, value) for name, value in usual.items() if name.lower() not in given),
        *((name, value) for name, value in question.headers),
    ]


class Helper:
    def __init__(self):
        self._own: frozenset[Address] = frozenset()
        self._looked = -float(LOOK_AGAIN_AFTER)

    def app(self) -> web.Application:
        app = web.Application(client_max_size=LARGEST_QUESTION)
        app.router.add_get("/health", self.health)
        app.router.add_post("/fetch", self.answer)
        return app

    async def health(self, _: web.Request) -> web.Response:
        return web.Response(text="ok")

    async def answer(self, request: web.Request) -> web.Response:
        try:
            question = Question(**json.loads(await request.read()))
        except (ValueError, TypeError):
            return web.json_response({"error": "not a question"}, status=400)
        try:
            return web.json_response(await self.fetch(question))
        except Failed as failed:
            return web.json_response({"error": failed.code, "detail": failed.detail})

    async def fetch(self, question: Question) -> dict[str, Any]:
        """Raises only Failed."""
        try:
            async with asyncio.timeout(LIMIT):
                return await self._fetch(question)
        except Failed:
            raise
        except TimeoutError:
            raise Failed("too_slow") from None
        except (aiohttp.ClientError, OSError, ValueError) as error:
            raise _failed(error) from None
        except Exception as error:
            print("A request failed:", type(error).__name__)  # not its message
            raise Failed("no_answer") from None

    async def _fetch(self, question: Question) -> dict[str, Any]:
        own = await self._own_addresses()
        url = URL(question.url, encoded=True)
        connector = aiohttp.TCPConnector(resolver=Resolver(own), use_dns_cache=False, force_close=True)
        async with aiohttp.ClientSession(
            connector=connector,
            cookie_jar=aiohttp.DummyCookieJar(),
            trust_env=False,
            timeout=aiohttp.ClientTimeout(total=None),
        ) as http:
            for redirects in range(MOST_REDIRECTS + 1):
                _check(url, own)
                body = None if question.body is None else question.body.encode()
                async with http.request(
                    question.method,
                    _with_params(url, question.params),
                    headers=_headers(question),
                    skip_auto_headers=("Content-Type",),
                    data=body,
                    allow_redirects=False,
                ) as response:
                    if response.status not in (301, 302, 303, 307, 308):
                        return await _read(response)
                    if redirects == MOST_REDIRECTS:
                        raise Failed("not_accepted", str(response.status))
                    location = response.headers.get("Location")
                    question, url = _next(question, url, response.status, location)
        raise AssertionError

    async def _own_addresses(self) -> frozenset[Address]:
        if time.monotonic() - self._looked >= LOOK_AGAIN_AFTER:
            names = (*OWN_NAMES, os.uname().nodename)
            found = await asyncio.gather(*map(look_up, names), return_exceptions=True)
            known = [a for addresses in found if isinstance(addresses, list) for a in addresses]
            self._own, self._looked = frozenset(map(_plain, known)), time.monotonic()
        return self._own


def _check(url: URL, own: frozenset[Address]) -> None:
    """For an address without a name, aiohttp doesn't ask the resolver."""
    try:
        forbidden = is_forbidden(url.host or "", own)
    except ValueError:
        return  # it's a name
    if forbidden:
        raise Failed("own_address")


async def _read(response: aiohttp.ClientResponse) -> dict[str, Any]:
    body = bytearray()
    async for chunk in response.content.iter_chunked(65_536):
        body += chunk
        if len(body) > LARGEST:
            raise Failed("too_large")
    return {
        "status": response.status,
        "type": response.content_type,
        "charset": response.charset,
        "challenge": response.headers.get("cf-mitigated") == "challenge",
        "body": base64.b64encode(body).decode(),
    }


def _failed(error: Exception) -> Failed:
    cause: BaseException | None = error
    while cause is not None:
        if isinstance(cause, Forbidden):
            return Failed("own_address")
        if isinstance(cause, ssl.SSLCertVerificationError):
            return Failed("no_answer", "certificate")
        cause = cause.__cause__ or cause.__context__
    return Failed("no_answer")


async def main() -> None:
    runner = web.AppRunner(Helper().app(), access_log=None)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", int(os.environ.get("PORT", 8500))).start()  # noqa: S104
    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(main())
