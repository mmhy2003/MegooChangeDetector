from typing import Annotated, Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Request
from pydantic import AfterValidator, BaseModel, StringConstraints

from app.ai.service import model_by_choice
from app.checks.problems import ProblemOut
from app.checks.rules import RuleCode
from app.db import Db
from app.errors import AppError
from app.events import tell
from app.jobs import queue
from app.logins import service as logins
from app.pages.models import Preview
from app.pages.step import Step
from app.watches.schemas import some_steps, usable_address
from app.watches.service import saved_steps

router = APIRouter()


class PreviewIn(BaseModel):
    url: Annotated[str, AfterValidator(usable_address)]
    login_id: UUID | None = None
    steps: Annotated[list[Step], AfterValidator(some_steps)] = []  # that get it ready


class PreviewStarted(BaseModel):
    id: UUID


class AreaToFind(BaseModel):
    """An area that isn't on the page any more."""

    name: Annotated[str, StringConstraints(max_length=100)]
    text: Annotated[str, StringConstraints(max_length=1000)]


class SuggestIn(BaseModel):
    wish: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = ""
    find: AreaToFind | None = None
    ai_model_id: UUID | None = None  # None: the default one


class SuggestedArea(BaseModel):
    selector: str
    exact: bool
    name: str
    text: str  # "": there's nothing in it yet
    may_disappear: bool
    rule: RuleCode


class Suggestion(BaseModel):
    state: Literal["working", "ready", "failed"]
    areas: list[SuggestedArea]
    message: str | None  # if there's nothing to choose from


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
    steps: list[dict[str, Any]]
    step_problem: str | None  # what couldn't be tapped
    covered: bool  # something lies in front of a large part of it
    tappable: list[dict[str, Any]]
    suggestion: Suggestion | None


@router.post("/previews", status_code=202)
async def start(body: PreviewIn, request: Request, db: Db) -> PreviewStarted:
    now = request.app.state.clock()
    if body.login_id:
        login = await logins.get(db, body.login_id)
        if login.state != "ready":
            raise AppError(409, "sign_in_first", f"Sign in to {login.name} first.")
    preview = Preview(id=uuid4(), url=body.url, login_id=body.login_id, state="working", created_at=now)
    preview.steps = saved_steps(body.steps)
    db.add(preview)
    await queue.put(db, "preview", preview.id, now, urgent=True, group=body.login_id)
    return PreviewStarted(id=preview.id)


@router.get("/previews/{id}")
async def read(id: UUID, db: Db) -> PreviewOut:
    preview = await db.get(Preview, id)
    if preview is None:
        raise AppError(404, "not_found", "This page was opened too long ago. Load it again.")
    own = PreviewOut.model_fields.keys() - {"problem", "suggestion"}
    fields = {name: getattr(preview, name) for name in own}
    problem = preview.problem and ProblemOut.of(preview.problem, preview.problem_detail)
    suggestion = preview.suggesting and Suggestion(
        state=preview.suggesting, areas=preview.suggested, message=preview.suggestion_message
    )
    return PreviewOut(**fields, problem=problem or None, suggestion=suggestion or None)


@router.post("/previews/{id}/suggest", status_code=202)
async def suggest(id: UUID, body: SuggestIn, request: Request, db: Db) -> None:
    """Has AI look for what the user describes. It starts over if it was looking for something else."""
    preview = await db.get(Preview, id, with_for_update=True)
    if preview is None:
        raise AppError(404, "not_found", "This page was opened too long ago. Load it again.")
    if preview.state != "ready":
        raise AppError(409, "not_ready", "The page isn't there yet.")
    model = await model_by_choice(db, body.ai_model_id)
    if model is None:
        raise AppError(409, "no_model", "There's no AI model that works. Add one in Settings.")
    preview.suggesting, preview.suggested, preview.suggestion_message = "working", [], None
    preview.wish, preview.ai_model_id = body.wish, model.id
    preview.find = body.find.model_dump() if body.find else None
    await queue.put(db, "suggest", preview.id, request.app.state.clock(), urgent=True)
    await tell(db, "preview", preview.id)
