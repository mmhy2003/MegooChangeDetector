"""Imports every model, so that migrations see all tables."""

from app.account.models import Account, SignIn, Tries
from app.jobs.models import Job
from app.watches.models import Area, Watch

__all__ = ["Account", "Area", "Job", "SignIn", "Tries", "Watch"]
