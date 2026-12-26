"""A pretend api.telegram.org, for one bot."""

import asyncio
import time

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

TOKEN = "123456:only-for-tests-abcdefghijklmnopqrs"  # noqa: S105
USERNAME = "megoo_test_bot"
PATIENCE = 1  # seconds. The real one waits as long as it's asked to


class TelegramControl(BaseModel):
    updates: list[dict] = []  # what people wrote or tapped, without update_id
    method: str = ""  # its next answer is `error`
    error: dict = {}  # such as {"error_code": 403, "description": "Forbidden"}


def add_telegram(app: FastAPI) -> None:
    @app.post("/telegram/bot{token}/{method}")
    async def call(token: str, method: str, request: Request):
        chat = app.state.store.telegram
        fields = await request.json()
        if method != "getUpdates":
            chat.calls.append({"method": method, **fields})
        if token != TOKEN:
            return _error({"error_code": 401, "description": "Unauthorized"})
        if error := chat.errors.pop(method, None):
            return _error(error)
        if method == "getMe":
            return _ok({"id": 1, "is_bot": True, "first_name": "Megoo", "username": USERNAME})
        if method == "getUpdates":
            return _ok(await _updates(chat, fields.get("offset", 0)))
        return _ok({"message_id": len(chat.calls)} if method == "sendMessage" else True)

    @app.post("/control/telegram", status_code=204)
    def control(control: TelegramControl):
        chat = app.state.store.telegram
        for update in control.updates:
            chat.updates.append({"update_id": 1 + len(chat.updates), **update})
        if control.method:
            chat.errors[control.method] = control.error

    @app.get("/control/telegram")
    def calls() -> list[dict]:
        return app.state.store.telegram.calls


async def _updates(chat, offset: int) -> list[dict]:
    until = time.monotonic() + PATIENCE
    while True:
        new = [update for update in chat.updates if update["update_id"] >= offset]
        if new or time.monotonic() > until:
            return new
        await asyncio.sleep(0.05)


def _ok(result) -> JSONResponse:
    return JSONResponse({"ok": True, "result": result})


def _error(error: dict) -> JSONResponse:
    return JSONResponse({"ok": False, **error}, error["error_code"])
