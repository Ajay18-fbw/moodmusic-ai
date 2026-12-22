"""Migration round-trip against a real PostgreSQL (DATABASE_SCHEMA.md section 12).

Runs only when MM_TEST_DATABASE_URL points at a disposable database (CI provides one).
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from moodmusic_api.core.config import Environment, Settings
from moodmusic_api.core.db import MIGRATIONS_DIR, expected_migration_head
from moodmusic_api.main import create_app

pytestmark = pytest.mark.db


def _alembic_config(url: str) -> Config:
    config = Config(str(MIGRATIONS_DIR.parent / "alembic.ini"))
    config.set_main_option("script_location", str(MIGRATIONS_DIR))
    config.attributes["database_url"] = url
    config.attributes["skip_logging_config"] = True
    return config


def _query(url: str, *statements: str) -> list[Any]:
    """Run statements in one transaction and return the rows of the last one."""

    async def run() -> list[Any]:
        engine = create_async_engine(url)
        try:
            async with engine.begin() as conn:
                result = None
                for sql in statements:
                    result = await conn.execute(text(sql))
                return list(result.all()) if result is not None and result.returns_rows else []
        finally:
            await engine.dispose()

    return asyncio.run(run())


@pytest.fixture
def migrated(test_database_url: str) -> Iterator[str]:
    config = _alembic_config(test_database_url)
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    yield test_database_url
    command.downgrade(config, "base")


def test_upgrade_downgrade_upgrade_round_trip(migrated: str) -> None:
    config = _alembic_config(migrated)
    command.downgrade(config, "-1")
    command.upgrade(config, "head")
    assert _query(migrated, "SELECT version_num FROM alembic_version") == [
        (expected_migration_head(),)
    ]


def test_extensions_and_schemas_exist(migrated: str) -> None:
    extensions = {row[0] for row in _query(migrated, "SELECT extname FROM pg_extension")}
    assert {"vector", "pg_trgm", "citext", "pgcrypto"} <= extensions
    schemas = {row[0] for row in _query(migrated, "SELECT nspname FROM pg_namespace")}
    assert {"identity", "catalog", "intel", "wellbeing", "activity", "reco", "ops"} <= schemas


def test_reference_seeds_are_present_and_correct(migrated: str) -> None:
    licenses = {
        row[0]: row[1:]
        for row in _query(
            migrated,
            "SELECT code, allows_commercial, requires_attribution, share_alike, no_derivatives "
            "FROM catalog.licenses",
        )
    }
    assert len(licenses) == 31
    assert licenses["CC0-1.0"] == (True, False, False, False)
    assert licenses["CC-BY-NC-SA-3.0"] == (False, True, True, False)
    assert licenses["CC-BY-ND-4.0"] == (True, True, False, True)
    assert licenses["CC-BY-NC-SA-2.0"] == (False, True, True, False)
    assert licenses["CC-BY-NC-ND-1.0"] == (False, True, False, True)

    config = _query(
        migrated, "SELECT config FROM reco.algorithm_versions WHERE version = 'hybrid-1.0.0'"
    )
    assert config[0][0]["weights"]["mood_fit"] == 0.35


def test_feature_flags_updated_at_trigger(migrated: str) -> None:
    rows = _query(
        migrated,
        "INSERT INTO ops.feature_flags (key, updated_at) VALUES ('test_flag', now() - interval '1 day')",
        "UPDATE ops.feature_flags SET enabled = true WHERE key = 'test_flag'",
        "SELECT updated_at > now() - interval '1 hour' FROM ops.feature_flags WHERE key = 'test_flag'",
    )
    assert rows == [(True,)]


def test_readyz_is_ready_when_migrated(migrated: str) -> None:
    settings = Settings(database_url=SecretStr(migrated), environment=Environment.TEST)
    with TestClient(create_app(settings)) as client:
        response = client.get("/api/v1/readyz")
    assert response.status_code == 200
    assert response.json() == {"status": "ready", "checks": {"database": "ok", "migrations": "ok"}}


def test_readyz_reports_pending_migrations(test_database_url: str) -> None:
    command.downgrade(_alembic_config(test_database_url), "base")
    settings = Settings(database_url=SecretStr(test_database_url), environment=Environment.TEST)
    with TestClient(create_app(settings), raise_server_exceptions=False) as client:
        response = client.get("/api/v1/readyz")
    assert response.status_code == 503
    assert response.json()["checks"] == {"database": "ok", "migrations": "pending"}
