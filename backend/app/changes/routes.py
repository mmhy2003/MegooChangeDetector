from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import BaseModel
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool

from app.alerts.service import SERIOUS, DeliveryState, delivery_states, waiting
from app.changes import service
from app.changes.difference import difference
from app.changes.models import Change
from app.changes.schemas import (
    ChangeList,
    ChangeListed,
    ChangeOut,
    FeedbackIn,
    PartOut,
    PictureOut,
    TextOut,
    WatchName,
)
from app.checks.problems import ProblemOut
from app.db import Db
from app.logins.models import Login
from app.logins.service import watches_of
from app.pictures.models import Picture
from app.watches.models import Watch
from app.watches.schemas import LoginName

router = APIRouter()


def _listed(change: Change, watch: Watch, delivery: DeliveryState) -> ChangeListed:
    return ChangeListed(
        id=change.id,
        watch=WatchName(id=watch.id, name=watch.name),
        found_at=change.found_at,
        read=change.read_at is not None,
        description=change.sentence,
        highlight=change.highlight,
        verdict=change.verdict,
        decided_by=change.decided_by,
        reason=change.reason,
        delivery=delivery,
    )


@router.get("/changes")
async def find(
    request: Request, db: Db, before: str = "", watch: UUID | None = None, ignored: bool = False
) -> ChangeList:
    """Those that AI ignored have a list of their own. Only the one of a single watch has everything."""
    found, older = await service.find(db, before, watch, ignored)
    states = await delivery_states(db, [change.id for change, _ in found])
    listed = [_listed(change, watch, states.get(change.id, "none")) for change, watch in found]
    return ChangeList(
        changes=listed,
        older=older,
        unread=await service.unread(db),
        ignored=await service.ignored(db, request.app.state.clock()),
    )


@router.post("/changes/read-all", status_code=204)
async def read_all(request: Request, db: Db) -> None:
    await service.mark_read(db, None, request.app.state.clock())


@router.get("/changes/{id}")
async def read(id: UUID, db: Db) -> ChangeOut:
    change = await service.get(db, id)
    watch = await db.get(Watch, change.watch_id)
    states = await delivery_states(db, [change.id])

    async def picture(id: UUID | None) -> PictureOut | None:
        return PictureOut.of(await db.get(Picture, id)) if id else None

    looks = {
        text.id: {
            "before_picture": await picture(text.before_picture_id),
            "after_picture": await picture(text.after_picture_id),
        }
        for text in change.texts
    }

    def compare() -> list[TextOut]:
        return [
            TextOut(
                area_id=text.area_id,
                name=text.name,
                only_new=text.said is not None and not text.before,
                parts=[PartOut.of(part) for part in difference(text.before, text.after)],
                is_picture=text.is_picture,
                places=text.places,
                **looks[text.id],
            )
            for text in change.texts
        ]

    return ChangeOut(
        **_listed(change, watch, states.get(change.id, "none")).model_dump(),
        kind=watch.kind,
        url=watch.url if watch.can_be_opened else None,
        wish=change.wish,
        feedback=change.feedback,
        can_correct=service.correction_for(change) is not None,
        # Can take a second for very long texts, and other requests shouldn't wait for it.
        texts=await run_in_threadpool(compare),
        before_picture=await picture(change.before_picture_id),
        after_picture=await picture(change.after_picture_id),
    )


@router.post("/changes/{id}/read", status_code=204)
async def mark_read(id: UUID, request: Request, db: Db) -> None:
    await service.mark_read(db, id, request.app.state.clock())


@router.put("/changes/{id}/feedback", status_code=204)
async def give_feedback(id: UUID, body: FeedbackIn, request: Request, db: Db) -> None:
    await service.correct(db, id, body.feedback, request.app.state.clock())


class Attention(BaseModel):
    """A login or a watch that needs the user."""

    login: LoginName | None = None
    watch: WatchName | None = None
    problem: ProblemOut


@router.get("/attention")
async def attention(db: Db) -> list[Attention]:
    signed_out = select(Login).where(Login.state == "signed_out").order_by(Login.signed_out_since)
    logins = (await db.scalars(signed_out)).all()
    watches = await watches_of(db, logins)
    first = [
        Attention(
            login=LoginName(id=login.id, name=login.name, state="signed_out"),
            problem=ProblemOut(
                code="signed_out",
                title="Signed you out",
                advice=waiting(watches[login.id]) or "Sign in again to use it.",
                since=login.signed_out_since,
            ),
        )
        for login in logins
    ]
    waits = select(Login.id).where(Login.id == Watch.login_id, Login.state != "ready").exists()
    broken = select(Watch).where(~Watch.paused, Watch.problem.is_not(None), Watch.failures >= SERIOUS, ~waits)
    return first + [
        Attention(
            watch=WatchName(id=w.id, name=w.name),
            problem=ProblemOut.of(w.problem, w.problem_detail, w.problem_since, w.failures),
        )
        for w in await db.scalars(broken.order_by(Watch.problem_since))
    ]
