from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


async def get_db(request: Request) -> AsyncIterator[AsyncSession]:
    """One transaction per request: saved if the request succeeds, undone if it fails."""
    async with request.app.state.sessions() as session, session.begin():
        yield session


# "function" saves before the answer is sent, so an answer never promises something that wasn't saved.
Db = Annotated[AsyncSession, Depends(get_db, scope="function")]
