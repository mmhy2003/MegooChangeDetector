import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import APIRouter, Depends, FastAPI, Request, Response
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app import clock as real_clock
from app import events
from app.account import routes as account
from app.account.service import get_account, setup_code
from app.account.throttle import Throttle
from app.ai import routes as ai
from app.alerts import routes as alerts
from app.alerts.setup import make_channels
from app.changes import routes as changes
from app.clock import Clock
from app.cloudflare import state as cloudflare
from app.config import Settings, get_settings
from app.db import Db
from app.errors import AppError, add_error_handlers
from app.fetching import playing
from app.fetching import routes as fetches
from app.fetching.client import Fetcher
from app.logins import bridge
from app.logins import routes as logins
from app.pages import routes as previews
from app.pictures import routes as pictures
from app.watches import routes as watches

log = logging.getLogger("uvicorn.error")

# Everything else under /api needs sign-in, including routes added later.
OPEN_ROUTES = {
    "/api/health",
    "/api/account/status",
    "/api/account/setup",
    "/api/account/sign-in",
    "/api/account/sign-out",
}


async def guard(request: Request, response: Response, db: Db) -> None:
    if request.url.path not in OPEN_ROUTES:
        await account.require_sign_in(request, response, db)


def create_app(settings: Settings | None = None, clock: Clock = real_clock.now) -> FastAPI:
    settings = settings or get_settings()
    if len(settings.secret_key) < 32:
        raise RuntimeError("SECRET_KEY is missing or too short. Run make setup.")
    engine = create_async_engine(settings.database_url, pool_pre_ping=True)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    # Separate, because it's used while a request already holds a connection from the other one.
    throttle_engine = create_async_engine(
        settings.database_url, pool_pre_ping=True, pool_size=2, max_overflow=3
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        async with sessions() as db:
            if await get_account(db) is None:
                log.info("Setup code: %s", setup_code(settings.secret_key))
        listening = asyncio.create_task(app.state.events.run())
        yield
        listening.cancel()
        await asyncio.gather(listening, return_exceptions=True)
        await engine.dispose()
        await throttle_engine.dispose()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.settings = settings
    app.state.clock = clock
    app.state.channels = make_channels(sessions, clock)
    app.state.events = events.Events(settings.database_url)
    app.state.sessions = sessions
    app.state.bridge = bridge.Bridge()
    app.state.fetcher = Fetcher(settings.fetcher_address)
    app.state.places = playing.Places()
    app.state.throttle = Throttle(async_sessionmaker(throttle_engine), clock)
    add_error_handlers(app)

    @app.get("/api/health")
    async def health():
        try:
            async with engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
        except (SQLAlchemyError, OSError) as error:
            raise AppError(503, "database_unavailable", "The database isn't answering.") from error
        return {"status": "ok"}

    api = APIRouter(prefix="/api", dependencies=[Depends(guard)])
    api.include_router(account.router)
    api.include_router(watches.router)
    api.include_router(pictures.router)
    api.include_router(previews.router)
    api.include_router(fetches.router)
    api.include_router(playing.router)
    api.include_router(changes.router)
    api.include_router(events.router)
    api.include_router(alerts.router)
    api.include_router(logins.router)
    api.include_router(cloudflare.router)
    api.include_router(ai.router)
    app.include_router(api)
    app.include_router(bridge.sockets)  # each checks for itself who connects
    return app
