from __future__ import annotations

import pytest
from pydantic import SecretStr, ValidationError

from moodmusic_api.core.config import Environment, Settings

GOOD_URL = "postgresql+asyncpg://moodmusic:pa55word-value@localhost:5432/moodmusic"


def test_database_url_is_required(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MM_DATABASE_URL", raising=False)
    with pytest.raises(ValidationError, match="database_url"):
        Settings(_env_file=None)  # type: ignore[call-arg]


def test_reads_prefixed_environment_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MM_DATABASE_URL", GOOD_URL)
    monkeypatch.setenv("MM_ENVIRONMENT", "staging")
    monkeypatch.setenv("MM_GIT_SHA", "  ")
    monkeypatch.setenv("MM_JWT_SECRET", "j" * 32)
    monkeypatch.setenv("MM_PSEUDONYM_KEY", "p" * 32)
    monkeypatch.setenv("MM_NOTES_KEY", "n" * 32)
    monkeypatch.setenv("MM_APP_ORIGIN", "https://app.example")
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    assert settings.environment is Environment.STAGING
    assert settings.git_sha == "unknown"
    assert settings.docs_enabled is False


def test_only_async_postgres_urls_are_accepted() -> None:
    with pytest.raises(ValidationError, match="postgresql\\+asyncpg"):
        Settings(database_url=SecretStr("sqlite:///local.db"), _env_file=None)  # type: ignore[call-arg]


def test_password_never_appears_in_repr() -> None:
    settings = Settings(database_url=SecretStr(GOOD_URL), _env_file=None)  # type: ignore[call-arg]
    assert "pa55word-value" not in repr(settings)
    assert "pa55word-value" not in str(settings.model_dump())
