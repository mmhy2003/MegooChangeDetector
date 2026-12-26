from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Read from the environment. `make setup` creates the values."""

    database_url: str
    secret_key: str = Field(min_length=32, repr=False)


@lru_cache
def get_settings() -> Settings:
    return Settings()
