import asyncio
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx2
import pytest
from alembic import command
from alembic.config import Config
from argon2 import PasswordHasher
from sqlalchemy import make_url, text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.account import service
from app.config import get_settings
from app.db import Base
from app.main import create_app


@pytest.fixture(scope="session")
def alembic_config():
    return Config(Path(__file__).parent.parent / "alembic.ini")


@pytest.fixture(scope="session", autouse=True)
def _migrated(alembic_config, worker_id):
    """Tests run side by side, each worker with a database of its own."""
    if worker_id != "master":
        url = make_url(get_settings().database_url)
        asyncio.run(_create_database(url, f"{url.database}_{worker_id}"))
        os.environ["DATABASE_URL"] = url.set(database=f"{url.database}_{worker_id}").render_as_string(False)
        get_settings.cache_clear()
    command.upgrade(alembic_config, "head")


async def _create_database(url, name):
    engine = create_async_engine(url, isolation_level="AUTOCOMMIT")
    async with engine.connect() as connection:
        await connection.execute(text(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"))  # of an earlier run
        await connection.execute(text(f"CREATE DATABASE {name}"))
    await engine.dispose()


@pytest.fixture
async def db():
    """The database, with every table empty."""
    engine = create_async_engine(get_settings().database_url)
    async with AsyncSession(engine, expire_on_commit=False) as session:
        for table in reversed(Base.metadata.sorted_tables):
            await session.execute(text(f'TRUNCATE "{table.name}" CASCADE'))
        await session.commit()
        yield session
    await engine.dispose()


@pytest.fixture(autouse=True)
def _fast_hashing(monkeypatch):
    """Hashing is slow on purpose, which only wastes time here."""
    monkeypatch.setattr(service, "_hasher", PasswordHasher(time_cost=1, memory_cost=8, parallelism=1))


class Clock:
    def __init__(self):
        self.now = datetime(2026, 1, 1, tzinfo=UTC)

    def __call__(self):
        return self.now

    def advance(self, **time):
        self.now += timedelta(**time)


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
async def app(db, clock):
    app = create_app(clock=clock)
    async with app.router.lifespan_context(app):
        yield app


def client_for(app, address="10.0.0.1", base_url="http://test"):
    transport = httpx2.ASGITransport(app, client=(address, 1234))
    return httpx2.AsyncClient(transport=transport, base_url=base_url)


@pytest.fixture
async def client(app):
    async with client_for(app) as client:
        yield client


@pytest.fixture
async def other_client(app):
    """Another device, at another address."""
    async with client_for(app, address="10.0.0.2") as client:
        yield client


@pytest.fixture
async def signed_in(client):
    """The client, with an account and signed in."""
    body = {
        "code": service.setup_code(get_settings().secret_key),
        "password": "correct horse battery",
        "timezone": "Europe/Paris",
    }
    assert (await client.post("/api/account/setup", json=body)).status_code == 201
    return client
