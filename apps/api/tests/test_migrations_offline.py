"""Offline (`alembic upgrade head --sql`) rendering, so migrations can be reviewed as SQL.

Needs no database: Alembic only uses the URL to pick the PostgreSQL dialect.
"""

from __future__ import annotations

import io

from alembic import command
from alembic.config import Config

from moodmusic_api.core.db import MIGRATIONS_DIR

PLACEHOLDER_URL = "postgresql+asyncpg://reviewer@localhost/offline"


def _render(destination: str = "head", *, downgrade_from: str | None = None) -> str:
    buffer = io.StringIO()
    config = Config(str(MIGRATIONS_DIR.parent / "alembic.ini"), output_buffer=buffer)
    config.set_main_option("script_location", str(MIGRATIONS_DIR))
    config.attributes["database_url"] = PLACEHOLDER_URL
    config.attributes["skip_logging_config"] = True
    if downgrade_from is None:
        command.upgrade(config, destination, sql=True)
    else:
        command.downgrade(config, f"{downgrade_from}:{destination}", sql=True)
    return buffer.getvalue()


def test_upgrade_renders_as_reviewable_sql() -> None:
    sql = _render()
    assert 'CREATE EXTENSION IF NOT EXISTS "vector"' in sql
    assert "CREATE SCHEMA IF NOT EXISTS wellbeing" in sql
    assert "INSERT INTO catalog.licenses" in sql
    assert "'CC-BY-NC-SA-3.0'" in sql
    assert "INSERT INTO reco.algorithm_versions" in sql
    assert "AS JSONB" in sql
    assert '"mood_fit": 0.35' in sql


def test_downgrade_renders_as_sql() -> None:
    sql = _render("base", downgrade_from="head")
    assert "DROP SCHEMA IF EXISTS wellbeing" in sql
