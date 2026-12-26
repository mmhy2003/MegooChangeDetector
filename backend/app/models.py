"""Imports every model, so that migrations see all tables."""

from app.account.models import Account, SignIn, Tries

__all__ = ["Account", "SignIn", "Tries"]
