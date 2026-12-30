"""Security audit events (ops schema). They hold a pseudonym, never a user ID or an email."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncConnection

from moodmusic_api.core.access_tokens import Pseudonyms

KEEP_FOR = timedelta(days=365)

_audit_events = sa.Table(
    "audit_events",
    sa.MetaData(),
    sa.Column("actor_ref", sa.Text()),
    sa.Column("action", sa.Text()),
    sa.Column("created_at", sa.DateTime(timezone=True)),
    schema="ops",
)


class AuditAction(StrEnum):
    LOGIN_SUCCESS = "login_success"
    LOGIN_FAILED = "login_failed"
    LOGOUT = "logout"
    REFRESH_REUSE_DETECTED = "refresh_reuse_detected"
    CONSENT_CHANGED = "consent_changed"
    EXPORT_COMPLETED = "export_completed"
    DELETION_REQUESTED = "deletion_requested"
    DELETION_CANCELLED = "deletion_cancelled"
    DELETION_COMPLETED = "deletion_completed"


@dataclass(frozen=True, slots=True)
class SecurityEvent:
    action: str
    happened_at: datetime


class AuditLog:
    def __init__(self, pseudonyms: Pseudonyms) -> None:
        self._pseudonyms = pseudonyms

    async def record(
        self, conn: AsyncConnection, action: AuditAction, user_id: UUID | None
    ) -> None:
        """Write in the caller's transaction, so the event and its cause are saved together."""
        actor_ref = self._pseudonyms.of(user_id) if user_id else None
        await conn.execute(
            sa.insert(_audit_events).values(actor_ref=actor_ref, action=action.value)
        )
        # No scheduler exists yet, so expired events are removed when a new one is written.
        await conn.execute(
            sa.delete(_audit_events).where(_audit_events.c.created_at < sa.func.now() - KEEP_FOR)
        )

    async def list_for(self, conn: AsyncConnection, user_id: UUID) -> list[SecurityEvent]:
        c = _audit_events.c
        rows = await conn.execute(
            sa.select(c.action, c.created_at)
            .where(c.actor_ref == self._pseudonyms.of(user_id))
            .order_by(c.created_at)
        )
        return [SecurityEvent(row.action, row.created_at) for row in rows]
