"""Whether FlareSolverr is there. Only the checker can reach it, so it writes down what it finds."""

import asyncio

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.cloudflare.models import Helper
from app.cloudflare.solver import Solver, State
from app.db import Db

EVERY = 60  # seconds

router = APIRouter()


async def watch_helper(
    sessions: async_sessionmaker[AsyncSession], solver: Solver, every: float = EVERY
) -> None:
    while True:
        state = await solver.state()
        try:
            async with sessions.begin() as db:
                new = insert(Helper).values(id=1, state=state)
                await db.execute(new.on_conflict_do_update(index_elements=["id"], set_={"state": state}))
        except (SQLAlchemyError, OSError):
            pass  # the next time will do
        await asyncio.sleep(every)


class CloudflareOut(BaseModel):
    state: State


@router.get("/cloudflare")
async def read(db: Db) -> CloudflareOut:
    found = await db.get(Helper, 1)
    return CloudflareOut(state=found.state if found else "off")
