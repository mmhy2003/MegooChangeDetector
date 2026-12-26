from collections.abc import Sequence
from uuid import UUID

from fastapi import APIRouter, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import Db
from app.logins import service
from app.logins.models import Login
from app.logins.schemas import LoginChange, LoginIn, LoginOut

router = APIRouter()


async def _out(db: AsyncSession, logins: Sequence[Login]) -> list[LoginOut]:
    watches = await service.watches_of(db, logins)
    result = []
    for login in logins:
        fields = {name: getattr(login, name) for name in LoginOut.model_fields if name != "watches"}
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
async def delete(id: UUID, db: Db) -> None:
    await service.delete(db, id)
