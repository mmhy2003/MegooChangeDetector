import asyncio
from dataclasses import dataclass, replace
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.alerts.channel import Channels
from app.checks.decide import AreaBefore, Decision, decide
from app.checks.rules import SEES
from app.checks.saving import Outcome, Result, Saving, WatchBefore
from app.clock import Clock
from app.events import tell
from app.fetching.answer import parse, shape_of, trouble_with
from app.fetching.client import ApiError, Fetcher
from app.fetching.media import address_of, file_of, name_of
from app.fetching.request import ApiRequest, Saved, open_saved
from app.fetching.values import Num, Path, Value, digest, entries_of, find, ids_of, text_of
from app.jobs import queue
from app.jobs.models import Job
from app.pages.loading import PageError
from app.pages.reading import LONGEST_TEXT, Reading, Snapshot
from app.pages.shots import Shot
from app.pictures import store
from app.pictures.compare import Unusable, is_another
from app.watches.models import Watch

MOST_TRIES = 3  # before something that goes wrong on our side is shown as a problem
LOOK_AGAIN_AFTER = 4  # seconds
WITH_ENTRIES = ("added", "word")
PICTURES_LIMIT = 60  # seconds, for all of a check together
PICTURES_AT_ONCE = 4
NOT_LOADED = Shot(None, (0, 0), "not_loaded")


@dataclass(frozen=True)
class Chosen:
    """A value that is watched, as far as only an API has it."""

    path: Path
    new_by: str | None
    show_as: str


@dataclass(frozen=True)
class ApiWatch:
    before: WatchBefore
    url: str
    chosen: list[Chosen]
    shape: dict | None


@dataclass(frozen=True)
class Read:
    """What one answer says about the values."""

    areas: list[AreaBefore]
    readings: list[Reading]
    digests: dict[UUID, str]
    settled: dict[UUID, str]
    addresses: dict[UUID, str | None]  # of media
    shape: dict
    shortened: bool


class ApiChecks:
    """Does jobs of the kind "fetch"."""

    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        fetcher: Fetcher,
        clock: Clock,
        channels: Channels | None = None,
        wait: float = LOOK_AGAIN_AFTER,
    ):
        self.sessions = sessions
        self.fetcher = fetcher
        self.saving = Saving(sessions, clock, channels or {})
        self.wait = wait

    async def run(self, job: Job) -> None:
        async with self.sessions.begin() as db:
            row = await db.get(Watch, job.subject)
            if row is None or row.paused:
                await queue.finish(db, job)
                return
            await tell(db, "watch", row.id)  # it's being checked
            watch = _before(row)
        try:
            if job.tries > MOST_TRIES:
                raise ApiError("fetcher_down")  # nobody ever got to the end of this check
            request = open_saved(row.url, Saved(row.request, row.request_values))
            outcome = await self._look(watch, request)
        except PageError as error:
            outcome = Outcome(problem=error)
        await self.saving.save(job, watch.before, outcome)

    async def _look(self, watch: ApiWatch, request: ApiRequest) -> Outcome:
        read = await self._read(watch, request)
        decision = await asyncio.to_thread(decide, read.areas, read.readings)
        if decision.look_again:
            await asyncio.sleep(self.wait)
            earlier, read = read.readings, await self._read(watch, request)
            decision = await asyncio.to_thread(decide, read.areas, read.readings, earlier)
        for id, mark in read.digests.items():
            decision.known[id] = decision.known.get(id, {}) | {"digest": mark}
        await asyncio.to_thread(_keep_pictures, read, decision)
        snapshot = Snapshot(read.readings, "", None, None, 0, read.shortened)
        # What can't be found keeps its last address.
        addresses = {id: a for id, a in read.addresses.items() if a or id not in decision.troubles}
        result = Result(snapshot, decision, None)
        return Outcome(result, shape=read.shape, settled=read.settled, addresses=addresses)

    async def _read(self, watch: ApiWatch, request: ApiRequest) -> Read:
        raw = await self.fetcher.fetch(request)
        # A large answer takes a while.
        read = await asyncio.to_thread(lambda: _values_in(parse(raw, request.secrets), watch))
        pictures = [
            area.id
            for area, chosen in zip(read.areas, watch.chosen, strict=True)
            if chosen.show_as == "picture"
        ]
        wanted = {id: read.addresses[id] for id in pictures if read.addresses[id]}
        shots = await self._pictures(wanted) if wanted else {}
        for i, area in enumerate(read.areas):
            if area.id in shots:
                read.readings[i] = replace(read.readings[i], shot=shots[area.id])
        return read

    async def _pictures(self, wanted: dict[UUID, str]) -> dict[UUID, Shot]:
        """From their addresses. Without the API's key, because they can be anywhere."""
        shots = dict.fromkeys(wanted, NOT_LOADED)
        places = asyncio.Semaphore(PICTURES_AT_ONCE)

        async def load(id: UUID, url: str) -> None:
            async with places:
                try:
                    shots[id] = await self.fetcher.picture(url)
                except ApiError:
                    pass  # it's the problem of this one only

        try:
            async with asyncio.timeout(PICTURES_LIMIT), asyncio.TaskGroup() as group:
                for id, url in wanted.items():
                    group.create_task(load(id, url))
        except TimeoutError:
            pass
        return shots


def _keep_pictures(read: Read, decision: Decision) -> None:
    """The rule "it disappears" doesn't look at the picture, but the user does."""
    for area, reading in zip(read.areas, read.readings, strict=True):
        if reading.shot is None or area.rule.code in SEES:
            continue
        if reading.shot.image is None:
            decision.troubles.setdefault(area.id, "not_loaded")
        elif area.picture is None or _is_new(area.picture, reading.shot.image):
            decision.new_shots[area.id] = reading.shot


def _is_new(before: bytes, after: bytes) -> bool:
    try:
        return is_another(before, after)
    except Unusable:
        return True


def _before(row: Watch) -> ApiWatch:
    before = WatchBefore(
        id=row.id,
        version=row.version,
        url=row.url,
        automatic=False,
        quickly=None,
        areas=[
            AreaBefore(a.id, a.name, a.text, a.may_disappear, a.tells, a.known, store.read(a.picture_id))
            for a in row.areas
        ],
        targets=[],
        has_picture=False,
        login=None,
        steps=[],
        doubtful=False,
        doubted=None,
    )
    chosen = [Chosen(area.path, area.new_by, area.show_as) for area in row.areas]
    return ApiWatch(before, row.url, chosen, row.shape)


def _values_in(answer: Value, watch: ApiWatch) -> Read:
    if trouble := trouble_with(answer, watch.shape, [chosen.path for chosen in watch.chosen]):
        raise ApiError(trouble)
    read = Read([], [], {}, {}, {}, shape_of(answer), False)
    shortened = False
    for area, chosen in zip(watch.before.areas, watch.chosen, strict=True):
        found = find(answer, chosen.path)
        is_other = area.rule.code in WITH_ENTRIES and not isinstance(found.value, list | None)
        if not found.there or is_other:
            if chosen.show_as != "text":
                read.addresses[area.id] = None
            problem = "entry_missing" if found.left_a_list else "value_missing"
            certain = found.certain and not is_other
            read.areas.append(area)
            read.readings.append(Reading(None, None, seen=False, unsure=not certain, missing_as=problem))
            continue
        value = found.value
        if chosen.show_as != "text":
            address = read.addresses[area.id] = address_of(value, watch.url)
            read.areas.append(area)
            read.readings.append(_at(address, chosen.show_as, area) if address else _nowhere(value))
            continue
        text, mark = text_of(value), digest(value)
        shortened |= len(text) > LONGEST_TEXT
        if area.text is not None and (area.known or {}).get("digest") == mark:
            text = area.text  # only written in another way
        entries = None
        if area.rule.code in WITH_ENTRIES and value is not None:
            new_by = chosen.new_by
            if new_by is None and value:
                new_by = read.settled[area.id] = next(iter(ids_of(value)), "")
            entries = entries_of(value, new_by or "")
        if isinstance(value, Num):
            area = replace(area, rule=replace(area.rule, point="."))
        read.areas.append(area)
        read.readings.append(Reading(text[:LONGEST_TEXT], None, seen=value is not None, entries=entries))
        read.digests[area.id] = mark
    return replace(read, shortened=shortened)


def _at(address: str, show_as: str, area: AreaBefore) -> Reading:
    """Media at this address. A picture itself comes later."""
    name = "" if area.rule.code in SEES else name_of(address)
    return Reading(name, None, file=None if show_as == "picture" else file_of(address))


def _nowhere(value: Value) -> Reading:
    """Nothing is a clear answer. Something else may only mean that the answer has changed."""
    return Reading(None, None, seen=False, unsure=value not in (None, ""), missing_as="value_missing")
