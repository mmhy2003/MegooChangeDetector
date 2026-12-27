from collections.abc import Sequence
from uuid import UUID

from fastapi import APIRouter, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import service
from app.ai.asking import this_month
from app.ai.models import AiModel, AiUsage
from app.ai.problems import explain
from app.ai.schemas import ModelChange, ModelIn, ModelOut
from app.db import Db

router = APIRouter()


async def _out(request: Request, db: AsyncSession, models: Sequence[AiModel]) -> list[ModelOut]:
    month = await this_month(db, request.app.state.clock)
    usage = {u.model_id: u for u in await db.scalars(select(AiUsage).filter_by(month=month))}
    counts = ("requests", "tokens_in", "tokens_out")
    return [
        ModelOut(
            id=m.id,
            name=m.name,
            provider=m.provider,
            model=m.model,
            address=m.address,
            has_key=m.key is not None,
            is_default=m.is_default,
            state="trying" if m.trying else "ready" if m.works else "failed",
            note=m.note,
            problem=explain(m),
            **{name: getattr(usage[m.id], name) if m.id in usage else 0 for name in counts},
        )
        for m in models
    ]


async def _one(request: Request, db: AsyncSession, model: AiModel) -> ModelOut:
    return (await _out(request, db, [model]))[0]


@router.get("/ai/models")
async def find(request: Request, db: Db) -> list[ModelOut]:
    return await _out(request, db, await service.find(db))


@router.post("/ai/models", status_code=201)
async def create(body: ModelIn, request: Request, db: Db) -> ModelOut:
    return await _one(request, db, await service.create(db, body, request.app.state.clock()))


@router.patch("/ai/models/{id}")
async def change(id: UUID, body: ModelChange, request: Request, db: Db) -> ModelOut:
    return await _one(request, db, await service.change(db, id, body, request.app.state.clock()))


@router.delete("/ai/models/{id}", status_code=204)
async def delete(id: UUID, db: Db) -> None:
    await service.delete(db, id)


@router.get("/ai/problems")
async def problems(db: Db) -> list[str]:
    """For the home screen."""
    return [explain(model) for model in await service.with_problems(db)]


@router.post("/ai/models/{id}/default")
async def make_default(id: UUID, request: Request, db: Db) -> ModelOut:
    return await _one(request, db, await service.make_default(db, id))


@router.post("/ai/models/{id}/try")
async def try_it(id: UUID, request: Request, db: Db) -> ModelOut:
    model = await service.get(db, id, lock=True)
    await service.try_it(db, model, request.app.state.clock())
    return await _one(request, db, model)
