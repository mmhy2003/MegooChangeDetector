"""For test-backup.sh, inside a container: "fill" puts something into every table, "look" says what's there."""

import asyncio
import hashlib
import json
import sys
from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app import models as m
from app.account import service as account
from app.alerts.push import get_keys
from app.changes.models import ChangedText
from app.config import get_settings
from app.db import Base
from app.pictures import store
from app.vault import VaultError, seal, unseal

NOW = datetime(2026, 1, 1, tzinfo=UTC)


async def fill(db, many: int) -> None:
    await account.create_account(db, "correct horse battery", "Europe/Paris", NOW)
    await account.start_sign_in(db, datetime.now(UTC))
    login = m.Login(name="Shop", sign_in_url="https://x.com", state="ready", created_at=NOW)
    login.session, login.username, login.password = seal("{}"), seal("sam"), seal("SECRET-password")
    model = m.AiModel(name="A", provider="openai", model="a", key=seal("SECRET-key"), is_default=True, created_at=NOW)
    db.add_all([login, model, m.TelegramBot(id=1, token=seal("SECRET-token"), username="bot", chat=5)])
    db.add(m.PushDevice(endpoint="https://push/1", p256dh="p", auth="a", name="Phone", sign_in=b"s", created_at=NOW))
    await get_keys(db)
    await db.flush()
    picture = await store.save(db, b"jpeg " * 1000, (10, 10), {}, NOW)
    watch = m.Watch(name="Order مرحبا", url="https://x.com", tags=["a"], created_at=NOW, every_minutes=60)
    watch.active_days, watch.loading, watch.login_id, watch.picture_id = [], "automatic", login.id, picture.id
    start = await store.save(db, b"start " * 1000, (300, 200), {}, NOW)
    date = m.Area(position=0, name="Date", selector="#d", may_disappear=False, text="14 January")
    box = m.Area(position=1, name="Box", box=[0, 0, 300, 200], may_disappear=False, rule="looks", wanted="little")
    box.text, box.known, box.picture_id = "", {"browser": "1", "covered": False}, start.id
    watch.areas = [date, box]
    db.add(watch)
    await db.flush()
    for n in range(many):
        texts = [ChangedText(position=0, name="Date", before="a" * 200, after=f"{uuid4()}")]
        db.add(m.Change(watch_id=watch.id, found_at=NOW, description=str(n), texts=texts))
    db.add(m.Job(kind="check", subject=watch.id, run_at=NOW, tries=1, taken_by=uuid4(), taken_until=NOW))


def opens(sealed) -> str | None:
    try:
        return sealed and hashlib.sha256(unseal(sealed).encode()).hexdigest()[:8]
    except VaultError:
        return "locked"


async def look(db) -> dict:
    counts = {t.name: await db.scalar(select(func.count()).select_from(t)) for t in Base.metadata.sorted_tables}
    login, model, bot = [await db.scalar(select(table)) for table in (m.Login, m.AiModel, m.TelegramBot)]
    secrets = [opens(login and login.password), opens(model and model.key), opens(bot and bot.token)]
    ids = list(await db.scalars(select(m.Picture.id)))
    pictures = [store.path(id).is_file() and hashlib.sha256(store.path(id).read_bytes()).hexdigest()[:8] for id in ids]
    jobs = [job.taken_by is None and job.tries == 0 for job in await db.scalars(select(m.Job))]
    return {
        "counts": {name: n for name, n in counts.items() if n},
        "secrets": secrets,
        "pictures": pictures,
        "watch": await db.scalar(select(m.Watch.name)),
        "box": [str(part) for part in (await db.execute(select(m.Area.box, m.Area.picture_id).where(m.Area.position == 1))).first() or ()],
        "jobs_free": all(jobs),
        "revision": await db.scalar(text("SELECT version_num FROM alembic_version")),
    }


async def main() -> None:
    engine = create_async_engine(get_settings().database_url)
    async with async_sessionmaker(engine, expire_on_commit=False).begin() as db:
        if sys.argv[1] == "fill":
            await fill(db, int(sys.argv[2]))
        else:
            print(json.dumps(await look(db), sort_keys=True))
    await engine.dispose()


asyncio.run(main())
