import asyncio
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import timedelta
from uuid import UUID

from playwright.async_api import Page
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.account.service import get_account
from app.ai.jobs import judge_or_alert
from app.alerts.channel import Channels
from app.alerts.service import alert_about_problem
from app.changes.describe import describe
from app.changes.models import Change, ChangedText
from app.checks.decide import AreaBefore, ChangedArea, Decision, decide
from app.checks.rules import NEEDS_BROWSER, SEES
from app.clock import Clock
from app.cloudflare.ways import Doors, MoreTime, make_doors, more_of
from app.events import tell
from app.jobs import queue
from app.jobs.models import Job
from app.logins import service as logins
from app.logins.automatic import Automatic
from app.logins.sessions import Session
from app.logins.visits import Access, SignedOut, access, keep, visit
from app.pages.browser import Chrome
from app.pages.loading import PageError, go
from app.pages.reading import Reading, Snapshot, Target, read
from app.pages.shots import Shot
from app.pages.step import Step, Tap
from app.pages.steps import AlreadyDone, Prepared, finish, hide, needs_browser, prepare, steps_from
from app.pictures import store
from app.watches.models import Area, Watch
from app.watches.schedule import Schedule, next_check

LIMIT = 90  # seconds for one check
LIMIT_WITH_LOGIN = 150  # it may have to make sure that it was signed in, and twice
LIMIT_WITH_MORE, LIMIT_WITH_BOTH = 150, 240  # with steps, or parts that are compared as pictures
HELPER_AGAIN_AFTER = timedelta(minutes=5)
MOST_TRIES = 3  # before something that goes wrong on our side is shown as a problem


@dataclass(frozen=True)
class _Watch:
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
class _Result:
    snapshot: Snapshot
    decision: Decision
    quickly: bool | None


@dataclass(frozen=True)
class _Outcome:
    """What a check found. Exactly one of the first four."""

    result: _Result | None = None
    problem: PageError | None = None
    signed_out: bool = False
    doubt: "Doubt | None" = None  # it would have to look again, and may not. The next check does
    session: Session | None = None  # to keep, because the site has renewed it


def _picture(id: UUID | None) -> bytes | None:
    """None if there's none, or if its file is gone. Then it's like the first check."""
    try:
        return store.path(id).read_bytes() if id else None
    except OSError:
        return None


NOT_SEEN = Shot(None, (0, 0), "not_loaded")


def _doubted(area: Area) -> Reading:
    """As it was in the last check, if that couldn't look twice."""
    if area.doubted is None:
        return Reading(area.text, None)
    image = _picture(area.doubted_picture_id)
    trouble = area.doubted["trouble"] or (None if image else "not_loaded")
    covered = tuple((name, places) for name, places in area.doubted["covered"])
    return Reading("", None, shot=Shot(image, (0, 0), trouble, covered, tuple(area.doubted["missing"])))


def _shown(reading: Reading) -> tuple:
    return reading.text, reading.seen, reading.pictures


class Doubt(PageError):
    """It isn't a problem: the page would have to be loaded once more to make sure, and may not."""

    def __init__(self, readings: Sequence[Reading] = ()):
        super().__init__("doubt")
        self.readings = readings


def _may_look_again(watch: _Watch, found: Snapshot) -> bool:
    """Not after a careful tap, which would be done again. If the next check finds the same, it's believed."""
    if not watch.prepared.done:
        return True
    if watch.doubtful:
        return False
    raise Doubt(found.readings)


async def _read(
    page: Page, watch: _Watch, quickly: bool = False, earlier: Sequence[Reading] | None = None
) -> Snapshot:
    """The page as the user has got it ready. `earlier` is what was there before it was loaded once more."""
    steps, prepared = watch.steps, watch.prepared
    how = {"picture": not quickly, "wait": not quickly, "same": watch.is_same}
    how["same_shot"] = lambda i, shot: watch.areas[i].looks_same(shot, earlier[i].shot if earlier else None)
    targets = [replace(target, patient=earlier is not None) for target in watch.targets]
    if steps:
        keep_shown = [target.selector for target in watch.targets]
        try:
            await prepare(page, steps, prepared, keep_shown)
        except AlreadyDone:
            raise Doubt from None
        how |= {"hide": hide(steps), "late": lambda: finish(page, steps, prepared, keep_shown)}
    return await read(page, targets, **how)


class Checks:
    """Does jobs of the kind "check"."""

    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        chrome: Chrome,
        clock: Clock,
        channels: Channels | None = None,
        doors: Doors | None = None,
    ):
        self.sessions = sessions
        self.chrome = chrome
        self.clock = clock
        self.channels = channels or {}
        self.doors = doors or make_doors(sessions, clock)
        self.automatic = Automatic(sessions, chrome, clock, self.doors)

    async def run(self, job: Job) -> None:
        watch = await self._load(job)
        if watch is None:
            return
        # Something careful may have been done already, when the last try was cut off.
        tries = 1 if watch.is_careful else MOST_TRIES
        try:
            if job.tries > tries:
                raise PageError("browser_stopped")  # nobody ever got to the end of this check
            if watch.login:
                async with asyncio.timeout(
                    LIMIT_WITH_BOTH if watch.takes_longer else LIMIT_WITH_LOGIN
                ) as time:
                    outcome = await self._look_with_login(watch, more_of(time))
            else:
                async with asyncio.timeout(LIMIT_WITH_MORE if watch.takes_longer else LIMIT) as time:
                    outcome = _Outcome(await self._look(watch, more_of(time)))
        except TimeoutError:
            outcome = _Outcome(problem=PageError("too_slow"))
        except SignedOut:
            try:
                if await self.automatic.recover(watch.login):
                    return  # the watches of this login have new jobs, and so has this one
                outcome = _Outcome(signed_out=True)
            except PageError as error:
                outcome = _Outcome(problem=error)
        except PageError as error:
            if error.code == "browser_stopped" and job.tries < tries:
                async with self.sessions.begin() as db:
                    await queue.retry(db, job, self.clock())
                return
            outcome = _Outcome(problem=error)
        if isinstance(outcome.problem, Doubt):
            outcome = replace(outcome, problem=None, doubt=outcome.problem)
        await self._save(job, watch, outcome)

    async def _load(self, job: Job) -> _Watch | None:
        async with self.sessions.begin() as db:
            watch = await db.get(Watch, job.subject)
            if watch is None or watch.paused:
                await queue.finish(db, job)
                return None
            login = await access(db, watch.login_id) if watch.login_id else None
            if watch.login_id and login is None:
                await queue.finish(db, job)  # it goes on when the user has signed in
                return None
            await tell(db, "watch", watch.id)  # it's being checked
            automatic = watch.loading == "automatic"
            quickly = watch.loads_quickly if automatic else watch.loading == "quick"
            steps = steps_from(watch.steps)
            if any(area.rule in NEEDS_BROWSER for area in watch.areas) or needs_browser(steps):
                quickly = False  # without styles and images, nobody knows what can be seen
            areas = [
                AreaBefore(a.id, a.name, a.text, a.may_disappear, a.tells, a.known, _picture(a.picture_id))
                for a in watch.areas
            ]
            return _Watch(
                id=watch.id,
                version=watch.version,
                url=watch.url,
                automatic=automatic,
                quickly=quickly,
                areas=areas,
                targets=[
                    now.target(a.selector, a.exact, a.box) for now, a in zip(areas, watch.areas, strict=True)
                ],
                has_picture=watch.picture_id is not None,
                login=login,
                steps=steps,
                doubtful=watch.doubtful,
                doubted=[_doubted(area) for area in watch.areas] if watch.doubtful else None,
            )

    async def _decide(
        self, watch: _Watch, snapshot: Snapshot, earlier: Sequence[Reading] | None = None
    ) -> Decision:
        """In a thread, because comparing pictures takes a while."""
        browser = (await self.chrome.browser()).version
        return await asyncio.to_thread(decide, watch.areas, snapshot.readings, earlier, browser=browser)

    # Looking at the page

    async def _look(self, watch: _Watch, more_time: MoreTime) -> _Result:
        if watch.quickly is None:
            result = await self._compare_ways(watch, more_time)
        else:
            result = await self._look_the_usual_way(watch, more_time)

        if result.decision.look_again and _may_look_again(watch, result.snapshot):
            quickly, earlier = False if watch.automatic else bool(result.quickly), result.snapshot.readings
            snapshot = await self._visit(watch, quickly, more_time, earlier)
            decision = await self._decide(watch, snapshot, earlier)
            quickly = result.quickly
            if watch.automatic:
                # If the browser finds what the quick way didn't, stay with the browser.
                # If not, find out again next time.
                quickly = False if not decision.look_again else None
            result = _Result(snapshot, decision, quickly)

        needs_picture = result.decision.changed or not watch.has_picture
        if needs_picture and result.snapshot.picture is None:
            result = await self._add_picture(watch, result, more_time)
        return result

    async def _look_the_usual_way(self, watch: _Watch, more_time: MoreTime) -> _Result:
        quickly = bool(watch.quickly)
        try:
            snapshot = await self._visit(watch, quickly, more_time, watch.doubted)
        except PageError as error:
            # Only a browser gets through Cloudflare's check, whatever the user has chosen.
            helps = error.code == "cloudflare" or (watch.automatic and error.code == "refused")
            if not (quickly and helps):
                raise
            quickly = False
            snapshot = await self._visit(watch, quickly, more_time, watch.doubted)
        return _Result(snapshot, await self._decide(watch, snapshot, watch.doubted), quickly)

    async def _compare_ways(self, watch: _Watch, more_time: MoreTime) -> _Result:
        """Reads the page both ways, to find out if the quick one is good enough."""
        snapshot = await self._visit(watch, False, more_time)
        decision = await self._decide(watch, snapshot)
        if decision.missing:
            return _Result(snapshot, decision, None)
        try:
            quick = await self._visit(watch, True, more_time)
            same = [_shown(r) for r in quick.readings] == [_shown(r) for r in snapshot.readings]
        except PageError as error:
            if error.code == "browser_stopped":
                raise
            same = False
        return _Result(snapshot, decision, same)

    async def _add_picture(self, watch: _Watch, result: _Result, more_time: MoreTime) -> _Result:
        """The quick way has no pictures, so the page is opened once more for one."""
        try:
            snapshot = await self._visit(watch, False, more_time)
        except PageError:
            return result  # a change without a picture is better than no change
        # The texts stay the ones that were compared.
        pictured = replace(
            result.snapshot,
            picture=snapshot.picture,
            picture_size=snapshot.picture_size,
            picture_top=snapshot.picture_top,
            readings=[
                replace(ours, box=theirs.box)
                for ours, theirs in zip(result.snapshot.readings, snapshot.readings, strict=True)
            ],
        )
        return replace(result, snapshot=pictured)

    async def _look_with_login(self, watch: _Watch, more_time: MoreTime) -> _Outcome:
        """In one browser window from start to end, because some sites renew the session on every page."""

        async def look(page: Page) -> _Result:
            try:
                snapshot = await _read(page, watch, earlier=watch.doubted)
            except PageError as error:
                if error.code != "step_failed" or watch.prepared.done:
                    raise
                await go(page, watch.url, LIMIT)
                snapshot = await _read(page, watch, earlier=watch.doubted)
            decision = await self._decide(watch, snapshot, watch.doubted)
            if decision.look_again and _may_look_again(watch, snapshot):
                await go(page, watch.url, LIMIT)
                earlier = snapshot.readings
                snapshot = await _read(page, watch, earlier=earlier)
                decision = await self._decide(watch, snapshot, earlier)
            return _Result(snapshot, decision, None)

        def matters(result: _Result) -> bool:
            decision = result.decision
            return bool(decision.new_texts or decision.changed or decision.troubles or decision.new_shots)

        browser = await self.chrome.browser()
        visited = await visit(browser, watch.login, watch.url, look, matters, self.doors, more_time)
        if isinstance(visited.found, PageError):
            return _Outcome(problem=visited.found, session=visited.session)
        return _Outcome(visited.found, session=visited.session)

    async def _visit(
        self, watch: _Watch, quickly: bool, more_time: MoreTime, earlier: Sequence[Reading] | None = None
    ) -> Snapshot:
        browser = await self.chrome.browser()
        for again in (True, False):
            async with self.doors.open(browser, watch.url, quickly=quickly, more_time=more_time) as page:
                try:
                    return await _read(page, watch, quickly, earlier)
                except PageError as error:
                    if error.code != "step_failed" or watch.prepared.done or not again:
                        raise
        raise AssertionError

    # Saving

    async def _save(self, job: Job, before: _Watch, outcome: _Outcome) -> None:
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
            if outcome.problem and outcome.problem.code == "cloudflare_helper":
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
                unused += await self._save_result(db, watch, before, outcome.result)
            if not outcome.doubt:
                await alert_about_problem(db, watch, now, self.channels)
            await tell(db, "watch", watch.id)
        for picture in unused:
            store.path(picture).unlink(missing_ok=True)

    async def _keep_doubted(
        self, db: AsyncSession, watch: Watch, before: _Watch, doubt: Doubt | None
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
        self, db: AsyncSession, watch: Watch, before: _Watch, result: _Result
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
