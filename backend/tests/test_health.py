from alembic import command
from pydantic import BaseModel

from app.config import Settings
from app.main import create_app
from tests.conftest import client_for


async def test_health(client):
    r = await client.get("/api/health")
    assert (r.status_code, r.json()) == (200, {"status": "ok"})


async def test_health_when_the_database_is_down():
    settings = Settings(database_url="postgresql+asyncpg://nobody@127.0.0.1:1/nothing", secret_key="x" * 32)
    app = create_app(settings)
    async with client_for(app) as client:
        r = await client.get("/api/health")
    assert r.status_code == 503
    assert r.json()["detail"]["code"] == "database_unavailable"


async def test_unknown_address_uses_the_error_format(client):
    r = await client.get("/api/nothing")
    assert (r.status_code, r.json()["detail"]["code"]) == (404, "not_found")


async def test_invalid_input_uses_the_error_format(app, client):
    class Body(BaseModel):
        password: str

    @app.post("/api/health/test-only")
    def test_only(body: Body): ...

    r = await client.post("/api/health/test-only", json={"password": ["a secret value"]})
    assert (r.status_code, r.json()["detail"]["code"]) == (422, "invalid_input")
    assert "secret value" not in r.text


def test_migrations_match_the_models(alembic_config):
    command.check(alembic_config)


def test_migrations_can_be_undone(alembic_config):
    command.downgrade(alembic_config, "base")
    command.upgrade(alembic_config, "head")
