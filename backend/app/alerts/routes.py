from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import BaseModel, StringConstraints
from sqlalchemy import select

from app.account.routes import CurrentAccount, CurrentSignIn
from app.alerts import push, telegram
from app.alerts.models import ChannelProblem, PushDevice
from app.db import Db
from app.watches.models import Watch

router = APIRouter()


class ChannelOut(BaseModel):
    ready: bool  # set up
    on: bool  # in Settings. A watch can differ
    used: bool  # on in Settings, or for a watch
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
        on = getattr(account, f"{name}_on")
        by_a_watch = select(select(Watch).where(getattr(Watch, name), ~Watch.paused).exists())
        used = on or await db.scalar(by_a_watch)
        return ChannelOut(ready=ready, on=on, used=used, problem=problems.get(name))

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
    return PushKey(key=(await push.get_usable_keys(db)).public)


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
async def test_device(id: UUID, request: Request, db: Db) -> None:
    await db.commit()  # others need the connection while the push service takes its time
    await request.app.state.channels["push"].send_test(id)


@router.delete("/push/devices/{id}", status_code=204)
async def remove_device(id: UUID, db: Db) -> None:
    await push.remove_device(db, id)


# Telegram


class TokenIn(BaseModel):
    token: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]


class ConfirmIn(BaseModel):
    yes: bool


class TelegramOut(BaseModel):
    state: Literal["off", "waiting", "asking", "linked"]
    bot: str | None = None
    link: str | None = None  # opens the bot in Telegram. Only while waiting
    who: str | None = None  # wants to be connected


@router.get("/telegram")
async def telegram_state(request: Request, db: Db) -> TelegramOut:
    bot = await telegram.waiting_bot(db, request.app.state.clock())
    if bot is None:
        return TelegramOut(state="off")
    if bot.chat is not None:
        return TelegramOut(state="linked", bot=bot.username)
    if bot.asking_chat is not None:
        return TelegramOut(state="asking", bot=bot.username, who=bot.asking_who)
    return TelegramOut(
        state="waiting", bot=bot.username, link=f"https://t.me/{bot.username}?start={bot.code}"
    )


@router.put("/telegram")
async def set_up_telegram(body: TokenIn, request: Request, db: Db) -> TelegramOut:
    await db.commit()  # it's of no use any more, and Telegram can take its time
    username = await request.app.state.channels["telegram"].name_of(body.token)
    async with request.app.state.sessions.begin() as db:
        await telegram.set_up(db, body.token, username, request.app.state.clock())
        return await telegram_state(request, db)


@router.delete("/telegram", status_code=204)
async def forget_telegram(db: Db) -> None:
    await telegram.forget(db)


@router.post("/telegram/confirm", status_code=204)
async def confirm_telegram(body: ConfirmIn, request: Request, db: Db) -> None:
    await telegram.confirm(db, body.yes, request.app.state.clock())
    if body.yes:
        await db.commit()  # so that the connection is there when the message arrives
        await request.app.state.channels["telegram"].say_hello()


@router.post("/telegram/test", status_code=204)
async def test_telegram(request: Request, db: Db) -> None:
    await db.commit()
    await request.app.state.channels["telegram"].send_test()
