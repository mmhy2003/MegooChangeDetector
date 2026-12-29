from collections.abc import Sequence
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import APIRouter, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.changes.schemas import LastChange
from app.changes.service import latest
from app.checks.problems import ProblemOut
from app.cloudflare.models import Clearance
from app.db import Db
from app.watches import many, service
from app.watches.models import Watch
from app.watches.schemas import ManyIn, ManyOut, WatchChange, WatchIn, WatchOut

LONGEST_LISTED = 200  # characters of a text in the list. A whole page can be very long

router = APIRouter()


async def _out(request: Request, db: AsyncSession, watches: Sequence[Watch]) -> list[WatchOut]:
    now = request.app.state.clock()
    jobs = await service.jobs(db, watches)
    changes = await latest(db, [watch.id for watch in watches])
    logins = await service.logins(db, watches)
    solved = set(await db.scalars(select(Clearance.host).where(Clearance.way == "page")))
    result = []
    for watch in watches:
        job, last = jobs.get(watch.id), changes.get(watch.id)
        login = watch.login_id and logins[watch.login_id]
        waits = bool(login) and login.state != "ready"  # that is what the user has to solve first
        extra = {
            "next_check_at": job and job.run_at,
            "checking": bool(job and job.taken_until and job.taken_until > now),
            "last_change": last
            and LastChange(
                id=last.change.id,
                found_at=last.change.found_at,
                read=last.change.read_at is not None,
                before=None if last.said and not last.before else last.before,
                after=last.after or last.said or "",
                picture_id=last.picture_id if watch.kind == "api" else None,
            ),
            "login": login,
            "by_flaresolverr": watch.kind == "page" and urlsplit(watch.url).netloc in solved,
            "problem": (
                watch.problem
                and not waits
                and ProblemOut.of(watch.problem, watch.problem_detail, watch.problem_since, watch.failures)
            )
            or None,
        }
        fields = {name: getattr(watch, name) for name in WatchOut.model_fields if name not in extra}
        result.append(WatchOut.model_validate(fields | extra, from_attributes=True))
    return result


async def _one(request: Request, db: AsyncSession, watch: Watch) -> WatchOut:
    return (await _out(request, db, [watch]))[0]


@router.get("/watches")
async def find(
    request: Request,
    db: Db,
    search: str = "",
    tag: str = "",
    state: Literal["", "active", "paused", "problem"] = "",
) -> list[WatchOut]:
    watches = await _out(request, db, await service.find(db, search, tag, state))
    for area in (area for watch in watches for area in watch.areas):
        if area.text and len(area.text) > LONGEST_LISTED:
            area.text = area.text[: LONGEST_LISTED - 1] + "…"
            area.now = area.now[: LONGEST_LISTED - 1] + "…"
    return watches


@router.post("/watches", status_code=201)
async def create(body: WatchIn, request: Request, db: Db) -> WatchOut:
    return await _one(request, db, await service.create(db, body, request.app.state.clock()))


@router.post("/watches/many")
async def do_many(body: ManyIn, request: Request, db: Db) -> ManyOut:
    return await many.do(db, body, request.app.state.clock())


@router.get("/watches/{id}")
async def read(id: UUID, request: Request, db: Db) -> WatchOut:
    return await _one(request, db, await service.get(db, id))


@router.patch("/watches/{id}")
async def change(id: UUID, body: WatchChange, request: Request, db: Db) -> WatchOut:
    return await _one(request, db, await service.change(db, id, body, request.app.state.clock()))


@router.delete("/watches/{id}", status_code=204)
async def delete(id: UUID, db: Db) -> None:
    await service.delete(db, id)


@router.post("/watches/{id}/check")
async def check_now(id: UUID, request: Request, db: Db) -> WatchOut:
    return await _one(request, db, await service.check_now(db, id, request.app.state.clock()))


@router.post("/watches/{id}/pause")
async def pause(id: UUID, request: Request, db: Db) -> WatchOut:
    return await _one(request, db, await service.pause(db, id))


@router.post("/watches/{id}/resume")
async def resume(id: UUID, request: Request, db: Db) -> WatchOut:
    return await _one(request, db, await service.resume(db, id, request.app.state.clock()))


@router.post("/watches/{id}/duplicate", status_code=201)
async def duplicate(id: UUID, request: Request, db: Db) -> WatchOut:
    return await _one(request, db, await service.duplicate(db, id, request.app.state.clock()))


@router.get("/tags")
async def tags(db: Db) -> list[str]:
    return list(await service.tags(db))
