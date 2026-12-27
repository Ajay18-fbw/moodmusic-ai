"""Storage for song mood ratings (activity schema)."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncConnection

_ratings = sa.Table(
    "song_mood_ratings",
    sa.MetaData(),
    sa.Column("user_id", sa.Uuid(), primary_key=True),
    sa.Column("song_mbid", sa.Uuid(), primary_key=True),
    sa.Column("mood", sa.Text()),
    sa.Column("data_origin", sa.Text()),
    sa.Column("created_at", sa.DateTime(timezone=True)),
    sa.Column("updated_at", sa.DateTime(timezone=True)),
    schema="activity",
)


async def count_moods(conn: AsyncConnection, song_mbids: Sequence[UUID]) -> dict[str, int]:
    """Ratings by mood. A listener counts once, even if they rated two recordings now merged."""
    newest_first = sa.func.row_number().over(
        partition_by=_ratings.c.user_id, order_by=_ratings.c.updated_at.desc()
    )
    ranked = (
        sa.select(_ratings.c.mood, newest_first.label("position"))
        .where(_ratings.c.song_mbid.in_(song_mbids), _ratings.c.data_origin == "real")
        .subquery()
    )
    rows = await conn.execute(
        sa.select(ranked.c.mood, sa.func.count().label("ratings"))
        .where(ranked.c.position == 1)
        .group_by(ranked.c.mood)
    )
    return {row.mood: row.ratings for row in rows}


async def get_mood(conn: AsyncConnection, user_id: UUID, song_mbids: Sequence[UUID]) -> str | None:
    mood: str | None = await conn.scalar(
        sa.select(_ratings.c.mood)
        .where(_ratings.c.user_id == user_id, _ratings.c.song_mbid.in_(song_mbids))
        .order_by(_ratings.c.updated_at.desc())
        .limit(1)
    )
    return mood


async def list_ratings(conn: AsyncConnection, user_id: UUID) -> Sequence[sa.Row[Any]]:
    return (
        await conn.execute(
            sa.select(_ratings).where(_ratings.c.user_id == user_id).order_by(_ratings.c.created_at)
        )
    ).all()


async def set_mood(conn: AsyncConnection, user_id: UUID, song_mbid: UUID, mood: str) -> None:
    await conn.execute(
        insert(_ratings)
        .values(user_id=user_id, song_mbid=song_mbid, mood=mood)
        .on_conflict_do_update(index_elements=["user_id", "song_mbid"], set_={"mood": mood})
    )


async def delete_moods(conn: AsyncConnection, user_id: UUID, song_mbids: Sequence[UUID]) -> None:
    await conn.execute(
        sa.delete(_ratings).where(
            _ratings.c.user_id == user_id, _ratings.c.song_mbid.in_(song_mbids)
        )
    )
