"""Storage for report songs and cached searches (catalog schema)."""

from __future__ import annotations

from collections.abc import AsyncIterator, Collection, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from moodmusic_api.core.errors import ServiceUnavailableError
from moodmusic_api.modules.songs.tables import report_songs, song_search_cache
from moodmusic_api.providers.songs import AlbumRef, ArtistRef, SongFacts

_MAX_MERGE_HOPS = 5


@dataclass(frozen=True, slots=True)
class StoredSong:
    facts: SongFacts
    retrieved_at: datetime
    is_complete: bool


@dataclass(frozen=True, slots=True)
class CachedSearch:
    songs: tuple[StoredSong, ...]
    retrieved_at: datetime


class SongRepository:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def get_song(self, mbid: UUID) -> StoredSong | None:
        """The stored song, following MusicBrainz merges to the surviving recording."""
        async with self.transaction() as conn:
            for _ in range(_MAX_MERGE_HOPS):
                query = sa.select(report_songs).where(report_songs.c.mbid == mbid)
                row = (await conn.execute(query)).mappings().one_or_none()
                if row is None:
                    return None
                if row["merged_into"] is None:
                    return _to_stored(row)
                mbid = row["merged_into"]
        return None

    async def find_by_words(self, words: Sequence[str], limit: int) -> list[StoredSong]:
        """Stored songs with every word in the title or artist; titles that start alike first."""
        text = sa.func.lower(report_songs.c.title + " " + report_songs.c.artist_credit)
        query = (
            sa.select(report_songs)
            .where(
                report_songs.c.merged_into.is_(None),
                *(text.contains(word, autoescape=True) for word in words),
            )
            .order_by(
                text.startswith(" ".join(words), autoescape=True).desc(),
                sa.func.length(text),
                report_songs.c.mbid,
            )
            .limit(limit)
        )
        async with self.transaction() as conn:
            return [_to_stored(row) for row in (await conn.execute(query)).mappings()]

    async def recording_ids(self, mbid: UUID) -> list[UUID]:
        """The surviving recording's ID, then every ID merged into it. Empty if unknown."""
        song = await self.get_song(mbid)
        if song is None:
            return []
        survivor = song.facts.mbid
        family = sa.select(sa.literal(survivor, sa.Uuid()).label("mbid")).cte(
            "family", recursive=True
        )
        family = family.union(
            sa.select(report_songs.c.mbid).join(family, report_songs.c.merged_into == family.c.mbid)
        )
        async with self.transaction() as conn:
            found = (await conn.execute(sa.select(family.c.mbid))).scalars().all()
        return [survivor, *(other for other in found if other != survivor)]

    async def current_ids(self, mbids: Collection[UUID]) -> dict[UUID, UUID]:
        """The surviving recording's ID for each stored one."""
        c = report_songs.c
        current = {mbid: mbid for mbid in mbids}
        async with self.transaction() as conn:
            for _ in range(_MAX_MERGE_HOPS):
                rows = await conn.execute(
                    sa.select(c.mbid, c.merged_into).where(
                        c.mbid.in_(set(current.values())), c.merged_into.is_not(None)
                    )
                )
                merged = {row.mbid: row.merged_into for row in rows}
                if not merged:
                    break
                current = {mbid: merged.get(now, now) for mbid, now in current.items()}
        return current

    async def get_names(self, mbids: Collection[UUID]) -> dict[UUID, tuple[str, str]]:
        """Title and artist by recording ID."""
        c = report_songs.c
        async with self.transaction() as conn:
            rows = await conn.execute(
                sa.select(c.mbid, c.title, c.artist_credit).where(c.mbid.in_(mbids))
            )
            return {row.mbid: (row.title, row.artist_credit) for row in rows}

    async def save_song(self, song: SongFacts, *, requested: UUID, retrieved_at: datetime) -> None:
        """Store looked-up facts. If `requested` was merged into this song, remember that."""
        async with self.transaction() as conn:
            await _upsert(conn, [song], retrieved_at=retrieved_at, is_complete=True)
            # The surviving recording is authoritative, whatever an earlier answer said.
            await conn.execute(
                sa.update(report_songs)
                .where(report_songs.c.mbid == song.mbid, report_songs.c.merged_into.is_not(None))
                .values(merged_into=None)
            )
            if requested != song.mbid:
                row = _to_row(song, retrieved_at, is_complete=True) | {
                    "mbid": requested,
                    "merged_into": song.mbid,
                }
                await conn.execute(
                    insert(report_songs)
                    .values(row)
                    .on_conflict_do_update(index_elements=["mbid"], set_={"merged_into": song.mbid})
                )

    async def save_songs(
        self, songs: Sequence[SongFacts], *, retrieved_at: datetime, is_complete: bool
    ) -> None:
        async with self.transaction() as conn:
            await _upsert(conn, songs, retrieved_at=retrieved_at, is_complete=is_complete)

    async def get_search(self, provider: str, query_hash: bytes) -> CachedSearch | None:
        cache = song_search_cache.c
        async with self.transaction() as conn:
            entry = (
                await conn.execute(
                    sa.select(cache.song_mbids, cache.retrieved_at).where(
                        cache.provider == provider, cache.query_hash == query_hash
                    )
                )
            ).one_or_none()
            if entry is None:
                return None
            rows = (
                await conn.execute(
                    sa.select(report_songs).where(report_songs.c.mbid.in_(entry.song_mbids))
                )
            ).mappings()
            by_mbid = {row["mbid"]: _to_stored(row) for row in rows}
        return CachedSearch(
            songs=tuple(by_mbid[mbid] for mbid in entry.song_mbids if mbid in by_mbid),
            retrieved_at=entry.retrieved_at,
        )

    async def save_search(
        self,
        provider: str,
        query_hash: bytes,
        song_mbids: Sequence[UUID],
        *,
        retrieved_at: datetime,
        delete_older_than: datetime,
    ) -> None:
        statement = insert(song_search_cache).values(
            provider=provider,
            query_hash=query_hash,
            song_mbids=list(song_mbids),
            retrieved_at=retrieved_at,
        )
        async with self.transaction() as conn:
            await conn.execute(
                statement.on_conflict_do_update(
                    index_elements=["provider", "query_hash"],
                    set_={
                        "song_mbids": statement.excluded.song_mbids,
                        "retrieved_at": statement.excluded.retrieved_at,
                    },
                )
            )
            await conn.execute(
                sa.delete(song_search_cache).where(
                    song_search_cache.c.retrieved_at < delete_older_than
                )
            )

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[AsyncConnection]:
        try:
            async with self._engine.begin() as conn:
                yield conn
        except (OSError, TimeoutError, OperationalError, InterfaceError) as exc:
            raise ServiceUnavailableError("The song database is not reachable right now.") from exc


async def _upsert(
    conn: AsyncConnection,
    songs: Sequence[SongFacts],
    *,
    retrieved_at: datetime,
    is_complete: bool,
) -> None:
    if not songs:
        return
    # A fixed order, so two overlapping searches cannot deadlock on each other's rows.
    rows = [
        _to_row(song, retrieved_at, is_complete=is_complete)
        for song in sorted(songs, key=lambda song: song.mbid)
    ]
    statement = insert(report_songs).values(rows)
    new, old = statement.excluded, report_songs.c
    updates: dict[str, Any] = {
        name: new[name] for name in rows[0] if name not in {"mbid", "album_mbid", "album_title"}
    }
    if not is_complete:
        # An incomplete source says nothing about a missing value, so it must not erase one.
        for name in ("disambiguation", "first_release_date", "duration_ms"):
            updates[name] = sa.func.coalesce(new[name], old[name])
        keep_album = new.album_title.is_(None)
        updates["album_mbid"] = sa.case((keep_album, old.album_mbid), else_=new.album_mbid)
        updates["album_title"] = sa.case((keep_album, old.album_title), else_=new.album_title)
    else:
        updates |= {"album_mbid": new.album_mbid, "album_title": new.album_title}
    await conn.execute(
        statement.on_conflict_do_update(
            index_elements=["mbid"],
            set_=updates,
            where=sa.or_(new.is_complete, sa.not_(old.is_complete)),
        )
    )


def _to_row(song: SongFacts, retrieved_at: datetime, *, is_complete: bool) -> dict[str, Any]:
    return {
        "mbid": song.mbid,
        "title": song.title,
        "artist_credit": song.artist_credit,
        "artists": [{"mbid": str(artist.mbid), "name": artist.name} for artist in song.artists],
        "disambiguation": song.disambiguation,
        "album_mbid": song.album.mbid if song.album else None,
        "album_title": song.album.title if song.album else None,
        "first_release_date": song.first_release_date,
        "duration_ms": song.duration_ms,
        "is_complete": is_complete,
        "retrieved_at": retrieved_at,
    }


def _to_stored(row: sa.RowMapping) -> StoredSong:
    album = (
        AlbumRef(mbid=row["album_mbid"], title=row["album_title"])
        if row["album_title"] is not None
        else None
    )
    return StoredSong(
        facts=SongFacts(
            mbid=row["mbid"],
            title=row["title"],
            artist_credit=row["artist_credit"],
            artists=tuple(ArtistRef(UUID(a["mbid"]), a["name"]) for a in row["artists"]),
            disambiguation=row["disambiguation"],
            album=album,
            first_release_date=row["first_release_date"],
            duration_ms=row["duration_ms"],
        ),
        retrieved_at=row["retrieved_at"],
        is_complete=row["is_complete"],
    )
