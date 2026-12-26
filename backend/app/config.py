from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Read from the environment. `make setup` creates the values."""

    database_url: str
    secret_key: str = Field(min_length=32, repr=False)
    browser_url: str = Field(default="", repr=False)  # contains the browser's key. Only the checker has it
    pictures_folder: Path = Path("/data/pictures")


@lru_cache
def get_settings() -> Settings:
    return Settings()
