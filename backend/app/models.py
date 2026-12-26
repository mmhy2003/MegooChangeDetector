"""Imports every model, so that migrations see all tables."""

from app.account.models import Account, SignIn, Tries
from app.changes.models import Change, ChangedText
from app.jobs.models import Job
from app.pages.models import Preview
from app.pictures.models import Picture
from app.watches.models import Area, Watch

__all__ = [
    "Account",
    "Area",
    "Change",
    "ChangedText",
    "Job",
    "Picture",
    "Preview",
    "SignIn",
    "Tries",
    "Watch",
]
