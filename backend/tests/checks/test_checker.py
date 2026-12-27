"""The checker's loop, without a browser."""

import asyncio
from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.checker import Checker
from app.jobs import queue
from app.jobs.lane import step_aside
from app.jobs.models import Job


@pytest.fixture
def sessions(db):
    return async_sessionmaker(db.bind, expire_on_commit=False)


@pytest.fixture
def checker(sessions, clock, tmp_path):
    """A checker whose jobs do what the test says."""

    def checker(work, **limits):
        return Checker(sessions, clock, {"check": work}, alive=tmp_path / "alive", pause=0.02, **limits)

    return checker


async def add(db, clock, count):
    for _ in range(count):
        await queue.put(db, "check", uuid4(), clock())
    await db.commit()


async def until(condition):
    async with asyncio.timeout(5):
        while not condition():
            await asyncio.sleep(0.01)


async def test_does_two_jobs_at_a_time(db, clock, checker, sessions):
    await add(db, clock, 6)
    running, most, done = 0, 0, 0

    async def work(job):
        nonlocal running, most, done
        running += 1
        most = max(most, running)
        await asyncio.sleep(0.05)
        async with sessions.begin() as session:
            assert await queue.finish(session, job)
        running -= 1
        done += 1

    async with asyncio.TaskGroup() as group:
        c = checker(work)
        group.create_task(c.run())
        await until(lambda: done == 6)
        c.stop()
    assert most == 2


async def test_stopping_gives_jobs_back(db, clock, checker):
    await add(db, clock, 2)
    started = []

    async def work(job):
        started.append(job)
        await asyncio.sleep(60)

    async with asyncio.TaskGroup() as group:
        c = checker(work, patience=0.1)
        group.create_task(c.run())
        await until(lambda: len(started) == 2)
        c.stop()
    for job in await db.scalars(select(Job)):
        assert (job.taken_by, job.tries, job.run_at) == (None, 0, clock())


async def test_stopping_lets_jobs_finish_first(db, clock, checker):
    await add(db, clock, 1)
    started, finished = [], []

    async def work(job):
        started.append(job)
        await asyncio.sleep(0.2)
        finished.append(job)

    async with asyncio.TaskGroup() as group:
        c = checker(work, patience=5)
        group.create_task(c.run())
        await until(lambda: started)
        c.stop()
    assert finished


async def test_a_job_that_fails_is_tried_again_and_the_others_go_on(db, clock, checker, caplog):
    await add(db, clock, 2)
    tried, address = [], "https://bank.example/?token=" + "secret"

    async def work(job):
        tried.append(job.id)
        raise RuntimeError(address)

    async with asyncio.TaskGroup() as group:
        c = checker(work)
        group.create_task(c.run())
        await until(lambda: len(tried) == 2)
        await asyncio.sleep(0.1)
        assert len(tried) == 2  # not over and over again
        clock.advance(minutes=1)
        await until(lambda: len(tried) == 4)
        c.stop()
    assert "RuntimeError" in caplog.text
    assert "secret" not in caplog.text


async def test_a_long_job_is_held(db, clock, checker, sessions):
    await add(db, clock, 1)
    started = []

    async def work(job):
        started.append(job)
        for _ in range(4):
            clock.advance(seconds=60)
            await asyncio.sleep(0.1)

    async with asyncio.TaskGroup() as group:
        c = checker(work, keep_every=0.03)
        group.create_task(c.run())
        await until(lambda: started)
        await asyncio.sleep(0.5)
        c.stop()
    assert len(started) == 1


async def test_goes_on_after_the_database_was_away(db, clock, checker, monkeypatch):
    await add(db, clock, 1)
    take, failures, done = queue.take, 0, []

    async def flaky(*args):
        nonlocal failures
        failures += 1
        if failures < 3:
            raise ConnectionRefusedError
        return await take(*args)

    monkeypatch.setattr(queue, "take", flaky)

    async def work(job):
        done.append(job)

    async with asyncio.TaskGroup() as group:
        c = checker(work)
        group.create_task(c.run())
        await until(lambda: done)
        c.stop()


async def test_shows_that_it_is_alive(clock, checker, tmp_path, db):
    async with asyncio.TaskGroup() as group:
        c = checker(None)
        group.create_task(c.run())
        await until(lambda: (tmp_path / "alive").exists())
        c.stop()


async def test_clean_up_is_planned_once(db, clock, sessions):
    from app.checker import plan_clean_up

    for _ in range(2):
        await plan_clean_up(sessions, clock)
    (job,) = await db.scalars(select(Job))
    assert (job.kind, job.run_at) == ("clean_up", clock())
    clock.advance(hours=1)
    await plan_clean_up(sessions, clock)  # a restart doesn't move it
    db.expire_all()
    assert (await db.scalar(select(Job))).run_at == clock() - timedelta(hours=1)


async def test_checks_go_on_while_someone_signs_in(db, clock, sessions, tmp_path):
    """Signing in takes minutes."""
    done, signing_in = [], asyncio.Event()

    async def check(job):
        async with sessions.begin() as session:
            await queue.finish(session, job)
        done.append(job)

    async def sign_in(_):
        signing_in.set()
        await asyncio.Event().wait()

    await queue.put(db, "sign_in", uuid4(), clock())
    await add(db, clock, 4)
    c = Checker(sessions, clock, {"check": check, "sign_in": sign_in}, tmp_path / "alive", 0.02, patience=0.1)
    async with asyncio.TaskGroup() as group:
        group.create_task(c.run())
        await until(lambda: len(done) == 4)
        assert signing_in.is_set()
        c.stop()


# Jobs that wait for something else, such as FlareSolverr


async def test_a_job_that_only_waits_lets_others_go_on(db, clock, checker, sessions):
    await add(db, clock, 6)
    waiting, done, go_on = [], [], asyncio.Event()

    async def work(job):
        if len(waiting) < 2:
            waiting.append(job)
            async with step_aside():
                await go_on.wait()
        async with sessions.begin() as session:
            await queue.finish(session, job)
        done.append(job)

    async with asyncio.TaskGroup() as group:
        c = checker(work)
        group.create_task(c.run())
        await until(lambda: len(done) == 4)
        go_on.set()
        await until(lambda: len(done) == 6)
        c.stop()


async def test_there_is_a_limit_to_those_that_wait(db, clock, checker):
    await add(db, clock, 8)
    waiting = []

    async def work(job):
        waiting.append(job)
        async with step_aside():
            await asyncio.Event().wait()

    async with asyncio.TaskGroup() as group:
        c = checker(work, patience=0.1)
        group.create_task(c.run())
        await until(lambda: len(waiting) == 4)
        await asyncio.sleep(0.2)
        assert len(waiting) == 4
        c.stop()


async def test_never_more_than_two_have_a_page_open(db, clock, checker, sessions):
    """Also when all of them stop waiting at the same moment, and when one is stopped on its way back."""
    await add(db, clock, 12)
    open_now, most, done, started = 0, 0, 0, 0

    async def with_a_page():
        nonlocal open_now, most
        open_now += 1
        most = max(most, open_now)
        try:
            await asyncio.sleep(0.03)
        finally:
            open_now -= 1

    async def work(job):
        nonlocal started, done
        started += 1
        try:
            async with asyncio.timeout(0.05 if started % 3 == 0 else 5):
                await with_a_page()
                async with step_aside():
                    await asyncio.sleep(0.01)
                await with_a_page()
        except TimeoutError:
            pass
        async with sessions.begin() as session:
            await queue.finish(session, job)
        done += 1

    async with asyncio.TaskGroup() as group:
        c = checker(work)
        group.create_task(c.run())
        await until(lambda: done == 12)
        c.stop()
    assert most == 2


async def test_only_one_signs_in_at_a_time(db, clock, sessions, tmp_path):
    """There's one login browser, also when it waits for FlareSolverr."""
    started = []

    async def sign_in(job):
        started.append(job)
        async with step_aside():
            await asyncio.Event().wait()

    for _ in range(2):
        await queue.put(db, "sign_in", uuid4(), clock())
    await db.commit()
    c = Checker(sessions, clock, {"sign_in": sign_in}, tmp_path / "alive", 0.02, patience=0.1)
    async with asyncio.TaskGroup() as group:
        group.create_task(c.run())
        await until(lambda: started)
        await asyncio.sleep(0.2)
        c.stop()
    assert len(started) == 1


async def test_a_job_that_is_stopped_keeps_its_place_in_line(db, clock, checker):
    began = clock()
    await add(db, clock, 1)
    started = asyncio.Event()

    async def work(job):
        started.set()
        await asyncio.Event().wait()

    async with asyncio.TaskGroup() as group:
        c = checker(work, patience=0.01)
        group.create_task(c.run())
        await started.wait()
        clock.advance(minutes=1)
        c.stop()
    db.expire_all()
    job = await db.scalar(select(Job))
    assert (job.run_at, job.taken_by, job.tries) == (began, None, 0)
