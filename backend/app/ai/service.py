from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.models import AiModel
from app.ai.problems import is_local, provider_name
from app.ai.schemas import ModelChange, ModelIn
from app.errors import AppError
from app.events import tell
from app.jobs import queue
from app.vault import seal
from app.watches.models import Watch

NEEDS_ADDRESS = ("ollama", "other")
WITHOUT_KEY = ("ollama", "other")


async def get(db: AsyncSession, id: UUID, *, lock: bool = False) -> AiModel:
    model = await db.get(AiModel, id, with_for_update=lock or None)
    if model is None:
        raise AppError(404, "not_found", "This model doesn't exist any more.")
    return model


async def find(db: AsyncSession) -> Sequence[AiModel]:
    return (await db.scalars(select(AiModel).order_by(AiModel.created_at, AiModel.name))).all()


async def create(db: AsyncSession, new: ModelIn, now: datetime) -> AiModel:
    model = AiModel(
        name=new.name or new.model,
        provider=new.provider,
        model=new.model,
        address=new.address if new.provider in NEEDS_ADDRESS else None,
        key=seal(new.key) if new.key else None,
        created_at=now,
    )
    _check(model)
    await _check_understood(db, model, new.understood)
    model.is_default = await db.scalar(select(AiModel.id).where(AiModel.is_default)) is None
    db.add(model)
    await db.flush()
    await try_it(db, model, now)
    return model


async def change(db: AsyncSession, id: UUID, change: ModelChange, now: datetime) -> AiModel:
    model = await get(db, id, lock=True)
    given = change.model_fields_set
    before = (model.provider, model.address, model.model)
    was_hosted = not is_local(model.provider, model.model)
    for name in given & {"provider", "model", "address"}:
        setattr(model, name, getattr(change, name))
    if model.provider not in NEEDS_ADDRESS:
        model.address = None
    if "key" not in given and model.key and (model.provider, model.address) != before[:2]:
        # Or whoever gets to this screen could have the key sent to themselves.
        raise AppError(422, "key_again", "The key belongs to the old address. Enter the key for the new one.")
    if "key" in given:
        model.key = seal(change.key) if change.key else None
    if "name" in given:
        model.name = change.name
    model.name = model.name or model.model
    _check(model)
    if "key" in given or (model.provider, model.address, model.model) != before:
        same_company = was_hosted and (model.provider, model.address) == before[:2]
        await _check_understood(db, model, change.understood or same_company)
        model.works, model.note = False, None
        model.problem = model.problem_detail = model.problem_since = None
        await try_it(db, model, now)
    await tell(db, "ai", id)
    return model


async def try_it(db: AsyncSession, model: AiModel, now: datetime) -> None:
    model.trying = True
    await queue.put(db, "try_model", model.id, now, urgent=True)
    await tell(db, "ai", model.id)


async def make_default(db: AsyncSession, id: UUID) -> AiModel:
    model = await get(db, id, lock=True)
    await db.execute(update(AiModel).where(AiModel.is_default, AiModel.id != id).values(is_default=False))
    model.is_default = True
    await tell(db, "ai", id)
    return model


async def delete(db: AsyncSession, id: UUID) -> None:
    model = await get(db, id, lock=True)
    await queue.remove(db, "try_model", id)
    await db.delete(model)
    await db.flush()
    if model.is_default and (others := await find(db)):
        others[0].is_default = True
    await tell(db, "ai", id)


async def model_for(db: AsyncSession, watch: Watch) -> AiModel | None:
    """The model that looks at the changes of this watch, if there is one that works."""
    return None if watch.ai_off else await model_by_choice(db, watch.ai_model_id)


async def model_by_choice(db: AsyncSession, id: UUID | None) -> AiModel | None:
    """This one, or the default one for None, if it works."""
    model = await db.scalar(select(AiModel).where(AiModel.id == id if id else AiModel.is_default))
    return model if model is not None and model.works else None


async def with_problems(db: AsyncSession) -> Sequence[AiModel]:
    """Models that active watches rely on, and that don't work at the moment."""
    relies = select(Watch.id).where(~Watch.paused, ~Watch.ai_off)
    chosen = relies.where(Watch.ai_model_id == AiModel.id).exists()
    default = AiModel.is_default & relies.where(Watch.ai_model_id.is_(None)).exists()
    broken = AiModel.problem.is_not(None) & ~AiModel.trying
    return (await db.scalars(select(AiModel).where(broken, chosen | default).order_by(AiModel.name))).all()


def _check(model: AiModel) -> None:
    provider = provider_name(model.provider, model.address)
    if model.provider in NEEDS_ADDRESS and not model.address:
        raise AppError(422, "address_missing", "Enter the address where the model can be reached.")
    if model.provider not in WITHOUT_KEY and not model.key:
        raise AppError(422, "key_missing", f"Enter a key of your account at {provider}.")


async def _check_understood(db: AsyncSession, model: AiModel, understood: bool) -> None:
    """Before texts go to another company for the first time, the user has to know."""
    if understood or is_local(model.provider, model.model):
        return
    whom = _whom(model)
    if any(
        _whom(o) == whom and not is_local(o.provider, o.model) for o in await find(db) if o.id != model.id
    ):
        return
    raise AppError(
        422,
        "explain_first",
        f"The text of the pages you watch will be sent to {provider_name(model.provider, model.address)}, "
        "also of pages behind a login. Passwords and sessions are never sent.",
    )


def _whom(model: AiModel) -> tuple[str, str | None]:
    return model.provider, model.address
