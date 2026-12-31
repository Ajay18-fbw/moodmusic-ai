"""Storage for likes and the log of explicit feedback (activity schema)."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncConnection

from moodmusic_api.modules.feedback.items import ItemRef

_ratings = sa.Table(
    "track_ratings",
    sa.MetaData(),
    sa.Column("id", sa.BigInteger(), primary_key=True),
    sa.Column("user_id", sa.Uuid()),
    sa.Column("track_id", sa.Uuid()),
    sa.Column("song_mbid", sa.Uuid()),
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
    sa.Column("song_mbid", sa.Uuid()),
    sa.Column("type", sa.Text()),
    sa.Column("created_at", sa.DateTime(timezone=True)),
    schema="activity",
)


async def add_event(conn: AsyncConnection, user_id: UUID, item: ItemRef, kind: str) -> None:
    await conn.execute(sa.insert(_events).values(user_id=user_id, type=kind, **item.columns))


async def set_rating(conn: AsyncConnection, user_id: UUID, item: ItemRef, rating: int) -> bool:
    """False if the item already had this rating."""
    statement = insert(_ratings).values(user_id=user_id, rating=rating, **item.columns)
    result = await conn.execute(
        statement.on_conflict_do_update(
            index_elements=["user_id", *item.columns],
            set_={"rating": rating, "updated_at": sa.func.now()},
            where=_ratings.c.rating != rating,
        )
    )
    return result.rowcount == 1


async def delete_rating(conn: AsyncConnection, user_id: UUID, item: ItemRef) -> int | None:
    """The rating that was there."""
    rating: int | None = await conn.scalar(
        sa.delete(_ratings).filter_by(user_id=user_id, **item.columns).returning(_ratings.c.rating)
    )
    return rating


async def list_ratings(
    conn: AsyncConnection,
    user_id: UUID,
    *,
    rating: int | None = None,
    limit: int | None = None,
    offset: int = 0,
) -> Sequence[tuple[ItemRef, int, datetime]]:
    """The latest change first."""
    c = _ratings.c
    query = (
        sa.select(c.track_id, c.song_mbid, c.rating, c.updated_at)
        .where(c.user_id == user_id)
        .order_by(c.updated_at.desc(), c.id.desc())
        .limit(limit)
        .offset(offset)
    )
    if rating is not None:
        query = query.where(c.rating == rating)
    return [
        (ItemRef.of(row.track_id, row.song_mbid), row.rating, row.updated_at)
        for row in await conn.execute(query)
    ]


async def list_events(
    conn: AsyncConnection, user_id: UUID
) -> Sequence[tuple[ItemRef, str, datetime]]:
    c = _events.c
    rows = await conn.execute(
        sa.select(c.track_id, c.song_mbid, c.type, c.created_at)
        .where(c.user_id == user_id)
        .order_by(c.id)
    )
    return [(ItemRef.of(row.track_id, row.song_mbid), row.type, row.created_at) for row in rows]
