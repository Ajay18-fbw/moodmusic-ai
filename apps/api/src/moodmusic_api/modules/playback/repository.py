"""Storage for plays (activity schema). Every function is limited to one user's rows."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import AsyncConnection

_plays = sa.Table(
    "plays",
    sa.MetaData(),
    sa.Column("id", sa.BigInteger(), primary_key=True),
    sa.Column("user_id", sa.Uuid()),
    sa.Column("track_id", sa.Uuid()),
    sa.Column("song_mbid", sa.Uuid()),
    sa.Column("source_provider", sa.Text()),
    sa.Column("started_at", sa.DateTime(timezone=True)),
    sa.Column("ended_at", sa.DateTime(timezone=True)),
    sa.Column("ms_played", sa.Integer()),
    sa.Column("track_duration_ms", sa.Integer()),
    sa.Column("end_reason", sa.Text()),
    sa.Column("completed", sa.Boolean()),
    schema="activity",
)
_COLUMNS = [column for column in _plays.c if column.name not in ("user_id", "track_duration_ms")]


@dataclass(frozen=True, slots=True)
class PlayRow:
    id: int
    track_id: UUID | None
    song_mbid: UUID | None
    source_provider: str
    started_at: datetime
    ended_at: datetime | None
    ms_played: int | None
    end_reason: str | None
    completed: bool


async def add_play(conn: AsyncConnection, values: dict[str, Any]) -> PlayRow:
    row = (await conn.execute(sa.insert(_plays).values(values).returning(*_COLUMNS))).one()
    return PlayRow(**row._mapping)


async def update_play(
    conn: AsyncConnection, user_id: UUID, play_id: int, *, ms_played: int, end_reason: str | None
) -> bool:
    """False if the user has no such play of a track. Late or repeated reports do no harm."""
    c = _plays.c
    values: dict[str, Any] = {"ms_played": sa.func.greatest(c.ms_played, ms_played)}
    if end_reason is not None:
        values |= {"end_reason": end_reason, "ended_at": sa.func.now()}
    result = await conn.execute(
        sa.update(_plays)
        .where(c.id == play_id, c.user_id == user_id, c.track_id.is_not(None))
        .values(values)
    )
    return result.rowcount == 1


async def list_plays(
    conn: AsyncConnection,
    user_id: UUID,
    *,
    since: datetime | None = None,
    until: datetime | None = None,
    outcome: str | None = None,
    before_id: int | None = None,
    limit: int | None = None,
) -> list[PlayRow]:
    """Newest first. `until` is not included."""
    c = _plays.c
    query = sa.select(*_COLUMNS).where(c.user_id == user_id).order_by(c.id.desc()).limit(limit)
    if since is not None:
        query = query.where(c.started_at >= since)
    if until is not None:
        query = query.where(c.started_at < until)
    if outcome == "completed":
        query = query.where(c.completed)
    elif outcome == "skipped":
        query = query.where(c.end_reason == "skipped", ~c.completed)
    if before_id is not None:
        query = query.where(c.id < before_id)
    return [PlayRow(**row._mapping) for row in await conn.execute(query)]


async def delete_play(conn: AsyncConnection, user_id: UUID, play_id: int) -> bool:
    c = _plays.c
    result = await conn.execute(sa.delete(_plays).where(c.id == play_id, c.user_id == user_id))
    return result.rowcount == 1


async def delete_all_plays(conn: AsyncConnection, user_id: UUID) -> None:
    await conn.execute(sa.delete(_plays).where(_plays.c.user_id == user_id))
