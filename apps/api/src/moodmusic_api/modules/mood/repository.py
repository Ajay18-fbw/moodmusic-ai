"""Storage for check-ins (wellbeing schema). Every function is limited to one user's rows."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.ext.asyncio import AsyncConnection

_checkins = sa.Table(
    "mood_checkins",
    sa.MetaData(),
    sa.Column("id", sa.Uuid(), primary_key=True),
    sa.Column("user_id", sa.Uuid()),
    sa.Column("valence", sa.Double()),
    sa.Column("arousal", sa.Double()),
    sa.Column("energy", sa.SmallInteger()),
    sa.Column("stress", sa.SmallInteger()),
    sa.Column("focus", sa.SmallInteger()),
    sa.Column("labels", ARRAY(sa.Text())),
    sa.Column("note_ciphertext", sa.LargeBinary()),
    sa.Column("note_key_id", sa.Text()),
    sa.Column("desired_goal", sa.Text()),
    sa.Column("desired_valence", sa.Double()),
    sa.Column("desired_arousal", sa.Double()),
    sa.Column("activity", sa.Text()),
    sa.Column("created_at", sa.DateTime(timezone=True)),
    schema="wellbeing",
)


@dataclass(frozen=True, slots=True)
class CheckinRow:
    id: UUID
    user_id: UUID
    valence: float
    arousal: float
    energy: int | None
    stress: int | None
    focus: int | None
    labels: list[str]
    note_ciphertext: bytes | None
    note_key_id: str | None
    desired_goal: str | None
    desired_valence: float | None
    desired_arousal: float | None
    activity: str | None
    created_at: datetime


async def add_checkin(conn: AsyncConnection, values: dict[str, Any]) -> CheckinRow:
    row = (await conn.execute(sa.insert(_checkins).values(values).returning(*_checkins.c))).one()
    return CheckinRow(**row._mapping)


async def update_checkin(
    conn: AsyncConnection, user_id: UUID, checkin_id: UUID, values: dict[str, Any]
) -> CheckinRow | None:
    c = _checkins.c
    row = (
        await conn.execute(
            sa.update(_checkins)
            .where(c.id == checkin_id, c.user_id == user_id)
            .values(values)
            .returning(*c)
        )
    ).one_or_none()
    return CheckinRow(**row._mapping) if row else None


async def get_checkin(conn: AsyncConnection, user_id: UUID, checkin_id: UUID) -> CheckinRow | None:
    c = _checkins.c
    row = (
        await conn.execute(sa.select(_checkins).where(c.id == checkin_id, c.user_id == user_id))
    ).one_or_none()
    return CheckinRow(**row._mapping) if row else None


async def list_checkins(
    conn: AsyncConnection,
    user_id: UUID,
    *,
    since: datetime | None = None,
    until: datetime | None = None,
    before_id: UUID | None = None,
    limit: int | None = None,
) -> list[CheckinRow]:
    """Newest first. `until` is not included."""
    c = _checkins.c
    query = sa.select(_checkins).where(c.user_id == user_id).order_by(c.id.desc()).limit(limit)
    if since is not None:
        query = query.where(c.created_at >= since)
    if until is not None:
        query = query.where(c.created_at < until)
    if before_id is not None:
        query = query.where(c.id < before_id)
    return [CheckinRow(**row._mapping) for row in await conn.execute(query)]


async def delete_checkin(conn: AsyncConnection, user_id: UUID, checkin_id: UUID) -> bool:
    c = _checkins.c
    result = await conn.execute(
        sa.delete(_checkins).where(c.id == checkin_id, c.user_id == user_id)
    )
    return result.rowcount == 1


async def delete_all_checkins(conn: AsyncConnection, user_id: UUID) -> None:
    await conn.execute(sa.delete(_checkins).where(_checkins.c.user_id == user_id))
