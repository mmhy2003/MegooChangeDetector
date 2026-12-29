from typing import Annotated, Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Request
from pydantic import AfterValidator, BaseModel

from app.checks.problems import ProblemOut
from app.db import Db
from app.errors import AppError
from app.fetching.models import ApiLook
from app.fetching.request import RequestIn, Saved, take_over, to_save
from app.jobs import queue
from app.watches import service
from app.watches.schemas import usable_address

router = APIRouter()


class LookIn(BaseModel):
    url: Annotated[str, AfterValidator(usable_address)]
    request: RequestIn
    watch_id: UUID | None = None  # where the values are that aren't sent


class LookStarted(BaseModel):
    id: UUID


class LookOut(BaseModel):
    id: UUID
    state: Literal["working", "ready", "failed"]
    problem: ProblemOut | None
    excerpt: str  # the start of what the API said, if it failed
    is_page: bool  # and that was a web page
    answer: Any  # see answer.for_screen


@router.post("/fetches", status_code=202)
async def start(body: LookIn, request: Request, db: Db) -> LookStarted:
    service.check_address(body.url)
    if body.watch_id:
        watch = await service.get(db, body.watch_id)
        if watch.kind != "api":
            raise AppError(404, "not_found", "This watch doesn't exist any more.")
        saved = take_over(body.request, Saved(watch.request, watch.request_values), watch.url, body.url)
    else:
        saved = to_save(body.request, None)
    now = request.app.state.clock()
    look = ApiLook(id=uuid4(), url=body.url, state="working", created_at=now)
    look.request, look.request_values = saved.request, saved.values
    db.add(look)
    await queue.put(db, "look", look.id, now, urgent=True)
    return LookStarted(id=look.id)


@router.get("/fetches/{id}")
async def read(id: UUID, db: Db) -> LookOut:
    look = await db.get(ApiLook, id)
    if look is None:
        raise AppError(404, "not_found", "This was fetched too long ago. Fetch it again.")
    problem = look.problem and ProblemOut.of(look.problem, look.problem_detail)
    fields = {name: getattr(look, name) for name in LookOut.model_fields if name != "problem"}
    return LookOut(**fields, problem=problem or None)
