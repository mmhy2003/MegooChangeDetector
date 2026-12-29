"""What a check has found is saved, and told if it's news. The same for pages and for APIs."""

from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from datetime import timedelta
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.account.service import get_account
from app.ai.jobs import judge_or_alert
from app.alerts.channel import Channels
from app.alerts.service import alert_about_problem
from app.changes.describe import describe
from app.changes.models import Change, ChangedText
from app.checks.decide import AreaBefore, ChangedArea, Decision
from app.checks.rules import SEES
from app.clock import Clock
from app.events import tell
from app.jobs import queue
from app.jobs.models import Job
from app.logins import service as logins
from app.logins.sessions import Session
from app.logins.visits import Access, keep
from app.pages.loading import PageError
from app.pages.reading import Reading, Snapshot, Target
from app.pages.shots import Shot
from app.pages.step import Step, Tap
from app.pages.steps import Prepared
from app.pictures import store
from app.watches.models import Watch
from app.watches.schedule import Schedule, next_check

HELPERS_DOWN = ("cloudflare_helper", "fetcher_down")
HELPER_AGAIN_AFTER = timedelta(minutes=5)
NOT_SEEN = Shot(None, (0, 0), "not_loaded")


@dataclass(frozen=True)
class WatchBefore:
    """The watch as it was when the check began."""

    id: UUID
    version: int
    url: str
    automatic: bool
    quickly: bool | None  # None: not known yet
    areas: list[AreaBefore]
    targets: list[Target]
    has_picture: bool
    login: Access | None
    steps: list[Step]
    doubtful: bool
    doubted: list[Reading] | None  # how the parts looked in the last check, if that couldn't look twice
    prepared: Prepared = field(default_factory=Prepared)  # of this check, however often it loads the page

    @property
    def is_careful(self) -> bool:
        return any(isinstance(step, Tap) and step.careful for step in self.steps)

    @property
    def takes_longer(self) -> bool:
        return bool(self.steps) or any(area.rule.code in SEES for area in self.areas)

    def is_same(self, readings: Sequence[Reading]) -> bool:
        """Whether that's what was there at the last check."""
        return all(area.is_same(reading) for area, reading in zip(self.areas, readings, strict=True))


@dataclass(frozen=True)
class Result:
    snapshot: Snapshot
    decision: Decision
    quickly: bool | None


@dataclass(frozen=True)
class Outcome:
    """What a check found. Exactly one of the first four."""

    result: Result | None = None
    problem: PageError | None = None
    signed_out: bool = False
    doubt: "Doubt | None" = None  # it would have to look again, and may not. The next check does
    session: Session | None = None  # to keep, because the site has renewed it
    # Only of an API, together with a result:
    shape: dict[str, Any] | None = None  # of the answer, see fetching/answer.py
    addresses: dict[UUID, str | None] = field(default_factory=dict)  # of media. None: there's none now
    settled: dict[UUID, str] = field(default_factory=dict)  # by what entries of these lists are new now


class Doubt(PageError):
    """It isn't a problem: the page would have to be loaded once more to make sure, and may not."""

    def __init__(self, readings: Sequence[Reading] = ()):
        super().__init__("doubt")
        self.readings = readings


class Saving:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], clock: Clock, channels: Channels):
        self.sessions = sessions
        self.clock = clock
        self.channels = channels

    async def save(self, job: Job, before: WatchBefore, outcome: Outcome) -> None:
        unused: list[UUID] = []
        async with self.sessions() as db, db.begin() as transaction:
            watch = await db.get(Watch, before.id, with_for_update=True)
            # What the site renewed is worth keeping, whatever has happened to the watch.
            if before.login:
                await keep(db, before.login, outcome.session)
            if watch is None or watch.paused or watch.version != before.version:
                return  # it was edited, paused or deleted meanwhile
            now = self.clock()
            if outcome.signed_out:
                login = before.login
                news = (login.id, login.version, login.renewals, now, self.channels)
                if not await logins.signed_out(db, *news):
                    await queue.put_back(db, job, now)  # there's a newer session
                return
            account = await get_account(db)
            schedule = Schedule(watch.every_minutes, watch.active_from, watch.active_to, watch.active_days)
            next_time = next_check(now, schedule, account.timezone if account else "UTC")
            if outcome.problem and outcome.problem.code in HELPERS_DOWN:
                next_time = min(next_time, now + HELPER_AGAIN_AFTER)
            if not await queue.put_back(db, job, next_time):
                await transaction.rollback()  # another checker has it by now
                return
            watch.last_checked_at = now
            watch.doubtful = outcome.doubt is not None
            unused = await self._keep_doubted(db, watch, before, outcome.doubt)
            used = {str(i): now.isoformat() for i in before.prepared.used}
            watch.steps_used = watch.steps_used | used
            if outcome.problem:
                watch.missing_areas = []
                self._set_problem(watch, outcome.problem.code, outcome.problem.detail)
            elif outcome.result:
                if not outcome.result.decision.missing:  # or it could be an error that nobody recognises
                    watch.shape = outcome.shape
                for area in watch.areas:
                    area.new_by = outcome.settled.get(area.id, area.new_by)
                    area.address = outcome.addresses.get(area.id, area.address)
                unused += await self._save_result(db, watch, before, outcome.result)
            if not outcome.doubt:
                await alert_about_problem(db, watch, now, self.channels)
            await tell(db, "watch", watch.id)
        for picture in unused:
            store.path(picture).unlink(missing_ok=True)

    async def _keep_doubted(
        self, db: AsyncSession, watch: Watch, before: WatchBefore, doubt: Doubt | None
    ) -> list[UUID]:
        """How the parts look, for the next check. Gives back the pictures that aren't needed any more."""
        shots = {a.id: r.shot for a, r in zip(before.areas, doubt.readings, strict=False)} if doubt else {}
        olds = [area.doubted_picture_id for area in watch.areas if area.doubted_picture_id]
        for area in watch.areas:
            area.doubted = area.doubted_picture_id = None
            if doubt and area.rule in SEES:
                shot = shots.get(area.id) or NOT_SEEN
                area.doubted = {"trouble": shot.trouble, "covered": shot.covered, "missing": shot.missing}
                if shot.image:
                    picture = await store.save(db, shot.image, shot.size, {}, self.clock())
                    area.doubted_picture_id = picture.id
        await db.flush()
        return [picture for picture in olds if await store.forget_if_unused(db, picture)]

    async def _save_result(
        self, db: AsyncSession, watch: Watch, before: WatchBefore, result: Result
    ) -> list[UUID]:
        """Gives back the pictures that aren't needed any more."""
        now, decision, snapshot = self.clock(), result.decision, result.snapshot
        replaced: dict[
            UUID, tuple[UUID | None, UUID]
        ] = {}  # area -> what it was compared with, and what is now
        for area in watch.areas:
            if shot := decision.new_shots.get(area.id):
                picture = await store.save(db, shot.image, shot.size, {}, now)
                replaced[area.id] = area.picture_id, picture.id
                area.picture_id = picture.id
            if area.id in decision.new_texts:
                if area.text is None:  # read for the first time, which is no news
                    area.told = decision.new_texts[area.id]
                area.text = decision.new_texts[area.id]
            if area.id in decision.known:
                area.known = decision.known[area.id]
        if before.automatic:
            watch.loads_quickly = result.quickly

        watch.missing_areas = decision.missing
        watch.shortened = snapshot.shortened
        names = {area.id: area.name for area in before.areas}
        if decision.problem:
            code, parts = decision.problem
            self._set_problem(watch, code, ", ".join(names[id] for id in parts))
        else:
            self._set_problem(watch, None)

        old = watch.picture_id
        if snapshot.picture and (decision.changed or not decision.missing):
            boxes = {
                str(area.id): (box[0], box[1] - snapshot.picture_top, box[2], box[3])
                for area, reading in zip(before.areas, snapshot.readings, strict=True)
                if (box := reading.box)
            }
            picture = await store.save(db, snapshot.picture, snapshot.picture_size, boxes, now)
            watch.picture_id = picture.id
        if decision.changed:
            texts = [self._changed(i, c, replaced.get(c.id)) for i, c in enumerate(decision.changed)]
            change = Change(watch_id=watch.id, found_at=now, texts=texts, description=describe(texts))
            change.before_picture_id = old
            change.after_picture_id = watch.picture_id if watch.picture_id != old else None
            db.add(change)
            await db.flush()
            await tell(db, "change", change.id)
            await judge_or_alert(db, watch, change, now, self.channels)
        await db.flush()
        olds = {old if old != watch.picture_id else None, *(before for before, _ in replaced.values())} - {
            None
        }
        return [picture for picture in olds if await store.forget_if_unused(db, picture)]

    def _changed(
        self, position: int, part: ChangedArea, pictures: tuple[UUID | None, UUID] | None
    ) -> ChangedText:
        text = ChangedText(position=position, area_id=part.id, name=part.name, **asdict(part.outcome))
        if pictures:
            text.is_picture = True
            text.before_picture_id, text.after_picture_id = pictures
        return text

    def _set_problem(self, watch: Watch, code: str | None, detail: str = "") -> None:
        if code is None:
            watch.problem = watch.problem_since = watch.problem_detail = None
            watch.failures = 0
            return
        if watch.problem != code:
            watch.problem, watch.problem_since, watch.failures = code, self.clock(), 0
        watch.problem_detail = detail or None
        watch.failures += 1
