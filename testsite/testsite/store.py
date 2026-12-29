"""Everything the test site remembers. One Store per app, so tests don't affect each other."""

import secrets
from dataclasses import dataclass, field
from typing import Any

USERNAME = "demo"
PASSWORD = "correct horse"


@dataclass
class Order:
    delivery_date: str = "14 January"
    status: str = "Confirmed"


@dataclass
class Page:
    """What /page/{name} answers. Set by tests."""

    html: str
    status: int = 200
    delay: float = 0
    headers: dict[str, str] = field(default_factory=dict)
    second: str | None = None  # another page for every second visit
    wall: bool = False  # refuse the first visit, and let the visitor in after a script ran
    visits: int = 0


@dataclass
class Picture:
    """What /picture/{name} answers, if a test has given one."""

    data: bytes
    delay: float = 0
    misses: int = 0  # how often it isn't there, before it is


@dataclass
class User:
    """"demo", or "demo-" and anything, so that each test can have a user of its own."""

    login_attempts: int = 0
    visits: dict[str, int] = field(default_factory=dict)
    refuse: int | None = None
    forget_times: int = 0


@dataclass
class Phone:
    """What a push service knows about one device."""

    messages: list[dict] = field(default_factory=list)
    status: int = 201
    retry_after: int | None = None


@dataclass
class Telegram:
    calls: list[dict] = field(default_factory=list)  # except the questions about updates
    updates: list[dict] = field(default_factory=list)
    errors: dict[str, dict] = field(default_factory=dict)  # method -> its next answer


@dataclass
class Store:
    sessions: set[str] = field(default_factory=set)
    order: Order = field(default_factory=Order)
    login_attempts: int = 0
    pages: dict[str, Page] = field(default_factory=dict)
    pictures: dict[str, Picture] = field(default_factory=dict)
    counts: dict[str, int] = field(default_factory=dict)  # what pages have said that someone did
    delay: float = 0  # seconds before order data is sent
    phones: dict[str, Phone] = field(default_factory=dict)
    telegram: Telegram = field(default_factory=Telegram)
    users: dict[str, User] = field(default_factory=dict)
    gates: dict[str, Any] = field(default_factory=dict)  # see challenge.py
    ai: dict[str, Any] = field(default_factory=dict)  # see ai.py
    apis: dict[str, Any] = field(default_factory=dict)  # see apis.py
    media: dict[str, Any] = field(default_factory=dict)  # see media.py

    def user(self, name: str) -> User:
        return self.users.setdefault(name, User())

    def phone(self, id: str) -> Phone:
        return self.phones.setdefault(id, Phone())

    def sign_in(self, username: str, password: str) -> str | None:
        """Return a new session token, or None if the details are wrong."""
        return self.start(username) if self.check(username, password) else None

    def check(self, username: str, password: str) -> bool:
        self.login_attempts += 1
        self.user(username).login_attempts += 1
        return username.split("-")[0] == USERNAME and password == PASSWORD

    def start(self, username: str) -> str:
        token = f"{username}.{secrets.token_urlsafe(16)}"
        self.sessions.add(token)
        return token

    def end(self, username: str) -> None:
        self.sessions = {token for token in self.sessions if not token.startswith(f"{username}.")}

    def knows(self, token: str | None) -> bool:
        if token not in self.sessions:
            return False
        user = self.user(token.split(".")[0])
        if user.forget_times > 0:
            user.forget_times -= 1
            return False
        return True

    def renew(self, token: str) -> str:
        """Swap a session for a new one. The old token stops working."""
        self.sessions.discard(token)
        return self.start(token.split(".")[0])
