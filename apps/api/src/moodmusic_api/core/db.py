"""Database engine, sessions and readiness checks (async SQLAlchemy over asyncpg)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, InterfaceError, OperationalError, ProgrammingError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, create_async_engine

from moodmusic_api.core.config import Settings
from moodmusic_api.core.errors import ServiceUnavailableError

# apps/api/migrations (this file is apps/api/src/moodmusic_api/core/db.py)
MIGRATIONS_DIR = Path(__file__).resolve().parents[3] / "migrations"


def create_engine(settings: Settings) -> AsyncEngine:
    return create_async_engine(
        settings.database_url.get_secret_value(),
        pool_size=settings.db_pool_size,
        pool_pre_ping=True,
        hide_parameters=True,  # they can hold emails and mood values, and errors are logged
        connect_args={"timeout": settings.db_connect_timeout_seconds},
    )


@asynccontextmanager
async def transaction(engine: AsyncEngine) -> AsyncIterator[AsyncConnection]:
    """One transaction. An unreachable database becomes a 503 problem response."""
    try:
        async with engine.begin() as conn:
            yield conn
    except (OSError, TimeoutError, OperationalError, InterfaceError) as exc:
        raise ServiceUnavailableError("The database is not reachable right now.") from exc


def expected_migration_head() -> str | None:
    """The newest Alembic revision in the code base (what the database should be at)."""
    config = Config()
    config.set_main_option("script_location", str(MIGRATIONS_DIR))
    return ScriptDirectory.from_config(config).get_current_head()


async def check_database(engine: AsyncEngine) -> dict[str, str]:
    """Return named check results ("ok" or a short, non-sensitive reason)."""
    checks: dict[str, str] = {}
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
            checks["database"] = "ok"
            try:
                current = (
                    await conn.execute(text("SELECT version_num FROM alembic_version"))
                ).scalar_one_or_none()
            except ProgrammingError:
                current = None
    except (OSError, OperationalError, DBAPIError, TimeoutError):
        checks["database"] = "unreachable"
        return checks

    head = expected_migration_head()
    checks["migrations"] = "ok" if current == head else "pending"
    return checks
