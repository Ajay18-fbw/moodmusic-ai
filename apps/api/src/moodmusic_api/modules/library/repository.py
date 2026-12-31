"""Storage for saved tracks and playlists (activity schema)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncConnection

_metadata = sa.MetaData(schema="activity")
_saved = sa.Table(
    "library_tracks",
    _metadata,
    sa.Column("user_id", sa.Uuid(), primary_key=True),
    sa.Column("track_id", sa.Uuid(), primary_key=True),
    sa.Column("saved_at", sa.DateTime(timezone=True)),
)
_playlists = sa.Table(
    "playlists",
    _metadata,
    sa.Column("id", sa.Uuid(), primary_key=True),
    sa.Column("user_id", sa.Uuid()),
    sa.Column("name", sa.Text()),
    sa.Column("description", sa.Text()),
    sa.Column("created_at", sa.DateTime(timezone=True)),
    sa.Column("updated_at", sa.DateTime(timezone=True)),
)
_entries = sa.Table(
    "playlist_tracks",
    _metadata,
    sa.Column("playlist_id", sa.Uuid(), primary_key=True),
    sa.Column("track_id", sa.Uuid(), primary_key=True),
    sa.Column("position", sa.Integer()),
    sa.Column("added_at", sa.DateTime(timezone=True)),
)


@dataclass(frozen=True, slots=True)
class PlaylistRow:
    id: UUID
    name: str
    description: str | None
    created_at: datetime
    updated_at: datetime
    track_count: int


@dataclass(frozen=True, slots=True)
class EntryRow:
    playlist_id: UUID
    track_id: UUID
    added_at: datetime


# ------------------------------------------------------------------ saved tracks
async def save_track(conn: AsyncConnection, user_id: UUID, track_id: UUID) -> bool:
    """False if it was saved already."""
    result = await conn.execute(
        insert(_saved).values(user_id=user_id, track_id=track_id).on_conflict_do_nothing()
    )
    return result.rowcount == 1


async def unsave_track(conn: AsyncConnection, user_id: UUID, track_id: UUID) -> bool:
    c = _saved.c
    result = await conn.execute(
        sa.delete(_saved).where(c.user_id == user_id, c.track_id == track_id)
    )
    return result.rowcount == 1


async def list_saved(
    conn: AsyncConnection, user_id: UUID, *, limit: int | None = None, offset: int = 0
) -> Sequence[sa.Row[Any, Any]]:
    """The last saved first."""
    c = _saved.c
    return (
        await conn.execute(
            sa.select(c.track_id, c.saved_at)
            .where(c.user_id == user_id)
            .order_by(c.saved_at.desc(), c.track_id)
            .limit(limit)
            .offset(offset)
        )
    ).all()


# ------------------------------------------------------------------ playlists
async def count_playlists(conn: AsyncConnection, user_id: UUID) -> int:
    query = sa.select(sa.func.count()).where(_playlists.c.user_id == user_id)
    return (await conn.execute(query)).scalar_one()


async def add_playlist(conn: AsyncConnection, values: dict[str, Any]) -> None:
    await conn.execute(sa.insert(_playlists).values(values))


async def list_playlists(
    conn: AsyncConnection, user_id: UUID, playlist_id: UUID | None = None
) -> list[PlaylistRow]:
    """The last changed first."""
    c = _playlists.c
    count = sa.select(sa.func.count()).where(_entries.c.playlist_id == c.id).scalar_subquery()
    query = (
        sa.select(
            c.id, c.name, c.description, c.created_at, c.updated_at, count.label("track_count")
        )
        .where(c.user_id == user_id)
        .order_by(c.updated_at.desc(), c.id)
    )
    if playlist_id is not None:
        query = query.where(c.id == playlist_id)
    return [PlaylistRow(**row._mapping) for row in await conn.execute(query)]


async def touch_playlist(
    conn: AsyncConnection, user_id: UUID, playlist_id: UUID, values: dict[str, Any] | None = None
) -> bool:
    """Marks the playlist as changed and locks it. False if the user has no such playlist."""
    c = _playlists.c
    result = await conn.execute(
        sa.update(_playlists)
        .where(c.id == playlist_id, c.user_id == user_id)
        .values({**(values or {}), "updated_at": sa.func.now()})
    )
    return result.rowcount == 1


async def delete_playlist(conn: AsyncConnection, user_id: UUID, playlist_id: UUID) -> bool:
    c = _playlists.c
    result = await conn.execute(
        sa.delete(_playlists).where(c.id == playlist_id, c.user_id == user_id)
    )
    return result.rowcount == 1


async def list_entries(conn: AsyncConnection, playlist_ids: Sequence[UUID]) -> list[EntryRow]:
    """In playlist order. The caller checks that the playlists belong to the user."""
    c = _entries.c
    rows = await conn.execute(
        sa.select(c.playlist_id, c.track_id, c.added_at)
        .where(c.playlist_id.in_(playlist_ids))
        .order_by(c.playlist_id, c.position)
    )
    return [EntryRow(**row._mapping) for row in rows]


async def append_entries(
    conn: AsyncConnection, playlist_id: UUID, track_ids: Sequence[UUID]
) -> None:
    last = await conn.scalar(
        sa.select(sa.func.max(_entries.c.position)).where(_entries.c.playlist_id == playlist_id)
    )
    start = 0 if last is None else last + 1
    if track_ids:
        await conn.execute(
            sa.insert(_entries),
            [
                {"playlist_id": playlist_id, "track_id": track_id, "position": start + offset}
                for offset, track_id in enumerate(track_ids)
            ],
        )


async def remove_entry(conn: AsyncConnection, playlist_id: UUID, track_id: UUID) -> bool:
    c = _entries.c
    result = await conn.execute(
        sa.delete(_entries).where(c.playlist_id == playlist_id, c.track_id == track_id)
    )
    return result.rowcount == 1


async def reorder_entries(
    conn: AsyncConnection, playlist_id: UUID, track_ids: Sequence[UUID]
) -> None:
    """`track_ids` names every track of the playlist."""
    c = _entries.c
    order = sa.func.array_position(sa.cast(list(track_ids), sa.ARRAY(sa.Uuid())), c.track_id)
    await conn.execute(
        sa.update(_entries).where(c.playlist_id == playlist_id).values(position=order)
    )
