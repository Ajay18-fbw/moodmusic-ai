"""Storage for likes and the log of explicit feedback (activity schema)."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncConnection

_ratings = sa.Table(
    "track_ratings",
    sa.MetaData(),
    sa.Column("user_id", sa.Uuid(), primary_key=True),
    sa.Column("track_id", sa.Uuid(), primary_key=True),
    sa.Column("rating", sa.SmallInteger()),
    sa.Column("updated_at", sa.DateTime(timezone=True)),
    schema="activity",
)
_events = sa.Table(
    "feedback_events",
    sa.MetaData(),
    sa.Column("id", sa.BigInteger(), primary_key=True),
    sa.Column("user_id", sa.Uuid()),
    sa.Column("track_id", sa.Uuid()),
    sa.Column("type", sa.Text()),
    sa.Column("created_at", sa.DateTime(timezone=True)),
    schema="activity",
)


async def add_event(conn: AsyncConnection, user_id: UUID, track_id: UUID, kind: str) -> None:
    await conn.execute(sa.insert(_events).values(user_id=user_id, track_id=track_id, type=kind))


async def set_rating(conn: AsyncConnection, user_id: UUID, track_id: UUID, rating: int) -> bool:
    """False if the track already had this rating."""
    statement = insert(_ratings).values(user_id=user_id, track_id=track_id, rating=rating)
    result = await conn.execute(
        statement.on_conflict_do_update(
            index_elements=["user_id", "track_id"],
            set_={"rating": rating, "updated_at": sa.func.now()},
            where=_ratings.c.rating != rating,
        )
    )
    return result.rowcount == 1


async def delete_rating(conn: AsyncConnection, user_id: UUID, track_id: UUID) -> int | None:
    """The rating that was there."""
    c = _ratings.c
    rating: int | None = await conn.scalar(
        sa.delete(_ratings).where(c.user_id == user_id, c.track_id == track_id).returning(c.rating)
    )
    return rating


async def list_ratings(
    conn: AsyncConnection,
    user_id: UUID,
    *,
    rating: int | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> Sequence[sa.Row[Any, Any, Any]]:
    """The latest change first."""
    c = _ratings.c
    query = (
        sa.select(c.track_id, c.rating, c.updated_at)
        .where(c.user_id == user_id)
        .order_by(c.updated_at.desc(), c.track_id)
        .limit(limit)
        .offset(offset)
    )
    if rating is not None:
        query = query.where(c.rating == rating)
    return (await conn.execute(query)).all()


async def list_events(conn: AsyncConnection, user_id: UUID) -> Sequence[sa.Row[Any, Any, Any]]:
    c = _events.c
    return (
        await conn.execute(
            sa.select(c.track_id, c.type, c.created_at).where(c.user_id == user_id).order_by(c.id)
        )
    ).all()
