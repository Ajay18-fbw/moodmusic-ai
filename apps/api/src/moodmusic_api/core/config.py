"""Typed settings, read only from environment variables (12-factor).

Every variable is listed in `.env.example`. A required value that is missing makes
start-up fail immediately with a clear error, instead of failing later at runtime.
"""

from __future__ import annotations

import re
from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from moodmusic_api import __version__

# A contact URL or an email address, with nothing that could break out of the header comment.
_CONTACT_RE = re.compile(r"(https?://[^\s()<>]+|[^\s()<>@]+@[^\s()<>@]+\.[^\s()<>@]+)")

_ORIGIN_RE = re.compile(r"https?://[a-z0-9.-]+(:[0-9]+)?")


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

    # Lets song pages find videos to play. Without it they say that this is not set up.
    youtube_api_key: SecretStr | None = None

    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    log_json: bool = True

    # Default request-body limit (API_SPECIFICATION.md section 7).
    max_body_bytes: int = Field(default=64 * 1024, ge=1024)

    # Signs access tokens. Required in staging and production; a local copy without one makes a
    # random key at each start. During a rotation the old key moves to `jwt_previous_secret`.
    jwt_secret: SecretStr | None = None
    jwt_previous_secret: SecretStr | None = None
    # Turns user IDs into pseudonyms in audit events. Required in staging and production.
    pseudonym_key: SecretStr | None = None
    # Encrypts the notes of check-ins. Required in staging and production; without it, a local copy
    # does not offer notes. A changed key without the old one here makes old notes unreadable.
    notes_key: SecretStr | None = None
    notes_previous_key: SecretStr | None = None
    # Where the browser opens the app, such as https://app.example. Cookie endpoints accept only
    # this origin. Required in staging and production; locally the Host header is used instead.
    app_origin: str | None = None

    # Opens catalogue and song endpoints without sign-in. Refused in staging and production.
    dev_open_catalogue: bool = False

    # Sent in the User-Agent, as MusicBrainz requires. Without it no request is made.
    musicbrainz_contact: str | None = Field(default=None, max_length=200, repr=False)
    # Shared by every MusicBrainz request of this process. The published limit is 1 per second.
    musicbrainz_min_interval_seconds: float = Field(default=1.1, ge=1.0, le=60)

    # Search file built by `mm-ml spike song-index`. Without it, searches go to MusicBrainz.
    song_index: Path | None = None

    @field_validator("song_index", mode="before")
    @classmethod
    def _blank_song_index_is_unset(cls, value: object) -> object:
        return (value.strip() or None) if isinstance(value, str) else value

    @field_validator("musicbrainz_contact")
    @classmethod
    def _contact_is_url_or_email(cls, value: str | None) -> str | None:
        contact = (value or "").strip()
        if not contact:
            return None
        if not contact.isascii() or not _CONTACT_RE.fullmatch(contact):
            raise ValueError("MM_MUSICBRAINZ_CONTACT must be a URL or an email address")
        return contact

    @model_validator(mode="after")
    def _open_catalogue_is_local_only(self) -> Settings:
        if self.dev_open_catalogue and self.is_production_like:
            raise ValueError("MM_DEV_OPEN_CATALOGUE is not allowed in staging or production")
        return self

    @model_validator(mode="after")
    def _production_needs_auth_settings(self) -> Settings:
        if self.is_production_like:
            for name in ("jwt_secret", "pseudonym_key", "notes_key", "app_origin"):
                if getattr(self, name) is None:
                    raise ValueError(f"MM_{name.upper()} is required in staging and production")
            if not str(self.app_origin).startswith("https://"):
                raise ValueError("MM_APP_ORIGIN must use https in staging and production")
        return self

    @field_validator(
        "jwt_secret", "jwt_previous_secret", "pseudonym_key", "notes_key", "notes_previous_key"
    )
    @classmethod
    def _keys_are_long(cls, value: SecretStr | None) -> SecretStr | None:
        if value is not None and len(value.get_secret_value()) < 32:
            raise ValueError("must be at least 32 characters")
        return value

    @field_validator("app_origin")
    @classmethod
    def _origin_only(cls, value: str | None) -> str | None:
        if value is not None and not _ORIGIN_RE.fullmatch(value):
            raise ValueError("MM_APP_ORIGIN must look like https://app.example, without a path")
        return value

    @field_validator("database_url")
    @classmethod
    def _async_postgres_only(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().startswith("postgresql+asyncpg://"):
            raise ValueError("MM_DATABASE_URL must use the postgresql+asyncpg:// scheme")
        return value

    @field_validator(
        "jamendo_client_id",
        "youtube_api_key",
        "jwt_secret",
        "jwt_previous_secret",
        "pseudonym_key",
        "notes_key",
        "notes_previous_key",
        "app_origin",
        mode="before",
    )
    @classmethod
    def _blank_is_unset(cls, value: object) -> object:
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
