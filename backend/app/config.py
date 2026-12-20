"""Application settings, read from environment variables (or backend/.env locally).

Nothing secret is hard-coded here: every credential comes from the environment.
"""
from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = BACKEND_DIR.parent
SDK_PATH = REPO_DIR / "sdk" / "zlens.js"
FRONTEND_DIST = REPO_DIR / "frontend" / "dist"  # built React dashboard (npm run build)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str
    jwt_secret: str = Field(min_length=32)
    jwt_expire_days: int = 7
    cookie_name: str = "zlens_session"
    cookie_secure: bool = True

    public_base_url: str = ""

    reviewer_email: str = ""
    reviewer_password: str = ""

    ai_api_key: str = ""
    ai_model: str = ""

    @field_validator("database_url")
    @classmethod
    def use_psycopg3_driver(cls, url: str) -> str:
        """Neon gives `postgresql://...`; SQLAlchemy needs to be told to use psycopg 3."""
        for prefix in ("postgres://", "postgresql://"):
            if url.startswith(prefix):
                return "postgresql+psycopg://" + url[len(prefix):]
        return url

    @field_validator("public_base_url")
    @classmethod
    def strip_trailing_slash(cls, url: str) -> str:
        return url.rstrip("/")


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
