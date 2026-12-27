from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, StringConstraints

from app.watches.schemas import usable_address

Provider = Literal["openai", "anthropic", "gemini", "mistral", "openrouter", "ollama", "other"]
Tidy = StringConstraints(strip_whitespace=True, max_length=200)


def _address(typed: str | None) -> str | None:
    return usable_address(typed).rstrip("/") if typed and typed.strip() else None


class ModelIn(BaseModel):
    provider: Provider
    model: Annotated[str, Tidy, StringConstraints(min_length=1)]
    name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=60)] = ""
    key: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None
    address: Annotated[str | None, AfterValidator(_address)] = None
    understood: bool = False  # that texts of pages are sent to the provider


class ModelChange(ModelIn):
    """Only what was sent is changed."""

    provider: Provider = "openai"
    model: Annotated[str, Tidy, StringConstraints(min_length=1)] = "-"


class ModelOut(BaseModel):
    id: UUID
    name: str
    provider: Provider
    model: str
    address: str | None
    has_key: bool
    is_default: bool
    state: Literal["trying", "ready", "failed"]
    note: str | None
    problem: str | None  # a sentence
    # this month
    requests: int
    tokens_in: int
    tokens_out: int
