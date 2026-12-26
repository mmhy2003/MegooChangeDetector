from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import undefer

from app.alerts.channel import Channels
from app.alerts.service import alert_about_login
from app.errors import AppError
from app.events import tell
from app.jobs import queue
from app.logins.models import Login
from app.logins.schemas import LoginChange, LoginIn
from app.logins.sessions import Session
from app.logins.signed_in import Marks
from app.vault import seal, unseal
from app.watches import service as watches
from app.watches.models import Watch


async def get(db: AsyncSession, id: UUID, *, lock: bool = False, session: bool = False) -> Login:
    """`session`: also what read_session needs."""
    options = [undefer(Login.session)] if session else []
    login = await db.get(Login, id, options=options, with_for_update=lock or None, populate_existing=session)
    if login is None:
        raise AppError(404, "not_found", "This login doesn't exist any more.")
    return login


async def find(db: AsyncSession) -> Sequence[Login]:
    return (await db.scalars(select(Login).order_by(func.lower(Login.name), Login.created_at))).all()


async def watches_of(db: AsyncSession, logins: Sequence[Login]) -> dict[UUID, list[Watch]]:
    query = select(Watch).where(Watch.login_id.in_([login.id for login in logins]))
    found: dict[UUID, list[Watch]] = {login.id: [] for login in logins}
    for watch in await db.scalars(query.order_by(func.lower(Watch.name), Watch.created_at)):
        found[watch.login_id].append(watch)
    return found


async def create(db: AsyncSession, new: LoginIn, now: datetime) -> Login:
    login = Login(**new.model_dump(), created_at=now)
    db.add(login)
    await db.flush()
    await tell(db, "login", login.id)
    return login


async def change(db: AsyncSession, id: UUID, change: LoginChange) -> Login:
    login = await get(db, id, lock=True)
    for name in change.model_fields_set:
        setattr(login, name, getattr(change, name))
    await db.flush()
    await tell(db, "login", login.id)
    return login


async def delete(db: AsyncSession, id: UUID) -> None:
    """Its watches can't see their pages any more, so they're paused."""
    # Watches are always locked before logins.
    login = await get(db, id)
    for watch in (await watches_of(db, [login]))[login.id]:
        await watches.pause(db, watch.id)
        watch.login_id = None
        watch.version += 1
    await db.flush()
    login = await get(db, id, lock=True)
    await db.delete(login)
    await tell(db, "login", id)


# The session


def read_session(login: Login) -> Session | None:
    """Raises VaultError if ENCRYPTION_KEY has changed."""
    return Session.from_json(unseal(login.session)) if login.session else None


def read_marks(login: Login) -> Marks | None:
    return Marks.from_json(unseal(login.marks)) if login.marks else None


async def signed_in(
    db: AsyncSession, id: UUID, session: Session, marks: Marks, test_url: str, now: datetime
) -> Login:
    """Someone has signed in, so its watches go on. Raises SessionTooLarge."""
    login = await get(db, id, lock=True)
    login.session, login.marks, login.test_url = seal(session.to_json()), seal(marks.to_json()), test_url
    login.session_version += 1
    login.state, login.signed_out_since = "ready", None
    await db.flush()
    for watch in (await watches_of(db, [login]))[login.id]:
        await watches.schedule(db, watch, now, urgent=True)
        await tell(db, "watch", watch.id)
    await tell(db, "login", login.id)
    return login


async def signed_out(db: AsyncSession, id: UUID, version: int, now: datetime, channels: Channels) -> bool:
    """A visit found that the site has ended the session. False if that isn't news.

    Its watches wait from now on, and the user is asked to sign in, once.
    """
    login = await get(db, id, lock=True)
    if login.state != "ready" or login.session_version != version:
        return False
    login.state, login.signed_out_since = "signed_out", now
    await db.flush()
    waiting = (await watches_of(db, [login]))[login.id]
    for watch in waiting:
        await queue.remove(db, "check", watch.id)
        await tell(db, "watch", watch.id)
    await tell(db, "login", id)
    await alert_about_login(db, login, waiting, now, channels)
    return True


async def save_session(db: AsyncSession, id: UUID, version: int, session: Session) -> bool:
    """Keeps what the site renewed. False if someone has signed in again meanwhile."""
    ours = update(Login).where(Login.id == id, Login.session_version == version)
    ours = ours.values(session=seal(session.to_json())).execution_options(synchronize_session=False)
    return (await db.execute(ours)).rowcount == 1
