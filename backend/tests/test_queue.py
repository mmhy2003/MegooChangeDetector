import asyncio
from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.jobs import queue
from app.jobs.models import Job
from app.jobs.queue import PAGES


@pytest.fixture
def sessions(db):
    return async_sessionmaker(db.bind, expire_on_commit=False)


@pytest.fixture
def take(sessions, clock):
    async def take():
        async with sessions.begin() as db:
            return await queue.take(db, clock(), PAGES)

    return take


async def test_two_workers_never_get_the_same_job(db, take, clock):
    subjects = {uuid4() for _ in range(20)}
    for subject in subjects:
        await queue.put(db, "check", subject, clock())
    await db.commit()

    async def worker():
        taken = []
        while job := await take():
            taken.append(job.subject)
        return taken

    taken = [subject for each in await asyncio.gather(*(worker() for _ in range(5))) for subject in each]
    assert len(taken) == 20
    assert set(taken) == subjects


async def test_a_job_waits_for_its_time(db, take, clock):
    await queue.put(db, "check", uuid4(), clock() + timedelta(hours=1))
    await db.commit()
    assert await take() is None
    clock.advance(hours=1)
    assert await take() is not None


async def test_what_someone_is_waiting_for_comes_first(db, take, clock):
    late, asked = uuid4(), uuid4()
    for _ in range(3):
        await queue.put(db, "check", uuid4(), clock() - timedelta(hours=1))
    await queue.put(db, "check", late, clock() - timedelta(hours=2))
    await queue.put(db, "preview", asked, clock(), urgent=True)
    await db.commit()
    first = await take()
    assert first.subject == asked
    await queue.put_back(db, first, clock())  # from then on it's like the others
    await db.commit()
    assert (await take()).subject == late


async def test_a_job_is_taken_again_after_its_worker_stops(db, take, clock):
    await queue.put(db, "check", uuid4(), clock())
    await db.commit()
    first = await take()
    clock.advance(seconds=119)
    assert await take() is None
    clock.advance(seconds=2)
    second = await take()
    assert (second.id, first.tries, second.tries) == (first.id, 1, 2)


async def test_keeping_a_job_holds_it_for_longer(db, take, clock, sessions):
    await queue.put(db, "check", uuid4(), clock())
    await db.commit()
    job = await take()
    for _ in range(3):
        clock.advance(seconds=90)
        async with sessions.begin() as other:
            assert await queue.keep(other, job, clock())
        assert await take() is None


async def test_a_worker_that_was_too_slow_cannot_finish(db, take, clock):
    await queue.put(db, "check", uuid4(), clock())
    await db.commit()
    slow = await take()
    clock.advance(minutes=3)
    fast = await take()
    assert not await queue.keep(db, slow, clock())
    assert not await queue.finish(db, slow)
    assert not await queue.put_back(db, slow, clock())
    assert await queue.finish(db, fast)
    assert await db.scalar(select(func.count()).select_from(Job)) == 0


async def test_putting_a_job_in_twice_makes_one(db, take, clock):
    subject = uuid4()
    await queue.put(db, "check", subject, clock())
    await db.commit()
    old = await take()
    await queue.put(db, "check", subject, clock())  # for example, because the watch was edited meanwhile
    await db.commit()
    assert not await queue.finish(db, old)
    await db.commit()
    assert (await take()).tries == 1
    assert await db.scalar(select(func.count()).select_from(Job)) == 1


async def test_a_job_that_was_put_back_starts_over(db, take, clock):
    await queue.put(db, "check", uuid4(), clock())
    await db.commit()
    job = await take()
    assert await queue.put_back(db, job, clock())
    await db.commit()
    assert (await take()).tries == 1
