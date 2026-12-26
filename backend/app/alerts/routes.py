from fastapi import APIRouter, Request
from pydantic import BaseModel
from sqlalchemy import select

from app.account.routes import CurrentAccount
from app.alerts.models import ChannelProblem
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
