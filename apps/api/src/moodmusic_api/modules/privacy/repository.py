"""Storage for deletion requests (ops schema). A finished request keeps only a pseudonym."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncConnection

from moodmusic_api.core.ids import uuid7

_requests = sa.Table(
    "data_requests",
    sa.MetaData(),
    sa.Column("id", sa.Uuid(), primary_key=True),
    sa.Column("user_id", sa.Uuid()),
    sa.Column("subject_ref", sa.Text()),
    sa.Column("type", sa.Text()),
    sa.Column("status", sa.Text()),
    sa.Column("requested_at", sa.DateTime(timezone=True)),
    sa.Column("scheduled_for", sa.DateTime(timezone=True)),
    sa.Column("completed_at", sa.DateTime(timezone=True)),
    schema="ops",
)


class RequestType(StrEnum):
    DELETION = "deletion"  # the whole account
    WELLBEING_DELETION = "wellbeing_deletion"  # only the check-ins


@dataclass(frozen=True, slots=True)
class DataRequest:
    type: str
    status: str
    requested_at: datetime
    scheduled_for: datetime | None
    completed_at: datetime | None


async def add_request(
    conn: AsyncConnection,
    kind: RequestType,
    *,
    user_id: UUID,
    subject_ref: str,
    scheduled_for: datetime,
) -> None:
    await conn.execute(
        sa.insert(_requests).values(
            id=uuid7(),
            user_id=user_id,
            subject_ref=subject_ref,
            type=kind.value,
            status="pending",
            scheduled_for=scheduled_for,
        )
    )


async def close_request(
    conn: AsyncConnection, kind: RequestType, user_id: UUID, *, status: str
) -> bool:
    """False if nothing was pending."""
    c = _requests.c
    result = await conn.execute(
        sa.update(_requests)
        .where(c.user_id == user_id, c.type == kind.value, c.status == "pending")
        .values(status=status, completed_at=sa.func.now())
    )
    return result.rowcount == 1


async def pending_until(conn: AsyncConnection, kind: RequestType, user_id: UUID) -> datetime | None:
    c = _requests.c
    due: datetime | None = await conn.scalar(
        sa.select(c.scheduled_for).where(
            c.user_id == user_id, c.type == kind.value, c.status == "pending"
        )
    )
    return due


async def users_due(conn: AsyncConnection, kind: RequestType) -> Sequence[UUID]:
    c = _requests.c
    return (
        (
            await conn.execute(
                sa.select(c.user_id)
                .where(
                    c.type == kind.value,
                    c.status == "pending",
                    c.scheduled_for <= sa.func.now(),
                    c.user_id.is_not(None),
                )
                .order_by(c.scheduled_for)
            )
        )
        .scalars()
        .all()
    )


async def list_requests(conn: AsyncConnection, user_id: UUID) -> list[DataRequest]:
    c = _requests.c
    rows = await conn.execute(
        sa.select(c.type, c.status, c.requested_at, c.scheduled_for, c.completed_at)
        .where(c.user_id == user_id)
        .order_by(c.requested_at)
    )
    return [DataRequest(**row._mapping) for row in rows]
