from collections.abc import Sequence
from dataclasses import dataclass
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
from app.vault import VaultError, seal, unseal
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
    # Watches are always locked before logins, in the order of their ids, and jobs come last.
    mine = select(Watch).where(Watch.login_id == id).order_by(Watch.id).with_for_update()
    waiting = (await db.scalars(mine)).all()
    login = await get(db, id, lock=True)
    for watch in waiting:
        await watches.pause(db, watch.id)
        watch.login_id = None
        watch.version += 1
    await db.flush()
    for kind in ("sign_in", "try_sign_in"):
        await queue.remove(db, kind, login.id)
    await db.delete(login)
    await tell(db, "login", id)


# The session


def read_session(login: Login) -> Session | None:
    """Raises VaultError if ENCRYPTION_KEY has changed."""
    return Session.from_json(unseal(login.session)) if login.session else None


def read_marks(login: Login) -> Marks | None:
    return Marks.from_json(unseal(login.marks)) if login.marks else None


async def signed_in(
    db: AsyncSession, id: UUID, session: Session, marks: Marks | None, test_url: str | None, now: datetime
) -> Login:
    """Someone has signed in, so its watches go on. Raises SessionTooLarge.

    Without marks and test page, those from before stay.
    """
    login = await get(db, id, lock=True)
    login.session = seal(session.to_json())
    if marks is not None:
        login.marks, login.test_url = seal(marks.to_json()), test_url
    login.automatic_failed, login.automatic_message = False, None
    login.session_version += 1
    login.renewals += 1
    login.automatic_waits_since = None
    login.state, login.signed_out_since = "ready", None
    await db.flush()
    for watch in (await watches_of(db, [login]))[login.id]:
        await watches.schedule(db, watch, now, urgent=True)
        await tell(db, "watch", watch.id)
    await tell(db, "login", login.id)
    return login


async def signed_out(
    db: AsyncSession, id: UUID, version: int, renewals: int, now: datetime, channels: Channels
) -> bool:
    """A visit found that the site has ended the session. False if that isn't news.

    It isn't either if another visit has renewed the session meanwhile: then this one had an old one.

    Its watches wait from now on, and the user is asked to sign in, once.
    """
    login = await get(db, id, lock=True)
    if login.state != "ready" or (login.session_version, login.renewals) != (version, renewals):
        return False
    login.state, login.signed_out_since = "signed_out", now
    await db.flush()
    waiting = (await watches_of(db, [login]))[login.id]
    for watch in waiting:
        await queue.remove(db, "check", watch.id)
        await tell(db, "watch", watch.id)
    await tell(db, "login", id)
    await alert_about_login(db, login, waiting, now, channels, tried=login.automatic_failed)
    return True


@dataclass(frozen=True)
class Credentials:
    username: str
    password: str
    origin: str | None  # where the password was typed when it worked. None at the first try

    def __repr__(self) -> str:
        return "Credentials(…)"


def read_credentials(login: Login) -> Credentials:
    return Credentials(unseal(login.username), unseal(login.password), login.password_origin)


async def save_session(db: AsyncSession, id: UUID, version: int, session: Session) -> bool:
    """Keeps what the site renewed. False if someone has signed in again meanwhile."""
    ours = update(Login).where(Login.id == id, Login.session_version == version)
    ours = ours.values(session=seal(session.to_json()), renewals=Login.renewals + 1).execution_options(
        synchronize_session=False
    )
    return (await db.execute(ours)).rowcount == 1


# Sign in for me. automatic.py does it


def username(login: Login) -> str | None:
    try:
        return unseal(login.username) if login.username else None
    except VaultError:
        return None


async def try_automatic(db: AsyncSession, id: UUID, username: str, password: str, now: datetime) -> None:
    login = await get(db, id, lock=True)
    if login.marks is None:  # without them nobody can tell whether it worked
        raise AppError(409, "sign_in_first", f"Sign in to {login.name} yourself first.")
    login.username, login.password, login.password_origin = seal(username), seal(password), None
    login.automatic, login.automatic_failed, login.automatic_message = "trying", False, None
    await queue.put(db, "try_sign_in", id, now, urgent=True, group=login.id)
    await tell(db, "login", id)


async def forget_automatic(db: AsyncSession, id: UUID, message: str | None = None) -> None:
    """`message`: why, if it's not the user who wants it."""
    login = await get(db, id, lock=True)
    login.automatic, login.automatic_failed, login.automatic_message = "off", False, message
    login.username = login.password = login.password_origin = None
    await queue.remove(db, "try_sign_in", id)
    await tell(db, "login", id)
