from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import BaseModel, StringConstraints
from sqlalchemy import select

from app.account.routes import CurrentAccount, CurrentSignIn
from app.alerts import push
from app.alerts.models import ChannelProblem, PushDevice
from app.db import Db

router = APIRouter()


class ChannelOut(BaseModel):
    ready: bool  # set up
    on: bool  # in Settings. A watch can differ
    problem: str | None


class ChannelsOut(BaseModel):
    push: ChannelOut
    telegram: ChannelOut


@router.get("/alerts/channels")
async def channels(request: Request, account: CurrentAccount, db: Db) -> ChannelsOut:
    problems = {p.channel: p.problem for p in await db.scalars(select(ChannelProblem))}

    async def channel(name: str) -> ChannelOut:
        known = request.app.state.channels.get(name)
        ready = known is not None and await known.is_ready(db)
        return ChannelOut(ready=ready, on=getattr(account, f"{name}_on"), problem=problems.get(name))

    return ChannelsOut(push=await channel("push"), telegram=await channel("telegram"))


# App push


class PushKey(BaseModel):
    key: str


class DeviceIn(BaseModel):
    endpoint: Annotated[str, StringConstraints(max_length=2000)]
    p256dh: Annotated[str, StringConstraints(max_length=200)]
    auth: Annotated[str, StringConstraints(max_length=100)]
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]


class DeviceOut(BaseModel):
    id: UUID
    name: str
    created_at: datetime
    last_sent_at: datetime | None
    this_one: bool


@router.get("/push/key")
async def push_key(db: Db) -> PushKey:
    return PushKey(key=(await push.get_keys(db)).public)


@router.get("/push/devices")
async def devices(sign_in: CurrentSignIn, db: Db) -> list[DeviceOut]:
    return [
        DeviceOut(
            id=d.id,
            name=d.name,
            created_at=d.created_at,
            last_sent_at=d.last_sent_at,
            this_one=d.sign_in == sign_in.token_hash,
        )
        for d in await db.scalars(select(PushDevice).order_by(PushDevice.created_at))
    ]


@router.post("/push/devices", status_code=201)
async def add_device(body: DeviceIn, request: Request, sign_in: CurrentSignIn, db: Db) -> None:
    push.check_device(body.endpoint, body.p256dh, body.auth)
    await push.add_device(db, request.app.state.clock(), sign_in.token_hash, **body.model_dump())


@router.post("/push/devices/{id}/test", status_code=204)
async def test_device(id: UUID, request: Request) -> None:
    await request.app.state.channels["push"].send_test(id)


@router.delete("/push/devices/{id}", status_code=204)
async def remove_device(id: UUID, db: Db) -> None:
    await push.remove_device(db, id)
