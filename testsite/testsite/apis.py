"""Pretend APIs, one for each name. Tests say what they answer, and see what they were asked."""

import asyncio
import base64
from dataclasses import dataclass, field
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel


class Step(BaseModel):
    """One answer."""

    json_: Any = None
    text: str | None = None  # instead of JSON
    base64: str | None = None  # the same, for what isn't text
    status: int = 200
    headers: dict[str, str] = {}
    delay: float = 0
    drip: float = 0  # seconds after each character

    model_config = {"validate_by_name": False, "alias_generator": lambda name: name.rstrip("_")}


class ApiControl(BaseModel):
    name: str
    steps: list[Step]  # one after another, and the last one again and again


@dataclass
class Api:
    steps: list[Step] = field(default_factory=list)
    asked: list[dict] = field(default_factory=list)


def add_apis(app: FastAPI) -> None:
    def api(name: str) -> Api:
        return app.state.store.apis.setdefault(name, Api())

    @app.post("/control/api", status_code=204)
    def change_api(change: ApiControl):
        api(change.name).steps = change.steps

    @app.get("/control/api/{name}")
    def asked(name: str) -> list[dict]:
        return api(name).asked

    @app.api_route("/api-of/{name}", methods=["GET", "POST"])
    async def answer(name: str, request: Request):
        one = api(name)
        body = (await request.body()).decode()
        said = {"method": request.method, "headers": dict(request.headers), "body": body}
        one.asked.append(said | {"query": list(request.query_params.multi_items())})
        if not one.steps:
            return JSONResponse({"error": "nothing here"}, 404)
        step = one.steps.pop(0) if len(one.steps) > 1 else one.steps[0]
        await asyncio.sleep(step.delay)
        if step.base64 is not None:
            return Response(base64.b64decode(step.base64), step.status, step.headers)
        if step.text is None:
            return JSONResponse(step.json_, step.status, step.headers)
        kind = {"content-type": "application/json"} | step.headers
        if step.drip:
            return StreamingResponse(_drip(step.text, step.drip), step.status, kind)
        return Response(step.text.encode("utf-8", "surrogatepass"), step.status, kind)


async def _drip(text: str, pause: float):
    for character in text:
        yield character
        await asyncio.sleep(pause)
