"""Typed settings, read only from environment variables (12-factor).

Every variable is listed in `.env.example`. A required value that is missing makes
start-up fail immediately with a clear error, instead of failing later at runtime.
"""

from __future__ import annotations

from enum import StrEnum
from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from moodmusic_api import __version__


class Environment(StrEnum):
    DEVELOPMENT = "development"
    TEST = "test"
    STAGING = "staging"
    PRODUCTION = "production"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="MM_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    environment: Environment = Environment.DEVELOPMENT
    version: str = __version__
    git_sha: str = "unknown"

    # Required. Contains a password, so it is a SecretStr and never logged or repr'd.
    database_url: SecretStr
    db_pool_size: int = Field(default=5, ge=1, le=50)
    db_connect_timeout_seconds: float = Field(default=3.0, gt=0, le=30)

    # Needed only by the catalogue import. Personal to the account holder, so treated as a secret.
    jamendo_client_id: SecretStr | None = None

    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    log_json: bool = True

    # Default request-body limit (API_SPECIFICATION.md section 7).
    max_body_bytes: int = Field(default=64 * 1024, ge=1024)

    @field_validator("database_url")
    @classmethod
    def _async_postgres_only(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().startswith("postgresql+asyncpg://"):
            raise ValueError("MM_DATABASE_URL must use the postgresql+asyncpg:// scheme")
        return value

    @field_validator("jamendo_client_id", mode="before")
    @classmethod
    def _blank_client_id_is_unset(cls, value: object) -> object:
        return (value.strip() or None) if isinstance(value, str) else value

    @field_validator("git_sha")
    @classmethod
    def _blank_sha_is_unknown(cls, value: str) -> str:
        return value.strip() or "unknown"

    @property
    def is_production_like(self) -> bool:
        return self.environment in {Environment.STAGING, Environment.PRODUCTION}

    @property
    def docs_enabled(self) -> bool:
        """Interactive API docs are for local development and tests only."""
        return not self.is_production_like


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()  # values come from the environment
