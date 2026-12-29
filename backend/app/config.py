from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Read from the environment. `make setup` creates the values."""

    database_url: str
    secret_key: str = Field(default="", repr=False)  # only the API needs it
    encryption_key: str = Field(default="", repr=False)  # see vault.py
    browser_url: str = Field(default="", repr=False)  # contains the browser's key. Only the checker has it
    telegram_address: str = "https://api.telegram.org"
    api_address: str = "http://api:8000"  # for the checker
    solver_address: str = "http://flaresolverr:8191"
    ai_address: str = "http://ai:8400"
    fetcher_address: str = "http://fetcher:8500"
    compose_profiles: str = ""  # with "cloudflare" in it, FlareSolverr is on
    push_allow_http: bool = False  # only for tests
    pictures_folder: Path = Path("/data/pictures")


@lru_cache
def get_settings() -> Settings:
    return Settings()
