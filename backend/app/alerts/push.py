"""Alerts for browsers and installed apps, through the push services of Google, Apple and Mozilla.

The push services only pass on what they can't read: each message is encrypted for one device.
"""

import asyncio
import base64
import binascii
import json
import logging
from collections.abc import Sequence
from datetime import timedelta
from typing import Literal, NamedTuple
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import aiohttp
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from pywebpush import WebPushException, webpush_async
from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.account.service import get_account
from app.alerts.channel import GaveUp, TryLater, problem_solved
from app.alerts.models import Alert, PushDevice, PushKeys
from app.alerts.text import shorten
from app.clock import Clock
from app.config import get_settings
from app.errors import AppError
from app.vault import VaultError, seal, unseal

log = logging.getLogger("checker")

UNREADABLE = "The keys for app alerts can't be read any more. Remove each device, and turn alerts on again."
LARGEST = 3000  # bytes. Push services take 4096 after encrypting
KEEP_FOR = 24 * 60 * 60  # seconds, for a phone that is switched off. The default is not at all
TIMEOUT = 10


class _Answer(NamedTuple):
    result: Literal["accepted", "gone", "later", "refused"]
    after: timedelta | None = None


class Push:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], clock: Clock):
        self._sessions = sessions
        self._clock = clock

    async def is_ready(self, db: AsyncSession) -> bool:
        return await db.scalar(select(func.count()).select_from(PushDevice)) > 0

    async def send(self, alert: Alert) -> None:
        async with self._sessions() as db:
            devices = (await db.scalars(select(PushDevice))).all()
        if not devices:
            raise GaveUp("No device receives alerts any more.", by_user=True)
        answers = await self._send_to(devices, alert)
        results = [answer.result for answer in answers]
        if "accepted" in results:
            return
        if "later" in results:
            raise TryLater(max((a.after for a in answers if a.after), default=None))
        if "refused" in results:
            raise GaveUp(
                "The push service refuses alerts from this installation. "
                "Remove your devices, and turn alerts on again."
            )
        raise GaveUp("No device receives alerts any more. Turn them on again in Settings, under Alerts.")

    async def send_test(self, id: UUID) -> None:
        async with self._sessions() as db:
            device = await db.get(PushDevice, id)
        if device is None:
            raise _gone()
        body = "This is a test. Alerts arrive here."
        test = Alert(id=uuid4(), title="Change Detector", body=body, path="/settings/alerts")
        try:
            (answer,) = await self._send_to([device], test)
        except GaveUp as error:
            raise AppError(409, "not_delivered", error.reason) from None
        if answer.result == "later":
            message = "The push service isn't answering at the moment. Try again in a minute."
            raise AppError(409, "not_delivered", message)
        if answer.result != "accepted":
            message = "The alert couldn't be delivered. Remove this device, and turn alerts on again."
            raise AppError(409, "not_delivered", message)
        async with self._sessions.begin() as db:
            await problem_solved(db, "push")

    async def _send_to(self, devices: Sequence[PushDevice], alert: Alert) -> list[_Answer]:
        async with self._sessions.begin() as db:
            keys = await get_keys(db)
            account = await get_account(db)
        try:
            private = unseal(keys.private)
        except VaultError:
            raise GaveUp(UNREADABLE) from None
        sender = _sender(account.app_address if account else None)
        message = _message(alert)
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=TIMEOUT)) as http:
            sending = [self._send_one(http, device, message, alert.id, private, sender) for device in devices]
            answers = await asyncio.gather(*sending)

        reached = [d.id for d, a in zip(devices, answers, strict=True) if a.result == "accepted"]
        gone = [d.id for d, a in zip(devices, answers, strict=True) if a.result == "gone"]
        async with self._sessions.begin() as db:
            if reached:
                sent = update(PushDevice).where(PushDevice.id.in_(reached))
                await db.execute(sent.values(last_sent_at=self._clock()))
            if gone:
                await db.execute(delete(PushDevice).where(PushDevice.id.in_(gone)))
        return answers

    async def _send_one(
        self,
        http: aiohttp.ClientSession,
        device: PushDevice,
        message: str,
        id: UUID,
        private: str,
        sender: str,
    ) -> _Answer:
        try:
            await webpush_async(
                {"endpoint": device.endpoint, "keys": {"p256dh": device.p256dh, "auth": device.auth}},
                message,
                vapid_private_key=private,
                vapid_claims={"sub": sender},
                ttl=KEEP_FOR,
                # A second message with the same topic replaces the first, if that's still on its way.
                headers={"Urgency": "high", "Topic": id.hex},
                aiohttp_session=http,
                timeout=TIMEOUT,
            )
        except WebPushException as error:
            return self._understand(error)
        except (aiohttp.ClientError, TimeoutError, OSError):
            return _Answer("later")
        except Exception as error:
            # Not its message, which can contain the address. The other devices still get theirs.
            log.error("Sending to a device failed (%s)", type(error).__name__)
            return _Answer("later")
        return _Answer("accepted")

    def _understand(self, error: WebPushException) -> _Answer:
        status = error.status_code or 0
        if status in (404, 410):
            return _Answer("gone")
        if status == 429 or status >= 500 or status == 0:
            seconds = str(error.retry_after or "")
            return _Answer("later", timedelta(seconds=int(seconds)) if seconds.isdigit() else None)
        log.warning("A push service refused an alert (%s)", status)  # not which: the address is secret
        return _Answer("refused")


def _sender(app_address: str | None) -> str:
    """Tells push services who sends. pywebpush takes no port, no http, and no name without a dot."""
    parts = urlsplit(app_address or "")
    host = parts.hostname or ""
    return f"https://{host}" if parts.scheme == "https" and "." in host else "https://localhost"


def _message(alert: Alert) -> str:
    def message(body: str) -> str:
        fields = {"id": str(alert.id), "title": title, "body": body, "path": alert.path}
        return json.dumps(fields, ensure_ascii=False)

    title = shorten(alert.title, lambda t: len(t.encode()) <= 400)
    return message(shorten(alert.body, lambda body: len(message(body).encode()) <= LARGEST))


# Keys


async def get_usable_keys(db: AsyncSession) -> PushKeys:
    """For turning alerts on. Keys that can't be read any more are replaced.

    That happens when ENCRYPTION_KEY is a different one, such as after moving to a new server.
    """
    keys = await get_keys(db)
    try:
        unseal(keys.private)
    except VaultError:
        await db.delete(keys)
        await db.execute(delete(PushDevice))  # they only accept alerts signed with the old key
        await db.flush()
        keys = await get_keys(db)
    return keys


async def get_keys(db: AsyncSession) -> PushKeys:
    """Makes them the first time."""
    keys = await db.get(PushKeys, 1)
    if keys is None:
        private = ec.generate_private_key(ec.SECP256R1())
        public = private.public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
        secret = _encode(private.private_numbers().private_value.to_bytes(32, "big"))
        new = insert(PushKeys).values(id=1, public=_encode(public), private=seal(secret))
        await db.execute(new.on_conflict_do_nothing())
        keys = await db.get_one(PushKeys, 1)
    return keys


def _encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _decode(text: str) -> bytes:
    return base64.b64decode(text + "=" * (-len(text) % 4), altchars=b"-_", validate=True)


# Devices


def check_device(endpoint: str, p256dh: str, auth: str) -> None:
    schemes = ("https", "http") if get_settings().push_allow_http else ("https",)
    try:
        parts = urlsplit(endpoint)
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), _decode(p256dh))
        usable = parts.scheme in schemes and bool(parts.hostname) and len(_decode(auth)) == 16
    except (ValueError, binascii.Error):
        usable = False
    if not usable:
        raise AppError(422, "unusable_device", "This browser's way of receiving alerts isn't supported.")


async def add_device(db: AsyncSession, now, sign_in: bytes, **device: str) -> None:
    """The same browser again replaces what was known about it."""
    known = {**device, "sign_in": sign_in}
    new = insert(PushDevice).values(id=uuid4(), created_at=now, **known)
    await db.execute(new.on_conflict_do_update(index_elements=["endpoint"], set_=known))
    await problem_solved(db, "push")


async def remove_device(db: AsyncSession, id: UUID) -> None:
    if (await db.execute(delete(PushDevice).where(PushDevice.id == id))).rowcount == 0:
        raise _gone()
    if not await db.scalar(select(func.count()).select_from(PushDevice)):
        await problem_solved(db, "push")


def _gone() -> AppError:
    return AppError(404, "not_found", "This device doesn't receive alerts any more.")
