"""Imports every model, so that migrations see all tables."""

from app.account.models import Account, SignIn, Tries
from app.ai.models import AiModel, AiUsage
from app.alerts.models import Alert, ChannelProblem, Delivery, PushDevice, PushKeys, TelegramBot
from app.changes.models import Change, ChangedText
from app.cloudflare.models import Clearance, Helper
from app.fetching.models import ApiLook
from app.jobs.models import Job
from app.logins.models import Login
from app.pages.models import Preview
from app.pictures.models import Picture
from app.watches.models import Area, Watch

__all__ = [
    "Account",
    "AiModel",
    "AiUsage",
    "Alert",
    "ApiLook",
    "Area",
    "Change",
    "ChangedText",
    "ChannelProblem",
    "Clearance",
    "Delivery",
    "Helper",
    "Job",
    "Login",
    "Picture",
    "Preview",
    "PushDevice",
    "PushKeys",
    "SignIn",
    "TelegramBot",
    "Tries",
    "Watch",
]
