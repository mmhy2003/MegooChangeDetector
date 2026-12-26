from pathlib import Path

import httpx2
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.config import get_settings
from app.db import Base
from app.main import create_app


@pytest.fixture(scope="session")
def alembic_config():
    return Config(Path(__file__).parent.parent / "alembic.ini")


@pytest.fixture(scope="session", autouse=True)
def _migrated(alembic_config):
    command.upgrade(alembic_config, "head")


@pytest.fixture
async def db():
    """The database, with every table empty."""
    engine = create_async_engine(get_settings().database_url)
    async with AsyncSession(engine) as session:
        for table in reversed(Base.metadata.sorted_tables):
            await session.execute(text(f'TRUNCATE "{table.name}" CASCADE'))
        await session.commit()
        yield session
    await engine.dispose()


@pytest.fixture
async def app(db):
    app = create_app()
    async with app.router.lifespan_context(app):
        yield app


def client_for(app):
    return httpx2.AsyncClient(transport=httpx2.ASGITransport(app), base_url="http://test")


@pytest.fixture
async def client(app):
    async with client_for(app) as client:
        yield client
