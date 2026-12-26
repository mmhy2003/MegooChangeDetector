from collections.abc import Sequence
from uuid import UUID

from fastapi import APIRouter, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import Db
from app.errors import AppError
from app.jobs import queue
from app.jobs.models import Job
from app.logins import service
from app.logins.models import Login
from app.logins.schemas import AutomaticIn, BrowserIn, LoginChange, LoginIn, LoginOut

router = APIRouter()


async def _out(db: AsyncSession, logins: Sequence[Login]) -> list[LoginOut]:
    watches = await service.watches_of(db, logins)
    result = []
    for login in logins:
        known = LoginOut.model_fields.keys() - {"watches", "username"}
        fields = {name: getattr(login, name) for name in known} | {"username": service.username(login)}
        named = [{"id": watch.id, "name": watch.name} for watch in watches[login.id]]
        result.append(LoginOut.model_validate(fields | {"watches": named}))
    return result


async def _one(db: AsyncSession, login: Login) -> LoginOut:
    return (await _out(db, [login]))[0]


@router.get("/logins")
async def find(db: Db) -> list[LoginOut]:
    return await _out(db, await service.find(db))


@router.post("/logins", status_code=201)
async def create(body: LoginIn, request: Request, db: Db) -> LoginOut:
    return await _one(db, await service.create(db, body, request.app.state.clock()))


@router.get("/logins/{id}")
async def read(id: UUID, db: Db) -> LoginOut:
    return await _one(db, await service.get(db, id))


@router.patch("/logins/{id}")
async def change(id: UUID, body: LoginChange, db: Db) -> LoginOut:
    return await _one(db, await service.change(db, id, body))


@router.delete("/logins/{id}", status_code=204)
async def delete(id: UUID, request: Request, db: Db) -> None:
    await service.delete(db, id)
    await request.app.state.bridge.close(id)


# Sign in for me


@router.put("/logins/{id}/automatic", status_code=202)
async def turn_on_automatic(id: UUID, body: AutomaticIn, request: Request, db: Db) -> None:
    """Tries it first. The login says how that went."""
    await service.try_automatic(db, id, body.username, body.password, request.app.state.clock())


@router.delete("/logins/{id}/automatic", status_code=204)
async def turn_off_automatic(id: UUID, db: Db) -> None:
    await service.forget_automatic(db, id)


# The login browser. See bridge.py for its WebSockets


@router.post("/logins/{id}/browser", status_code=202)
async def open_browser(id: UUID, body: BrowserIn, request: Request, db: Db) -> None:
    """Asks the checker for one. `instead` closes the one of another login."""
    login, bridge = await service.get(db, id), request.app.state.bridge
    query = select(Login).join(Job, Job.subject == Login.id).where(Job.kind == "sign_in", Login.id != id)
    for other in await db.scalars(query):
        if not body.instead:
            raise AppError(409, "another_open", f"You're still signing in to {other.name}.")
        await queue.remove(db, "sign_in", other.id)
        await bridge.close(other.id)
    if not bridge.is_open(id):  # or else the user has come back to it
        now = request.app.state.clock()
        await queue.put(db, "sign_in", login.id, now, urgent=True, group=login.id)


@router.delete("/logins/{id}/browser", status_code=204)
async def close_browser(id: UUID, request: Request, db: Db) -> None:
    await queue.remove(db, "sign_in", id)
    await request.app.state.bridge.close(id)
