"""Commands for the server: python -m app.cli setup-code | reset-password"""

import argparse
import asyncio
import sys
from getpass import getpass

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.account.models import Tries
from app.account.service import change_password, get_account, setup_code
from app.config import get_settings
from app.errors import AppError


async def run(command: str) -> int:
    settings = get_settings()
    engine = create_async_engine(settings.database_url)
    try:
        async with AsyncSession(engine) as db, db.begin():
            if command == "setup-code":
                return await _show_setup_code(db, settings.secret_key)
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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    parser.add_argument("command", choices=["setup-code", "reset-password"])
    sys.exit(asyncio.run(run(parser.parse_args().command)))
