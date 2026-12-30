"""Storage for users and refresh sessions (identity schema)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncConnection

from moodmusic_api.modules.identity.tables import auth_sessions, consents, users
from moodmusic_api.modules.identity.tables import current_consents as current_consents_view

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
    deletion_requested_at: datetime | None


@dataclass(frozen=True, slots=True)
class AccountDetails:
    """What an export shows about the account itself."""

    id: UUID
    email: str
    display_name: str | None
    timezone: str
    age_confirmed_at: datetime
    email_verified_at: datetime | None
    onboarding_completed_at: datetime | None
    created_at: datetime


@dataclass(frozen=True, slots=True)
class SignInRecord:
    """One sign-in on one device, however often its token was renewed."""

    device: str | None
    signed_in_at: datetime
    last_renewed_at: datetime
    expires_at: datetime
    ended_at: datetime | None
    end_reason: str | None


@dataclass(frozen=True, slots=True)
class RefreshSession:
    id: UUID
    user_id: UUID
    family_id: UUID
    family_started_at: datetime
    expires_at: datetime
    rotated_at: datetime | None
    revoked_at: datetime | None


@dataclass(frozen=True, slots=True)
class ConsentRecord:
    purpose: str
    granted: bool
    policy_version: str
    decided_at: datetime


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


async def set_pending_deletion(conn: AsyncConnection, user_id: UUID, since: datetime) -> None:
    await conn.execute(
        sa.update(users)
        .where(users.c.id == user_id)
        .values(status="pending_deletion", deletion_requested_at=since)
    )


async def set_active(conn: AsyncConnection, user_id: UUID) -> None:
    await conn.execute(
        sa.update(users)
        .where(users.c.id == user_id)
        .values(status="active", deletion_requested_at=None)
    )


async def delete_user(conn: AsyncConnection, user_id: UUID) -> None:
    """Every table of personal data references the user with ON DELETE CASCADE."""
    await conn.execute(sa.delete(users).where(users.c.id == user_id))


async def get_details(conn: AsyncConnection, user_id: UUID) -> AccountDetails | None:
    c = users.c
    row = (
        await conn.execute(
            sa.select(
                c.id,
                c.email,
                c.display_name,
                c.timezone,
                c.age_confirmed_at,
                c.email_verified_at,
                c.onboarding_completed_at,
                c.created_at,
            ).where(c.id == user_id, c.status == "active")
        )
    ).one_or_none()
    return AccountDetails(**row._mapping) if row else None


async def list_sign_ins(conn: AsyncConnection, user_id: UUID) -> list[SignInRecord]:
    c = auth_sessions.c
    signed_in_at = sa.func.min(c.family_started_at).label("signed_in_at")
    rows = await conn.execute(
        sa.select(
            sa.func.max(c.user_agent_summary).label("device"),
            signed_in_at,
            sa.func.max(c.issued_at).label("last_renewed_at"),
            sa.func.max(c.expires_at).label("expires_at"),
            sa.func.max(c.revoked_at).label("ended_at"),
            sa.func.max(c.revoke_reason).label("end_reason"),
        )
        .where(c.user_id == user_id)
        .group_by(c.family_id)
        .order_by(signed_in_at)
    )
    return [SignInRecord(**row._mapping) for row in rows]


async def complete_onboarding(conn: AsyncConnection, user_id: UUID) -> None:
    """Keeps the first date."""
    done_at = sa.func.coalesce(users.c.onboarding_completed_at, sa.func.now())
    await conn.execute(
        sa.update(users).where(users.c.id == user_id).values(onboarding_completed_at=done_at)
    )


async def add_consent(conn: AsyncConnection, values: dict[str, Any]) -> None:
    await conn.execute(sa.insert(consents).values(values))


async def current_consents(conn: AsyncConnection, user_id: UUID) -> dict[str, ConsentRecord]:
    """The latest answer for each purpose the user was asked about."""
    rows = await conn.execute(
        sa.select(current_consents_view).where(current_consents_view.c.user_id == user_id)
    )
    return {row.purpose: _to_consent(row) for row in rows}


async def list_consents(conn: AsyncConnection, user_id: UUID) -> list[ConsentRecord]:
    rows = await conn.execute(
        sa.select(consents).where(consents.c.user_id == user_id).order_by(consents.c.id)
    )
    return [_to_consent(row) for row in rows]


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


async def revoke_all(conn: AsyncConnection, user_id: UUID, reason: str) -> None:
    await conn.execute(
        sa.update(auth_sessions)
        .where(auth_sessions.c.user_id == user_id, auth_sessions.c.revoked_at.is_(None))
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


def _to_consent(row: sa.Row[Any]) -> ConsentRecord:
    return ConsentRecord(
        purpose=row.purpose,
        granted=row.granted,
        policy_version=row.policy_version,
        decided_at=row.created_at,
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
        deletion_requested_at=row.deletion_requested_at,
    )
