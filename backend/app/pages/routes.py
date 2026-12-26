from typing import Annotated, Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Request
from pydantic import AfterValidator, BaseModel

from app.checks.problems import ProblemOut
from app.db import Db
from app.errors import AppError
from app.jobs import queue
from app.logins import service as logins
from app.pages.models import Preview
from app.watches.schemas import usable_address

router = APIRouter()


class PreviewIn(BaseModel):
    url: Annotated[str, AfterValidator(usable_address)]
    login_id: UUID | None = None


class PreviewStarted(BaseModel):
    id: UUID


class PreviewOut(BaseModel):
    id: UUID
    url: str
    state: Literal["working", "ready", "failed"]
    problem: ProblemOut | None
    needs_login: bool
    title: str
    picture_id: UUID | None
    width: int
    height: int
    shortened: bool
    text_shortened: bool
    elements: list[dict[str, Any]]


@router.post("/previews", status_code=202)
async def start(body: PreviewIn, request: Request, db: Db) -> PreviewStarted:
    now = request.app.state.clock()
    if body.login_id:
        login = await logins.get(db, body.login_id)
        if login.state != "ready":
            raise AppError(409, "sign_in_first", f"Sign in to {login.name} first.")
    preview = Preview(id=uuid4(), url=body.url, login_id=body.login_id, state="working", created_at=now)
    db.add(preview)
    await queue.put(db, "preview", preview.id, now, urgent=True, group=body.login_id)
    return PreviewStarted(id=preview.id)


@router.get("/previews/{id}")
async def read(id: UUID, db: Db) -> PreviewOut:
    preview = await db.get(Preview, id)
    if preview is None:
        raise AppError(404, "not_found", "This page was opened too long ago. Load it again.")
    fields = {name: getattr(preview, name) for name in PreviewOut.model_fields if name != "problem"}
    problem = preview.problem and ProblemOut.of(preview.problem, preview.problem_detail)
    return PreviewOut(**fields, problem=problem or None)
