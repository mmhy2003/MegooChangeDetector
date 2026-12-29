"""Pretend pictures, videos and sounds. Tests say what each one is, and see who has asked for it."""

import asyncio
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse

SAMPLE = Path(__file__).with_name("sample.webm")  # 2 seconds
PIECE = 65_536


@dataclass
class Media:
    data: bytes = b""
    type: str | None = None
    status: int = 200
    delay: float = 0
    drip: float = 0  # seconds after each piece
    size: int | None = None  # so many bytes in all. The data is repeated
    jumps: bool = True  # answers a question about a part of it
    stops_after: int | None = None  # sends nothing more after so many bytes, and doesn't end
    headers: dict[str, str] = field(default_factory=dict)
    asked: list[dict] = field(default_factory=list)


def add_media(app: FastAPI) -> None:
    @app.put("/control/media/{name}", status_code=204)
    async def change(
        name: str,
        request: Request,
        type: str | None = None,
        status: int = 200,
        delay: float = 0,
        drip: float = 0,
        size: int | None = None,
        jumps: bool = True,
        stops_after: int | None = None,
        headers: str = "{}",
    ):
        """Without a body, it's a short video."""
        media = app.state.store.media
        data = await request.body() or SAMPLE.read_bytes()
        before = media[name].asked if name in media else []
        more = {"jumps": jumps, "stops_after": stops_after, "headers": json.loads(headers)}
        media[name] = Media(data, type, status, delay, drip, size, **more, asked=before)

    @app.get("/control/media/{name}")
    def asked(name: str) -> list[dict]:
        return app.state.store.media[name].asked if name in app.state.store.media else []

    @app.get("/media/{name}")
    @app.get("/media/{name}/{file}")
    async def media(name: str, request: Request, file: str = ""):
        one = app.state.store.media.get(name)
        if one is None:
            raise HTTPException(404)
        said = {"headers": dict(request.headers), "query": str(request.url.query), "sent": 0, "ended": False}
        one.asked.append(said)
        await asyncio.sleep(one.delay)
        size = len(one.data) if one.size is None else one.size
        start, end, status = 0, size - 1, one.status
        headers = dict(one.headers)
        part = re.fullmatch(r"bytes=(\d+)-(\d*)", request.headers.get("range", ""))
        if one.jumps:
            headers["accept-ranges"] = "bytes"
        if part and one.jumps and status == 200:
            start, end, status = int(part[1]), min(end, int(part[2] or end)), 206
            headers["content-range"] = f"bytes {start}-{end}/{size}"
        headers["content-length"] = str(end - start + 1)
        if one.type:
            headers["content-type"] = one.type
        return StreamingResponse(_send(one, said, start, end + 1), status, headers)


async def _send(media: Media, said: dict, start: int, end: int):
    try:
        while start < end:
            if media.stops_after is not None and said["sent"] >= media.stops_after:
                await asyncio.sleep(3600)
            most = PIECE if media.stops_after is None else min(PIECE, media.stops_after - said["sent"])
            place = start % len(media.data)
            piece = media.data[place : place + min(most, end - start)]
            yield piece
            start += len(piece)
            said["sent"] += len(piece)
            await asyncio.sleep(media.drip)
    finally:
        said["ended"] = True
