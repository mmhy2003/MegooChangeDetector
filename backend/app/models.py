"""Imports every model, so that migrations see all tables."""

from app.account.models import Account, SignIn

__all__ = ["Account", "SignIn"]
