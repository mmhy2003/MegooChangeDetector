import asyncio
import base64
import hashlib
import hmac
import secrets
import unicodedata
import zoneinfo
from datetime import datetime, timedelta
from functools import cache
from urllib.parse import urlsplit

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from sqlalchemy import delete, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.account.models import Account, SignIn
from app.alerts.models import PushDevice
from app.errors import AppError

SHORTEST_PASSWORD = 10
LONGEST_PASSWORD = 1000
SIGN_IN_LASTS = timedelta(days=90)
RECORD_USE_EVERY = timedelta(hours=1)

_hasher = PasswordHasher()


# Setup code


def setup_code(secret_key: str) -> str:
    """Proves that whoever creates the account can see the server's output."""
    digest = hmac.new(secret_key.encode(), b"setup-code", hashlib.sha256).digest()
    code = base64.b32encode(digest[:5]).decode()
    return f"{code[:4]}-{code[4:]}"


def check_setup_code(typed: str, secret_key: str) -> None:
    def plain(code: str) -> bytes:
        return "".join(c for c in code.upper() if c.isalnum()).encode()

    if not hmac.compare_digest(plain(typed), plain(setup_code(secret_key))):
        raise AppError(403, "wrong_code", "That setup code isn't right.")


# Passwords


def _normal(password: str) -> str:
    # Phones and computers can encode the same letter differently.
    return unicodedata.normalize("NFC", password)


def _bytes(password: str) -> bytes:
    return password.encode("utf-8", "surrogatepass")


async def hash_password(password: str) -> str:
    password = _normal(password)
    if len(password) < SHORTEST_PASSWORD:
        raise AppError(422, "weak_password", f"Use at least {SHORTEST_PASSWORD} characters.")
    if len(password) > LONGEST_PASSWORD:
        raise AppError(422, "weak_password", f"Use at most {LONGEST_PASSWORD:,} characters.")
    return await asyncio.to_thread(_hasher.hash, _bytes(password))


async def check_password(account: Account | None, password: str) -> None:
    wrong = AppError(401, "wrong_password", "That password isn't right.")
    password = _normal(password)
    if account is None or len(password) > LONGEST_PASSWORD:
        raise wrong
    try:
        await asyncio.to_thread(_hasher.verify, account.password_hash, _bytes(password))
    except VerifyMismatchError:
        raise wrong from None


# Account


@cache
def _timezones() -> set[str]:
    return zoneinfo.available_timezones()


def check_timezone(timezone: str) -> None:
    if timezone not in _timezones():
        raise AppError(422, "unknown_timezone", "That time zone isn't known.")


def usable_app_address(address: str | None) -> str | None:
    """Where this app is reached, without a slash at the end."""
    if not address:
        return None
    address = address.strip().rstrip("/")
    parts = urlsplit(address)
    if (
        parts.scheme not in ("http", "https")
        or not parts.hostname
        or parts.path
        or parts.query
        or parts.fragment
    ):
        raise AppError(422, "unusable_app_address", "Enter it like this: https://changes.example.com")
    return address


async def get_account(db: AsyncSession) -> Account | None:
    return await db.get(Account, 1)


async def create_account(db: AsyncSession, password: str, timezone: str, now: datetime) -> Account:
    check_timezone(timezone)
    account = Account(password_hash=await hash_password(password), timezone=timezone, created_at=now)
    db.add(account)
    try:
        await db.flush()
    except IntegrityError:
        raise already_set_up() from None  # another device was a moment faster
    return account


def already_set_up() -> AppError:
    return AppError(409, "already_set_up", "This installation already has an account. Sign in instead.")


async def change_password(db: AsyncSession, account: Account, password: str, keep: SignIn | None) -> None:
    """Sets the password and signs out every device except `keep`."""
    account.password_hash = await hash_password(password)
    others, devices = delete(SignIn), delete(PushDevice)
    if keep is not None:
        others = others.where(SignIn.token_hash != keep.token_hash)
        devices = devices.where(PushDevice.sign_in != keep.token_hash)
    await db.execute(others)
    await db.execute(devices)  # they get no more alerts either


# Signed-in devices


def _hash_token(token: str) -> bytes:
    return hashlib.sha256(token.encode("utf-8", "surrogatepass")).digest()


async def start_sign_in(db: AsyncSession, now: datetime) -> str:
    await db.execute(delete(SignIn).where(SignIn.last_used_at <= now - SIGN_IN_LASTS))
    token = secrets.token_urlsafe(32)
    db.add(SignIn(token_hash=_hash_token(token), created_at=now, last_used_at=now))
    return token


async def find_sign_in(db: AsyncSession, token: str | None, now: datetime) -> SignIn | None:
    sign_in = await db.get(SignIn, _hash_token(token)) if token else None
    if sign_in is None or sign_in.last_used_at <= now - SIGN_IN_LASTS:
        return None
    return sign_in


async def renew_sign_in(db: AsyncSession, token: str, now: datetime) -> bool:
    """Starts the 90 days again. False if it has just been ended on another device."""
    renew = update(SignIn).where(SignIn.token_hash == _hash_token(token)).values(last_used_at=now)
    result = await db.execute(renew.execution_options(synchronize_session=False))
    return result.rowcount == 1


async def end_sign_in(db: AsyncSession, token: str) -> None:
    """Its alerts end with it."""
    await db.execute(delete(SignIn).where(SignIn.token_hash == _hash_token(token)))
    await db.execute(delete(PushDevice).where(PushDevice.sign_in == _hash_token(token)))
