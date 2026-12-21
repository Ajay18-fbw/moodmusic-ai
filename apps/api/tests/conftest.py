from __future__ import annotations

import os
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from moodmusic_api.core.config import Environment, Settings
from moodmusic_api.main import create_app

# Port 9 (discard) on localhost: nothing listens there, so connections are refused at once.
UNREACHABLE_DB_URL = "postgresql+asyncpg://nobody:nothing@127.0.0.1:9/none"


def make_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "database_url": SecretStr(UNREACHABLE_DB_URL),
        "environment": Environment.TEST,
        "log_json": True,
        "db_connect_timeout_seconds": 1.0,
    }
    values.update(overrides)
    return Settings(**values)  # type: ignore[arg-type]


@pytest.fixture
def settings() -> Settings:
    return make_settings()


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings), raise_server_exceptions=False) as test_client:
        yield test_client


@pytest.fixture
def test_database_url() -> str:
    url = os.environ.get("MM_TEST_DATABASE_URL", "").strip()
    if not url:
        pytest.skip("MM_TEST_DATABASE_URL is not set")
    return url
