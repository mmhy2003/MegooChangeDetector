"""Encrypts secrets that are stored in the database, such as the Telegram bot's token.

The key is in .env and never in the database, so a copy of the database alone gives nothing away.
"""

import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.config import get_settings

VERSION = b"\x01"
NONCE = 12  # bytes
SHORTEST_KEY = 32


class VaultError(Exception):
    """A secret can't be sealed or opened. The message is safe to log."""


def seal(secret: str) -> bytes:
    nonce = os.urandom(NONCE)
    return VERSION + nonce + _cipher().encrypt(nonce, secret.encode(), VERSION)


def unseal(sealed: bytes) -> str:
    version, nonce, encrypted = sealed[:1], sealed[1 : 1 + NONCE], sealed[1 + NONCE :]
    if version != VERSION:
        raise VaultError("This secret was stored in a way that isn't known.")
    try:
        return _cipher().decrypt(nonce, encrypted, VERSION).decode()
    except (InvalidTag, ValueError):
        raise VaultError("This secret can't be opened. Has ENCRYPTION_KEY changed?") from None


def derive(purpose: str) -> bytes:
    """A key for one purpose, the same in the API and the checker."""
    key = get_settings().encryption_key
    if len(key) < SHORTEST_KEY:
        raise VaultError("ENCRYPTION_KEY is missing. Run make setup.")
    return HKDF(SHA256(), 32, salt=None, info=f"megoo {purpose}".encode()).derive(key.encode())


def _cipher() -> AESGCM:
    return AESGCM(derive("vault"))
