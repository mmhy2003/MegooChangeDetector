from typing import Annotated, Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Request
from pydantic import AfterValidator, BaseModel, Field, StringConstraints, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.service import model_by_choice
from app.checks.problems import ProblemOut
from app.checks.rules import RuleCode
from app.db import Db
from app.errors import AppError
from app.events import tell
from app.jobs import queue
from app.jobs.models import Job
from app.logins import service as logins
from app.pages.models import Preview
from app.pages.step import Selector, Step
from app.watches.schemas import some_steps, usable_address
from app.watches.service import saved_steps

router = APIRouter()

ELSEWHERE = "This page was opened somewhere else."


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


class Question(BaseModel):
    """Something that only the user can decide."""

    about: Literal["risky", "other_page"]
    words: str = ""  # of what they tapped on
    url: str = ""


class Action(BaseModel):
    """What the user does on the open page."""

    do: Literal["tap", "hide", "scroll", "remove", "answer"]
    x: Annotated[float, Field(ge=0, le=100_000)] | None = None
    y: Annotated[float, Field(ge=0, le=100_000)] | None = None
    selector: Selector | None = None
    index: Annotated[int, Field(ge=0)] | None = None
    yes: bool | None = None
    number: int | None = None  # of the preview when it asked, for an answer

    @model_validator(mode="after")
    def _has_what_it_needs(self):
        needs = {"tap": ("x", "y"), "hide": ("selector",), "remove": ("index",), "answer": ("yes", "number")}
        if any(getattr(self, name) is None for name in needs.get(self.do, ())):
            raise ValueError("something is missing")
        return self


class StepChange(BaseModel):
    needed: bool


class PreviewOut(BaseModel):
    id: UUID
    url: str
    state: Literal["working", "ready", "failed"]
    problem: ProblemOut | None
    needs_login: bool
    is_data: bool  # it's from an API, which can be watched without the browser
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
    moving: list[tuple[int, int, int, int]]  # where something moves by itself. Known a few seconds later
    live: Literal["opening", "open"] | None  # it stays open, so that the user can get it ready
    busy: bool  # with the last action
    number: int  # of that action
    note: str | None
    question: Question | None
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
    own = PreviewOut.model_fields.keys() - {"problem", "suggestion", "busy"}
    fields = {name: getattr(preview, name) for name in own}
    problem = preview.problem and ProblemOut.of(preview.problem, preview.problem_detail)
    suggestion = preview.suggesting and Suggestion(
        state=preview.suggesting, areas=preview.suggested, message=preview.suggestion_message
    )
    busy = preview.number > preview.answered
    return PreviewOut(**fields, busy=busy, problem=problem or None, suggestion=suggestion or None)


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
        raise AppError(409, "no_model", "There's no AI model that works. Add one in Settings, under AI.")
    preview.suggesting, preview.suggested, preview.suggestion_message = "working", [], None
    preview.wish, preview.ai_model_id = body.wish, model.id
    preview.find = body.find.model_dump() if body.find else None
    await queue.put(db, "suggest", preview.id, request.app.state.clock(), urgent=True)
    await tell(db, "preview", preview.id)


# Getting it ready. See ready.py for the other side


async def _locked(db: AsyncSession, id: UUID) -> Preview:
    preview = await db.get(Preview, id, with_for_update=True)
    if preview is None:
        raise AppError(404, "not_found", "This page was opened too long ago. Load it again.")
    return preview


async def _open_one(db: AsyncSession, id: UUID) -> Preview:
    preview = await _locked(db, id)
    if preview.live != "open":
        raise AppError(409, "closed", "This page isn't open any more. Open it again.")
    if preview.number > preview.answered:
        raise AppError(409, "busy", "The last tap isn't done yet.")
    return preview


@router.post("/previews/{id}/live", status_code=202)
async def open_page(id: UUID, request: Request, db: Db) -> None:
    """Asks the checker to open it and to keep it open. There's only one at a time."""
    now = request.app.state.clock()
    # In the order of their ids, so that two screens can't wait for each other.
    others = select(Preview.id).where((Preview.live.is_not(None)) | (Preview.id == id)).order_by(Preview.id)
    rows = {other: await _locked(db, other) for other in await db.scalars(others)}
    preview = rows.pop(id, None) or await _locked(db, id)
    if preview.state != "ready":
        raise AppError(409, "not_ready", "The page isn't there yet.")
    if preview.login_id:
        login = await logins.get(db, preview.login_id)
        if login.state != "ready":
            raise AppError(409, "sign_in_first", f"Sign in to {login.name} first.")
    for other in rows.values():
        other.live, other.note, other.question, other.answered = None, ELSEWHERE, None, other.number
        await tell(db, "preview", other.id)
    job = await db.scalar(select(Job).where(Job.kind == "ready", Job.subject == id))
    if preview.live and job and job.taken_until and job.taken_until > now:
        return  # it's open, and the user has come back to it
    preview.live, preview.note, preview.question, preview.answered = "opening", None, None, preview.number
    await queue.put(db, "ready", id, now, urgent=True, group=preview.login_id)
    await tell(db, "preview", id)


@router.delete("/previews/{id}/live", status_code=204)
async def close_page(id: UUID, db: Db) -> None:
    preview = await _locked(db, id)
    """The checker notices. Until then, the checks of its login wait, so that nobody else uses the session."""
    preview.live = preview.note = preview.question = None
    preview.answered = preview.number


@router.post("/previews/{id}/actions", status_code=202)
async def act(id: UUID, body: Action, db: Db) -> None:
    preview = await _open_one(db, id)
    if body.do == "answer" and (body.number != preview.number or not preview.question):
        raise AppError(409, "changed", "The page has moved on. Look at it again.")
    preview.asked, preview.number = body.model_dump(exclude_none=True), preview.number + 1
    preview.note = None
    if body.do != "answer":
        preview.question = None


@router.patch("/previews/{id}/steps/{index}", status_code=204)
async def change_step(id: UUID, index: int, body: StepChange, db: Db) -> None:
    """Whether something has to be there. That doesn't need the page."""
    preview = await _locked(db, id)
    if preview.number > preview.answered:
        raise AppError(409, "busy", "The last tap isn't done yet.")
    steps = [dict(step) for step in preview.steps]
    if not 0 <= index < len(steps) or steps[index]["do"] != "tap":
        raise AppError(404, "not_found", "This step doesn't exist any more.")
    steps[index]["needed"] = body.needed
    preview.steps = steps
    await tell(db, "preview", id)
