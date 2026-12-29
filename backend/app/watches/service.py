from collections.abc import Sequence
from datetime import datetime
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

from sqlalchemy import Text, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.models import AiModel
from app.errors import AppError
from app.events import tell
from app.fetching.models import ApiLook
from app.fetching.request import Pair, RequestIn, Saved, is_same, same_site, take_over, to_save
from app.jobs import queue
from app.jobs.models import Job
from app.logins.models import Login
from app.pages.step import Step
from app.watches.models import Area, Watch
from app.watches.schemas import AreaIn, WatchChange, WatchIn

# What an area is about. With another of these, what was read before says nothing.
STARTS_OVER = ("selector", "exact", "box", "path", "new_by", "show_as", "rule", "wanted", "point")
CHECKS = ("check", "fetch")  # the kinds of jobs that check a watch
PAIRS = ("headers", "params")
FOR_PAGES = ("picture", "appears", "replaced", "looks")
FOR_MEDIA = {
    "picture": ("replaced", "gone"),
    "video": ("other_file", "gone"),
    "sound": ("other_file", "gone"),
}


async def get(db: AsyncSession, id: UUID, *, lock: bool = False) -> Watch:
    watch = await db.get(Watch, id, with_for_update=lock or None)
    if watch is None:
        raise AppError(404, "not_found", "This watch doesn't exist any more.")
    return watch


async def find(
    db: AsyncSession, search: str = "", tag: str = "", state: Literal["", "active", "paused", "problem"] = ""
) -> Sequence[Watch]:
    query = select(Watch).order_by(func.lower(Watch.name), Watch.created_at)
    if search := search.strip():
        # Each part by itself, so that a match can't run from the name into the address.
        parts = (Watch.name, Watch.url, func.array_to_string(Watch.tags, "\n", type_=Text))
        query = query.where(or_(*(part.icontains(search, autoescape=True) for part in parts)))
    if tag := tag.strip():
        one = func.unnest(Watch.tags).column_valued("one")
        query = query.where(select(one).where(func.lower(one) == func.lower(tag)).exists())
    if state == "problem":
        query = query.where(Watch.problem.is_not(None))
    elif state:
        query = query.where(Watch.paused == (state == "paused"))
    return (await db.scalars(query)).all()


async def tags(db: AsyncSession) -> Sequence[str]:
    one = func.unnest(Watch.tags).label("tag")
    every = select(one).distinct().subquery()
    return (await db.scalars(select(every.c.tag).order_by(func.lower(every.c.tag)))).all()


async def jobs(db: AsyncSession, watches: Sequence[Watch]) -> dict[UUID | None, Job]:
    query = select(Job).where(Job.kind.in_(CHECKS), Job.subject.in_([w.id for w in watches]))
    return {job.subject: job for job in await db.scalars(query)}


async def logins(db: AsyncSession, watches: Sequence[Watch]) -> dict[UUID, Login]:
    query = select(Login).where(Login.id.in_({watch.login_id for watch in watches}))
    return {login.id: login for login in await db.scalars(query)}


async def _check_login(db: AsyncSession, id: UUID | None) -> None:
    if id is not None and await db.get(Login, id) is None:
        raise AppError(422, "unknown_login", "This login doesn't exist any more. Choose another one.")


async def _check_model(db: AsyncSession, id: UUID | None) -> None:
    if id is not None and await db.get(AiModel, id) is None:
        raise AppError(422, "unknown_model", "This AI model doesn't exist any more. Choose another one.")


def kind_of_check(watch: Watch) -> str:
    return "fetch" if watch.kind == "api" else "check"


async def schedule(db: AsyncSession, watch: Watch, run_at: datetime, *, urgent: bool = False) -> None:
    """Plans the next check. A watch that is paused, or whose login isn't signed in, waits without one."""
    # Locked, so that signing in at the same moment either sees this watch, or is seen here.
    lock = {"with_for_update": {"read": True}, "populate_existing": True}
    login = await db.get(Login, watch.login_id, **lock) if watch.login_id else None
    if watch.paused or (login is not None and login.state != "ready"):
        await queue.remove(db, kind_of_check(watch), watch.id)
    else:
        kind = kind_of_check(watch)
        await queue.put(db, kind, watch.id, run_at, urgent=urgent, group=watch.login_id)


def check_address(url: str) -> None:
    """Of an API. The address is shown in many places."""
    if "@" in urlsplit(url).netloc:
        advice = "Put the password into a header, where it's hidden."
        raise AppError(422, "password_in_address", advice)


def _check_kind(kind: str, url: str, areas: Sequence[AreaIn]) -> None:
    """What only fits one of the two."""
    if kind == "page":
        only_apis = ("becomes", "other_file")
        if any(a.rule in only_apis or a.path is not None or a.show_as != "text" for a in areas):
            raise AppError(422, "rule_for_apis", "This can only be watched in the answer of an API.")
        return
    check_address(url)
    for area in areas:
        if area.show_as != "text" or area.rule == "other_file":
            if area.rule not in FOR_MEDIA.get(area.show_as, ()):
                raise AppError(
                    422, "rule_for_media", "This can't be watched about it. Choose something else."
                )
        elif area.rule in FOR_PAGES:
            raise AppError(422, "rule_for_pages", "This can only be watched on a web page.")
        if area.path is None:
            raise AppError(422, "no_value", "Choose the value again.")
        area.selector = area.box = None
        area.exact = False


async def create(db: AsyncSession, new: WatchIn, now: datetime, *, copy_of: Watch | None = None) -> Watch:
    if new.kind == "api":
        new.login_id, new.steps, new.loading = None, [], "automatic"
    _check_kind(new.kind, new.url, new.areas)
    await _check_login(db, new.login_id)
    await _check_model(db, new.ai_model_id)
    settings = new.model_dump(exclude={"areas", "name", "steps", "request", "look_id"})
    if copy_of:
        settings |= {"request": copy_of.request, "request_values": copy_of.request_values}
    elif new.kind == "api":
        saved = to_save(new.request or RequestIn(), None)
        settings |= {"request": saved.request, "request_values": saved.values}
        settings["shape"] = await _shape_in(db, new.look_id, new.url)
    watch = Watch(
        **settings,
        steps=saved_steps(new.steps),
        name=new.name or urlsplit(new.url).hostname,
        created_at=now,
        areas=[],
    )
    _set_areas(watch, new.areas)
    db.add(watch)
    await db.flush()
    await schedule(db, watch, now, urgent=True)
    await tell(db, "watch", watch.id)
    return watch


async def change(db: AsyncSession, id: UUID, change: WatchChange, now: datetime) -> Watch:
    watch = await get(db, id, lock=True)
    if "kind" in change.model_fields_set and change.kind != watch.kind:
        raise AppError(422, "kind_fixed", "A web page can't become an API. Add a new watch for it.")
    if watch.kind == "api":
        change.model_fields_set.difference_update({"login_id", "steps", "loading"})
    _check_kind(watch.kind, change.url or watch.url, change.areas)
    new_address = "url" in change.model_fields_set and change.url != watch.url
    if watch.kind == "api" and _change_request(watch, change):
        new_address = True
    if "login_id" in change.model_fields_set and change.login_id != watch.login_id:
        await _check_login(db, change.login_id)
        new_address = True  # another account sees other things
    if "ai_model_id" in change.model_fields_set:
        await _check_model(db, change.ai_model_id)
    starts_over = new_address
    if "steps" in change.model_fields_set and (steps := saved_steps(change.steps)) != watch.steps:
        watch.steps, watch.steps_used, starts_over = (
            steps,
            {},
            True,
        )  # after them, the page shows something else
    for setting in change.model_fields_set - {"areas", "steps", "kind", "request", "look_id"}:
        setattr(watch, setting, getattr(change, setting))
    watch.name = watch.name or urlsplit(watch.url).hostname
    before = [area.path for area in watch.areas]
    if "areas" in change.model_fields_set:
        _set_areas(watch, change.areas)
    if starts_over or [area.path for area in watch.areas] != before:
        watch.shape = None  # maybe the answer has changed for good, and the values were chosen again
    watch.shape = await _shape_in(db, change.look_id, watch.url) or watch.shape
    if starts_over:
        for area in watch.areas:
            area.start_over()
    if starts_over or "areas" in change.model_fields_set:
        watch.picture_id = None  # it shows something else. The daily clean-up removes it
    # The edit may be what solves the problem, or what makes the quick way work.
    watch.loads_quickly = None
    watch.doubtful = False
    _clear_problem(watch)
    watch.version += 1
    await db.flush()
    if not watch.paused:
        await schedule(db, watch, now, urgent=True)
    await tell(db, "watch", watch.id)
    return watch


async def _shape_in(db: AsyncSession, look_id: UUID | None, url: str) -> dict | None:
    """What the answer looked like when its values were chosen, so that an error is noticed at once."""
    look = await db.get(ApiLook, look_id) if look_id else None
    return look.shape if look and look.url == url else None


def _change_request(watch: Watch, change: WatchChange) -> bool:
    """Whether it asks for something else now."""
    before = Saved(watch.request, watch.request_values)
    wanted = change.request if "request" in change.model_fields_set else None
    if wanted is None:
        if not change.url or same_site(watch.url, change.url):
            return False
        names = {part: [Pair(name=name, value=None) for name in before.request[part]] for part in PAIRS}
        wanted = RequestIn(**before.request | names)
    after = take_over(wanted, before, watch.url, change.url or watch.url)
    if is_same(before, after):
        return False
    watch.request, watch.request_values = after.request, after.values
    return True


async def check_now(db: AsyncSession, id: UUID, now: datetime, *, urgent: bool = True) -> Watch:
    watch = await get(db, id, lock=True)
    if watch.paused:
        raise AppError(409, "paused", "This watch is paused. Resume it to check it.")
    login = await db.get(Login, watch.login_id) if watch.login_id else None
    if login is not None and login.state != "ready":
        raise AppError(409, "sign_in_first", f"Sign in to {login.name} first.")
    job = (await jobs(db, [watch])).get(watch.id)
    if job is None or job.taken_until is None or job.taken_until <= now:  # or else it's being checked already
        await schedule(db, watch, now, urgent=urgent)
    return watch


async def pause(db: AsyncSession, id: UUID) -> Watch:
    watch = await get(db, id, lock=True)
    if not watch.paused:
        watch.paused = True
        watch.version += 1
        await queue.remove(db, kind_of_check(watch), watch.id)
        await tell(db, "watch", watch.id)
    return watch


async def resume(db: AsyncSession, id: UUID, now: datetime) -> Watch:
    watch = await get(db, id, lock=True)
    if watch.paused:
        watch.paused = False
        watch.version += 1
        await schedule(db, watch, now, urgent=True)
        await tell(db, "watch", watch.id)
    return watch


async def duplicate(db: AsyncSession, id: UUID, now: datetime) -> Watch:
    watch = await get(db, id)
    settings = {
        name: getattr(watch, name) for name in WatchIn.model_fields if name not in ("request", "look_id")
    }
    copy = WatchIn.model_validate(settings, from_attributes=True)
    copy.name = f"{watch.name[:93]} (copy)"
    for area in copy.areas:
        area.id = None
    return await create(db, copy, now, copy_of=watch)


async def delete(db: AsyncSession, id: UUID) -> None:
    watch = await get(db, id, lock=True)
    await queue.remove(db, kind_of_check(watch), watch.id)
    await db.delete(watch)
    await tell(db, "watch", watch.id)


def saved_steps(steps: Sequence[Step]) -> list[dict]:
    return [step.model_dump(mode="json") for step in steps]


def _clear_problem(watch: Watch) -> None:
    watch.problem = watch.problem_since = watch.problem_detail = None
    watch.failures = 0
    watch.missing_areas = []


def _set_areas(watch: Watch, areas: list[AreaIn]) -> None:
    """Areas that stay keep their text, unless they're about something else now."""
    existing = {area.id: area for area in watch.areas}
    result = []
    for position, new in enumerate(areas):
        area = existing.pop(new.id, None) if new.id else None
        if area is not None and new.new_by is None and area.path == new.path:
            new.new_by = area.new_by  # a check has settled it
        if area is None:
            area = Area(text=None, told=None, known=None)
        elif any(getattr(area, name) != getattr(new, name) for name in STARTS_OVER):
            area.start_over()
        area.position, area.name = position, new.name
        area.may_disappear = new.may_disappear
        for name in STARTS_OVER:
            setattr(area, name, getattr(new, name))
        result.append(area)
    watch.areas = result
