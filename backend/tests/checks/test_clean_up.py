import os
from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.account.models import Account
from app.changes.models import Change, ChangedText
from app.checks.clean_up import CleanUp
from app.fetching.models import ApiLook
from app.jobs import queue
from app.jobs.models import Job
from app.jobs.queue import PAGES
from app.pages.models import Preview
from app.pictures import store
from app.pictures.models import Picture
from app.watches import service
from app.watches.schemas import WatchIn


@pytest.fixture
def clean_up(monkeypatch, tmp_path, db, clock):
    monkeypatch.setattr(store, "folder", lambda: tmp_path)
    sessions = async_sessionmaker(db.bind, expire_on_commit=False)

    async def clean_up():
        async with sessions.begin() as session:
            await queue.put(session, "clean_up", None, clock())
        async with sessions.begin() as session:
            job = await queue.take(session, clock(), PAGES)
        await CleanUp(sessions, clock).run(job)
        db.expire_all()

    return clean_up


async def test_clean_up(db, clock, clean_up, signed_in, tmp_path):
    areas = [{"name": "a", "selector": "#a"}]
    watch = await service.create(db, WatchIn(url="https://x.com", areas=areas), clock())
    pictures = {}
    for name in ("old before", "shared", "new", "current", "preview", "nobody's"):
        pictures[name] = (await store.save(db, b"x", (1, 1), {}, clock())).id
    watch.picture_id = pictures["current"]

    def change(before, after, days_ago):
        found_at = clock() - timedelta(days=days_ago)
        ids = {"before_picture_id": pictures[before], "after_picture_id": pictures[after]}
        db.add(Change(watch_id=watch.id, found_at=found_at, texts=[], description="", **ids))

    change("old before", "shared", 91)
    change("shared", "new", 89)
    db.add(Preview(url="https://x.com", state="ready", picture_id=pictures["preview"], created_at=clock()))
    await db.commit()
    lost = tmp_path / f"{uuid4()}.jpg"
    lost.write_bytes(b"x")
    os.utime(lost, (0, 0))

    clock.advance(hours=2)
    await clean_up()
    kept = {"shared", "new", "current", "preview"}
    assert {p.id for p in await db.scalars(select(Picture))} == {pictures[n] for n in kept}
    assert {f.stem for f in tmp_path.iterdir()} == {str(pictures[n]) for n in kept}
    first, second = await db.scalars(select(Change).order_by(Change.found_at))
    assert (first.before_picture_id, first.after_picture_id) == (None, None)
    assert second.before_picture_id == pictures["shared"]

    clock.advance(days=1)
    await clean_up()
    assert (await db.scalars(select(Preview))).all() == []
    assert await db.get(Picture, pictures["preview"]) is None

    await db.execute(update(Account).values(keep_pictures_days=30))
    await db.commit()
    await clean_up()
    assert {p.id for p in await db.scalars(select(Picture))} == {pictures["current"]}
    assert (await db.scalar(select(Job).where(Job.kind == "clean_up"))).run_at == clock() + timedelta(days=1)


async def test_clean_up_ignores_what_is_not_a_picture(clean_up, tmp_path):
    folder, note, lost = tmp_path / "lost+found", tmp_path / "notes.txt", tmp_path / f"{uuid4()}.jpg"
    folder.mkdir()
    for file in (note, lost):
        file.write_bytes(b"x")
    for thing in (folder, note, lost):
        os.utime(thing, (0, 0))
    await clean_up()
    assert sorted(tmp_path.iterdir()) == [folder, note]


async def test_fresh_files_without_a_row_are_left_alone(clean_up, tmp_path, db):
    # A check may have written it a moment ago and not saved its change yet.
    fresh = tmp_path / f"{uuid4()}.jpg"
    fresh.write_bytes(b"x")
    await clean_up()
    assert fresh.exists()


async def test_starting_pictures_stay(db, clock, clean_up, signed_in, tmp_path):
    area = {"name": "Banner", "selector": "#a", "rule": "looks"}
    watch = await service.create(db, WatchIn(url="https://x.com", areas=[area]), clock())
    watch_id = watch.id
    ids = [(await store.save(db, b"x", (1, 1), {}, clock())).id for _ in range(4)]
    watch.areas[0].picture_id = ids[3]
    for days_ago, before, after in ((91, ids[0], ids[1]), (89, ids[1], ids[2])):
        text = ChangedText(position=0, name="Banner", before="", after="")
        text.before_picture_id, text.after_picture_id = before, after
        found_at = clock() - timedelta(days=days_ago)
        db.add(Change(watch_id=watch.id, found_at=found_at, texts=[text], description=""))
    await db.commit()
    clock.advance(hours=2)
    await clean_up()
    assert set(await db.scalars(select(Picture.id))) == set(ids[1:])
    texts = await db.scalars(select(ChangedText).join(Change).order_by(Change.found_at))
    assert [(t.before_picture_id, t.after_picture_id) for t in texts] == [(None, None), (ids[1], ids[2])]
    clock.advance(days=100)
    await clean_up()
    assert set(await db.scalars(select(Picture.id))) == {ids[3]}
    await service.delete(db, watch_id)
    await db.commit()
    clock.advance(days=1)
    await clean_up()
    assert list(tmp_path.iterdir()) == []


async def test_answers_to_choose_from_are_kept_for_a_day(db, clock, clean_up, signed_in):
    request = {"method": "GET", "body": "", "headers": [], "params": []}
    for hours in (23, 25):
        at = clock() - timedelta(hours=hours)
        db.add(ApiLook(url=f"https://x.com/{hours}", request=request, state="ready", created_at=at))
    await db.commit()
    await clean_up()
    assert [look.url for look in await db.scalars(select(ApiLook))] == ["https://x.com/23"]
