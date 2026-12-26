from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, StringConstraints

from app.changes.schemas import WatchName
from app.watches.schemas import usable_address

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Address = Annotated[str, AfterValidator(usable_address)]


class LoginIn(BaseModel):
    name: Name
    sign_in_url: Address


class LoginChange(BaseModel):
    """Only what was sent is changed."""

    name: Name = ""
    sign_in_url: Address = ""


class BrowserIn(BaseModel):
    instead: bool = False


class AutomaticIn(BaseModel):
    username: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    password: Annotated[str, StringConstraints(min_length=1, max_length=500)]


class LoginOut(BaseModel):
    """Never the session or the password."""

    id: UUID
    name: str
    sign_in_url: str
    state: Literal["new", "ready", "signed_out"]
    signed_out_since: datetime | None
    automatic: Literal["off", "trying", "on"]  # Sign in for me
    automatic_message: str | None
    username: str | None
    watches: list[WatchName]
