"""Commands for the server: python -m app.cli setup-code | reset-password

And for scripts/backup.sh and scripts/restore.sh: about | can-restore | after-restore
"""

import argparse
import asyncio
import hmac
import json
import sys
from datetime import UTC, datetime
from getpass import getpass
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.account.models import Account, SignIn, Tries
from app.account.service import change_password, get_account, setup_code
from app.changes.models import Change
from app.config import get_settings
from app.errors import AppError
from app.jobs.models import Job
from app.vault import derive
from app.watches.models import Watch

BACKUP = 1  # the way backups are made. Goes up when older versions couldn't read them any more
NEWER, OTHER_KEY, NO_BACKUP = 3, 4, 5  # what can-restore answers


async def run(command: str) -> int:
    if command == "can-restore":
        return _can_restore(sys.stdin.read())
    settings = get_settings()
    engine = create_async_engine(settings.database_url)
    try:
        async with AsyncSession(engine) as db, db.begin():
            if command == "setup-code":
                return await _show_setup_code(db, settings.secret_key)
            if command == "about":
                return await _about(db)
            if command == "after-restore":
                return await _after_restore(db)
            return await _reset_password(db)
    finally:
        await engine.dispose()


async def _show_setup_code(db: AsyncSession, secret_key: str) -> int:
    if await get_account(db) is not None:
        print("This installation already has an account.")
        return 1
    print(setup_code(secret_key))
    return 0


async def _reset_password(db: AsyncSession) -> int:
    account = await get_account(db)
    if account is None:
        print("There's no account yet. Open the app to create one.")
        return 1
    password = getpass("New password: ")
    if getpass("Type it again: ") != password:
        print("Those two aren't the same. Nothing was changed.")
        return 1
    try:
        await change_password(db, account, password, keep=None)
        await db.execute(delete(Tries))  # wrong tries from before don't count any more
    except AppError as error:
        print(f"{error.message} Nothing was changed.")
        return 1
    print("The password was changed, and every device was signed out.")
    return 0


def _fingerprint() -> str:
    """Of ENCRYPTION_KEY. It tells whether two keys are the same, and nothing else about them."""
    return hmac.new(derive("backup"), b"megoo", "sha256").hexdigest()[:16]


async def _about(db: AsyncSession) -> int:
    """Only counts, because the database can be older than this version, such as in the middle of an update."""
    print(
        json.dumps(
            {
                "megoo": BACKUP,
                "made_at": datetime.now(UTC).isoformat(timespec="seconds"),
                "revision": await db.scalar(text("SELECT version_num FROM alembic_version")),
                "key": _fingerprint(),
                "account": await db.scalar(select(func.count()).select_from(Account)) > 0,
                "watches": await db.scalar(select(func.count()).select_from(Watch)),
                "changes": await db.scalar(select(func.count()).select_from(Change)),
            }
        )
    )
    return 0


def _can_restore(about: str) -> int:
    try:
        found = json.loads(about)
        version, revision, key = found["megoo"], str(found["revision"]), found["key"]
    except (ValueError, KeyError, TypeError):
        version = None
    if not isinstance(version, int):
        print("This isn't a backup of Change Detector.")
        return NO_BACKUP
    scripts = ScriptDirectory.from_config(Config(Path(__file__).parent.parent / "alembic.ini"))
    if version > BACKUP or revision not in {script.revision for script in scripts.walk_revisions()}:
        print(
            "This backup is from a newer version of Change Detector. "
            "Update first: git pull, make setup, make up."
        )
        return NEWER
    if key != _fingerprint():
        print(
            "This backup was made with another ENCRYPTION_KEY. Put that one into .env first.\n"
            "If you've lost it, you can go on. Then you have to sign in to your logins again, and enter the "
            "keys of AI models and the Telegram token again."
        )
        return OTHER_KEY
    return 0


async def _after_restore(db: AsyncSession) -> int:
    # A device that was signed out after the backup would be signed in again.
    await db.execute(delete(SignIn))
    await db.execute(delete(Tries))
    await db.execute(update(Job).values(taken_by=None, taken_until=None, tries=0))
    return 0


COMMANDS = ["setup-code", "reset-password", "about", "can-restore", "after-restore"]

if __name__ == "__main__":
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    parser.add_argument("command", choices=COMMANDS)
    sys.exit(asyncio.run(run(parser.parse_args().command)))
