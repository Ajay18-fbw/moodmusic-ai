"""Storage for users and refresh sessions (identity schema)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncConnection

from moodmusic_api.modules.identity.tables import auth_sessions, users

SESSION_ROWS_KEPT_FOR = timedelta(days=30)


@dataclass(frozen=True, slots=True)
class User:
    id: UUID
    email: str
    display_name: str | None
    timezone: str
    role: str
    status: str
    onboarding_completed: bool


@dataclass(frozen=True, slots=True)
class RefreshSession:
    id: UUID
    user_id: UUID
    family_id: UUID
    family_started_at: datetime
    expires_at: datetime
    rotated_at: datetime | None
    revoked_at: datetime | None


async def add_user(conn: AsyncConnection, values: dict[str, Any]) -> User | None:
    """None if the email is taken."""
    row = (
        await conn.execute(
            insert(users)
            .values(values)
            .on_conflict_do_nothing(index_elements=["email"])
            .returning(users)
        )
    ).one_or_none()
    return _to_user(row) if row else None


async def find_credentials(conn: AsyncConnection, email: str) -> tuple[User, str] | None:
    row = (await conn.execute(sa.select(users).where(users.c.email == email))).one_or_none()
    return (_to_user(row), row.password_hash) if row else None


async def get_user(conn: AsyncConnection, user_id: UUID, *, lock: bool = False) -> User | None:
    query = sa.select(users).where(users.c.id == user_id)
    if lock:
        query = query.with_for_update(key_share=True)
    row = (await conn.execute(query)).one_or_none()
    return _to_user(row) if row else None


async def set_password_hash(conn: AsyncConnection, user_id: UUID, password_hash: str) -> None:
    await conn.execute(
        sa.update(users).where(users.c.id == user_id).values(password_hash=password_hash)
    )


async def add_session(conn: AsyncConnection, values: dict[str, Any]) -> None:
    await conn.execute(sa.insert(auth_sessions).values(values))


async def find_session(conn: AsyncConnection, token_hash: bytes) -> RefreshSession | None:
    c = auth_sessions.c
    row = (
        await conn.execute(
            sa.select(
                c.id,
                c.user_id,
                c.family_id,
                c.family_started_at,
                c.expires_at,
                c.rotated_at,
                c.revoked_at,
            ).where(c.refresh_token_hash == token_hash)
        )
    ).one_or_none()
    return RefreshSession(**row._mapping) if row else None


async def mark_rotated(conn: AsyncConnection, session_id: UUID) -> None:
    await conn.execute(
        sa.update(auth_sessions)
        .where(auth_sessions.c.id == session_id)
        .values(rotated_at=sa.func.now())
    )


async def revoke_family(conn: AsyncConnection, family_id: UUID, reason: str) -> None:
    await conn.execute(
        sa.update(auth_sessions)
        .where(auth_sessions.c.family_id == family_id, auth_sessions.c.revoked_at.is_(None))
        .values(revoked_at=sa.func.now(), revoke_reason=reason)
    )


async def delete_old_sessions(conn: AsyncConnection, user_id: UUID) -> None:
    c = auth_sessions.c
    limit = sa.func.now() - SESSION_ROWS_KEPT_FOR
    await conn.execute(
        sa.delete(auth_sessions).where(
            c.user_id == user_id, sa.or_(c.expires_at < limit, c.revoked_at < limit)
        )
    )


def _to_user(row: sa.Row[Any]) -> User:
    return User(
        id=row.id,
        email=row.email,
        display_name=row.display_name,
        timezone=row.timezone,
        role=row.role,
        status=row.status,
        onboarding_completed=row.onboarding_completed_at is not None,
    )
