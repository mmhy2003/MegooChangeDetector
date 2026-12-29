import asyncio
from collections.abc import Sequence
from dataclasses import replace
from uuid import UUID

from playwright.async_api import Page
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.alerts.channel import Channels
from app.checks.decide import AreaBefore, Decision, decide
from app.checks.rules import NEEDS_BROWSER
from app.checks.saving import Doubt, Outcome, Result, Saving, WatchBefore
from app.clock import Clock
from app.cloudflare.ways import Doors, MoreTime, make_doors, more_of
from app.events import tell
from app.jobs import queue
from app.jobs.models import Job
from app.logins.automatic import Automatic
from app.logins.visits import SignedOut, access, visit
from app.pages.browser import Chrome
from app.pages.loading import PageError, go
from app.pages.reading import Reading, Snapshot, read
from app.pages.shots import Shot
from app.pages.steps import AlreadyDone, finish, hide, needs_browser, prepare, steps_from
from app.pictures import store
from app.watches.models import Area, Watch

LIMIT = 90  # seconds for one check
LIMIT_WITH_LOGIN = 150  # it may have to make sure that it was signed in, and twice
LIMIT_WITH_MORE, LIMIT_WITH_BOTH = 150, 240  # with steps, or parts that are compared as pictures
MOST_TRIES = 3  # before something that goes wrong on our side is shown as a problem


def _picture(id: UUID | None) -> bytes | None:
    """None if there's none, or if its file is gone. Then it's like the first check."""
    try:
        return store.path(id).read_bytes() if id else None
    except OSError:
        return None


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


def _may_look_again(watch: WatchBefore, found: Snapshot) -> bool:
    """Not after a careful tap, which would be done again. If the next check finds the same, it's believed."""
    if not watch.prepared.done:
        return True
    if watch.doubtful:
        return False
    raise Doubt(found.readings)


async def _read(
    page: Page, watch: WatchBefore, quickly: bool = False, earlier: Sequence[Reading] | None = None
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
        self.saving = Saving(sessions, clock, channels or {})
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
                    outcome = Outcome(await self._look(watch, more_of(time)))
        except TimeoutError:
            outcome = Outcome(problem=PageError("too_slow"))
        except SignedOut:
            try:
                if await self.automatic.recover(watch.login):
                    return  # the watches of this login have new jobs, and so has this one
                outcome = Outcome(signed_out=True)
            except PageError as error:
                outcome = Outcome(problem=error)
        except PageError as error:
            if error.code == "browser_stopped" and job.tries < tries:
                async with self.sessions.begin() as db:
                    await queue.retry(db, job, self.clock())
                return
            outcome = Outcome(problem=error)
        if isinstance(outcome.problem, Doubt):
            outcome = replace(outcome, problem=None, doubt=outcome.problem)
        await self.saving.save(job, watch, outcome)

    async def _load(self, job: Job) -> WatchBefore | None:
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
            return WatchBefore(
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
        self, watch: WatchBefore, snapshot: Snapshot, earlier: Sequence[Reading] | None = None
    ) -> Decision:
        """In a thread, because comparing pictures takes a while."""
        browser = (await self.chrome.browser()).version
        return await asyncio.to_thread(decide, watch.areas, snapshot.readings, earlier, browser=browser)

    # Looking at the page

    async def _look(self, watch: WatchBefore, more_time: MoreTime) -> Result:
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
            result = Result(snapshot, decision, quickly)

        needs_picture = result.decision.changed or not watch.has_picture
        if needs_picture and result.snapshot.picture is None:
            result = await self._add_picture(watch, result, more_time)
        return result

    async def _look_the_usual_way(self, watch: WatchBefore, more_time: MoreTime) -> Result:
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
        return Result(snapshot, await self._decide(watch, snapshot, watch.doubted), quickly)

    async def _compare_ways(self, watch: WatchBefore, more_time: MoreTime) -> Result:
        """Reads the page both ways, to find out if the quick one is good enough."""
        snapshot = await self._visit(watch, False, more_time)
        decision = await self._decide(watch, snapshot)
        if decision.missing:
            return Result(snapshot, decision, None)
        try:
            quick = await self._visit(watch, True, more_time)
            same = [_shown(r) for r in quick.readings] == [_shown(r) for r in snapshot.readings]
        except PageError as error:
            if error.code == "browser_stopped":
                raise
            same = False
        return Result(snapshot, decision, same)

    async def _add_picture(self, watch: WatchBefore, result: Result, more_time: MoreTime) -> Result:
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

    async def _look_with_login(self, watch: WatchBefore, more_time: MoreTime) -> Outcome:
        """In one browser window from start to end, because some sites renew the session on every page."""

        async def look(page: Page) -> Result:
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
            return Result(snapshot, decision, None)

        def matters(result: Result) -> bool:
            decision = result.decision
            return bool(decision.new_texts or decision.changed or decision.troubles or decision.new_shots)

        browser = await self.chrome.browser()
        visited = await visit(browser, watch.login, watch.url, look, matters, self.doors, more_time)
        if isinstance(visited.found, PageError):
            return Outcome(problem=visited.found, session=visited.session)
        return Outcome(visited.found, session=visited.session)

    async def _visit(
        self, watch: WatchBefore, quickly: bool, more_time: MoreTime, earlier: Sequence[Reading] | None = None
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
