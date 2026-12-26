"""A pretend push service, like the ones that phones use. It keeps what it gets."""

import base64

from fastapi import FastAPI, Request
from fastapi.responses import Response
from pydantic import BaseModel


class PushAnswer(BaseModel):
    id: str
    status: int
    retry_after: int | None = None


def add_push(app: FastAPI) -> None:
    @app.post("/push/{id}")
    async def push(id: str, request: Request):
        phone = app.state.store.phone(id)
        phone.messages.append(
            {
                "headers": {name.lower(): value for name, value in request.headers.items()},
                "body": base64.b64encode(await request.body()).decode(),
            }
        )
        wait = {} if phone.retry_after is None else {"Retry-After": str(phone.retry_after)}
        return Response(status_code=phone.status, headers=wait)

    @app.post("/control/push", status_code=204)
    def set_answer(answer: PushAnswer):
        phone = app.state.store.phone(answer.id)
        phone.status, phone.retry_after = answer.status, answer.retry_after

    @app.get("/control/push/{id}")
    def messages(id: str) -> list[dict]:
        return app.state.store.phone(id).messages
