"""Read side of the catalogue: search, browse and lookups. Hidden and removed tracks never show."""

from __future__ import annotations

import re
from collections.abc import AsyncIterator, Collection, Iterable, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from moodmusic_api.core.errors import ServiceUnavailableError

# How alike a title or artist must be to count as a spelling mistake (0..1, pg_trgm).
FUZZY_THRESHOLD = 0.45
# Shorter words are one letter away from too many others: "singh" is not a misspelt "sing".
MIN_RESPELT_LENGTH = 5


@dataclass(frozen=True, slots=True)
class NamedRef:
    id: UUID
    name: str


@dataclass(frozen=True, slots=True)
class TrackRow:
    id: UUID
    title: str
    duration_ms: int
    release_date: date | None
    artists: tuple[NamedRef, ...]
    album: NamedRef | None
    album_image_url: str | None
    provider: str
    external_ref: str
    license_code: str
    license_url: str
    attribution_text: str
    source_page_url: str
    playable: bool


@dataclass(frozen=True, slots=True)
class Page:
    tracks: tuple[TrackRow, ...]
    next_offset: int | None


@dataclass(frozen=True, slots=True)
class AlbumRow:
    id: UUID
    title: str
    artist: NamedRef | None
    image_url: str | None


@dataclass(frozen=True, slots=True)
class LabelCount:
    slug: str
    name: str
    tracks: int


# The best source decides the licence shown: an active one first, then by priority.
_SELECT = """
SELECT t.id, t.title, t.duration_ms, t.release_date,
       al.id AS album_id, al.title AS album_title, al.image_url AS album_image_url,
       s.provider, s.external_ref, s.license_code, s.license_url, s.attribution_text,
       s.source_page_url, s.status = 'active' AS playable,
       ARRAY(SELECT a.id FROM catalog.track_artists ta JOIN catalog.artists a ON a.id = ta.artist_id
             WHERE ta.track_id = t.id ORDER BY ta.position, a.id) AS artist_ids,
       ARRAY(SELECT a.name FROM catalog.track_artists ta JOIN catalog.artists a ON a.id = ta.artist_id
             WHERE ta.track_id = t.id ORDER BY ta.position, a.id) AS artist_names
FROM catalog.tracks t
LEFT JOIN catalog.albums al ON al.id = t.album_id
JOIN LATERAL (
  SELECT * FROM catalog.track_sources ts WHERE ts.track_id = t.id
  ORDER BY ts.status = 'active' DESC, ts.priority, ts.id LIMIT 1
) s ON true
"""
_LISTED = "t.status = 'active' AND s.status = 'active'"
# Ranks the matches before `_SELECT` reads their details, because a short search matches thousands.
_HITS = """
WITH hits AS MATERIALIZED (
  SELECT ts.track_id, ts.document @@ query AS has_every_word,
         ts_rank(ts.document, query) + word_similarity(:folded, ts.title_artist) AS score
  FROM catalog.track_search ts CROSS JOIN to_tsquery('simple', :tsquery) AS query
  WHERE (ts.document @@ query OR :folded <% ts.title_artist)
    AND EXISTS (SELECT 1 FROM catalog.tracks t WHERE t.id = ts.track_id AND t.status = 'active')
    AND EXISTS (SELECT 1 FROM catalog.track_sources s
                WHERE s.track_id = ts.track_id AND s.status = 'active')
  ORDER BY has_every_word DESC, score DESC, ts.track_id
  LIMIT :limit OFFSET :offset
)
"""
# IDs are time-ordered, so this is import order: for a first import, Jamendo's popularity order.
_IMPORT_ORDER = "t.id"


class CatalogQueries:
    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    @asynccontextmanager
    async def _read(self) -> AsyncIterator[AsyncConnection]:
        try:
            async with self._engine.begin() as conn:
                yield conn
        except (OSError, TimeoutError, OperationalError, InterfaceError) as exc:
            raise ServiceUnavailableError(
                "The music catalogue is not reachable right now."
            ) from exc

    async def _page(
        self,
        conn: AsyncConnection,
        *,
        where: str,
        limit: int,
        offset: int,
        **params: Any,
    ) -> Page:
        # Only constants from this module are joined into the SQL. Values are bound parameters.
        sql = (
            f"{_SELECT} WHERE {_LISTED} AND {where} "
            f"ORDER BY {_IMPORT_ORDER} LIMIT :limit OFFSET :offset"
        )
        # One extra row says whether there is another page.
        result = await conn.execute(text(sql), {**params, "limit": limit + 1, "offset": offset})
        return _to_page(result.mappings(), limit=limit, offset=offset)

    async def search(self, query: str, *, limit: int, offset: int) -> Page:
        """Every word must match a title, artist, album or tag, or the whole must nearly match.

        A word that no track has is also read as a genre or tag with one typing mistake.
        """
        async with self._read() as conn:
            folded = str(
                (
                    await conn.execute(text("SELECT catalog.fold_text(:q)"), {"q": query})
                ).scalar_one()
            )
            words = _words(folded)
            if not words:
                return Page((), None)
            await conn.execute(
                text("SELECT set_config('pg_trgm.word_similarity_threshold', :value, true)"),
                {"value": str(FUZZY_THRESHOLD)},
            )
            respelt = await self._respell(conn, words)
            result = await conn.execute(
                text(
                    f"{_HITS} {_SELECT} JOIN hits ON hits.track_id = t.id "
                    "ORDER BY hits.has_every_word DESC, hits.score DESC, t.id"
                ),
                {
                    # `:*` also finds the start of a word, such as an unfinished last one.
                    "tsquery": " & ".join(
                        "(" + " | ".join(f"'{form}':*" for form in respelt.get(word, [word])) + ")"
                        for word in words
                    ),
                    "folded": " ".join(words),
                    "limit": limit + 1,
                    "offset": offset,
                },
            )
            return _to_page(result.mappings(), limit=limit, offset=offset)

    async def _respell(self, conn: AsyncConnection, words: list[str]) -> dict[str, list[str]]:
        """Genre and tag words that a word unknown to the catalogue was probably meant to be."""
        unknown = (
            await conn.execute(
                text(
                    "SELECT word FROM unnest(CAST(:words AS text[])) AS word "
                    "WHERE NOT EXISTS (SELECT 1 FROM catalog.track_search ts "
                    "WHERE ts.document @@ to_tsquery('simple', quote_literal(word) || ':*'))"
                ),
                {"words": [word for word in words if len(word) >= MIN_RESPELT_LENGTH]},
            )
        ).scalars()
        if not (misspelt := set(unknown)):
            return {}
        names = await conn.execute(
            text(
                "SELECT catalog.fold_text(name) FROM catalog.genres "
                "UNION SELECT catalog.fold_text(name) FROM catalog.tags"
            )
        )
        labels = sorted(
            {
                label
                for name in names.scalars()
                for label in _words(name)
                if len(label) >= MIN_RESPELT_LENGTH
            }
        )
        forms = {word: [lb for lb in labels if _one_mistake_apart(word, lb)] for word in misspelt}
        return {word: found for word, found in forms.items() if found}

    async def browse(self, *, genre: str | None, tag: str | None, limit: int, offset: int) -> Page:
        where = ["true"]
        if genre is not None:
            where.append(
                "EXISTS (SELECT 1 FROM catalog.track_genres tg JOIN catalog.genres g "
                "ON g.id = tg.genre_id WHERE tg.track_id = t.id AND g.slug = :genre)"
            )
        if tag is not None:
            where.append(
                "EXISTS (SELECT 1 FROM catalog.track_tags tt JOIN catalog.tags tag "
                "ON tag.id = tt.tag_id WHERE tt.track_id = t.id AND tag.slug = :tag)"
            )
        params = {k: v for k, v in {"genre": genre, "tag": tag}.items() if v is not None}
        async with self._read() as conn:
            return await self._page(
                conn, where=" AND ".join(where), limit=limit, offset=offset, **params
            )

    async def track(self, track_id: UUID) -> TrackRow | None:
        async with self._read() as conn:
            row = (
                (
                    await conn.execute(
                        text(f"{_SELECT} WHERE t.id = :id AND t.status = 'active'"),
                        {"id": track_id},
                    )
                )
                .mappings()
                .one_or_none()
            )
        return _to_track(row) if row else None

    async def tracks(self, track_ids: Collection[UUID]) -> dict[UUID, TrackRow]:
        """Those that are still in the catalogue, also if they cannot be played right now."""
        async with self._read() as conn:
            rows = await conn.execute(
                text(f"{_SELECT} WHERE t.id = ANY(:ids) AND t.status = 'active'"),
                {"ids": list(track_ids)},
            )
            return {row["id"]: _to_track(row) for row in rows.mappings()}

    async def artist(self, artist_id: UUID) -> NamedRef | None:
        async with self._read() as conn:
            row = (
                await conn.execute(
                    text(
                        "SELECT id, name FROM catalog.artists WHERE id = :id AND status = 'active'"
                    ),
                    {"id": artist_id},
                )
            ).one_or_none()
        return NamedRef(row.id, row.name) if row else None

    async def artist_tracks(self, artist_id: UUID, *, limit: int, offset: int) -> Page:
        async with self._read() as conn:
            return await self._page(
                conn,
                where="EXISTS (SELECT 1 FROM catalog.track_artists ta "
                "WHERE ta.track_id = t.id AND ta.artist_id = :artist_id)",
                artist_id=artist_id,
                limit=limit,
                offset=offset,
            )

    async def album(self, album_id: UUID) -> AlbumRow | None:
        async with self._read() as conn:
            row = (
                await conn.execute(
                    text(
                        "SELECT al.id, al.title, al.image_url, a.id AS artist_id, a.name "
                        "FROM catalog.albums al "
                        "LEFT JOIN catalog.artists a ON a.id = al.primary_artist_id "
                        "WHERE al.id = :id"
                    ),
                    {"id": album_id},
                )
            ).one_or_none()
        if row is None:
            return None
        artist = NamedRef(row.artist_id, row.name) if row.artist_id else None
        return AlbumRow(row.id, row.title, artist, row.image_url)

    async def album_tracks(self, album_id: UUID, *, limit: int, offset: int) -> Page:
        async with self._read() as conn:
            return await self._page(
                conn,
                where="t.album_id = :album_id",
                album_id=album_id,
                limit=limit,
                offset=offset,
            )

    async def genres(self) -> list[LabelCount]:
        return await self._labels(
            """
            SELECT g.slug, g.name, count(DISTINCT t.id) AS tracks
            FROM catalog.genres g
            JOIN catalog.track_genres tg ON tg.genre_id = g.id
            JOIN catalog.tracks t ON t.id = tg.track_id AND t.status = 'active'
            JOIN catalog.track_sources s ON s.track_id = t.id AND s.status = 'active'
            GROUP BY g.id ORDER BY tracks DESC, g.name
            """
        )

    async def tags(self, category: str | None) -> list[LabelCount]:
        return await self._labels(
            """
            SELECT tag.slug, tag.name, count(DISTINCT t.id) AS tracks
            FROM catalog.tags tag
            JOIN catalog.track_tags tt ON tt.tag_id = tag.id
            JOIN catalog.tracks t ON t.id = tt.track_id AND t.status = 'active'
            JOIN catalog.track_sources s ON s.track_id = t.id AND s.status = 'active'
            WHERE CAST(:category AS text) IS NULL OR tag.category = CAST(:category AS text)
            GROUP BY tag.id ORDER BY tracks DESC, tag.name
            """,
            category=category,
        )

    async def _labels(self, sql: str, **params: Any) -> list[LabelCount]:
        async with self._read() as conn:
            rows = await conn.execute(text(sql), params)
            return [LabelCount(row.slug, row.name, row.tracks) for row in rows]

    async def mark_source_unavailable(self, provider: str, external_ref: str) -> None:
        async with self._read() as conn:
            await conn.execute(
                text(
                    "UPDATE catalog.track_sources "
                    "SET status = 'unavailable', last_checked_at = now() "
                    "WHERE provider = :provider AND external_ref = :external_ref"
                ),
                {"provider": provider, "external_ref": external_ref},
            )


def _words(folded: str) -> list[str]:
    return re.findall(r"[^\W_]+", folded)


def _one_mistake_apart(a: str, b: str) -> bool:
    """One letter added, missing or wrong, or two neighbours swapped."""
    while a and b and a[0] == b[0]:
        a, b = a[1:], b[1:]
    while a and b and a[-1] == b[-1]:
        a, b = a[:-1], b[:-1]
    return max(len(a), len(b)) <= 1 or (len(a) == 2 and a == b[::-1])


def _to_page(rows: Iterable[Mapping[Any, Any]], *, limit: int, offset: int) -> Page:
    """`rows` holds one more than `limit` when there is another page."""
    tracks = tuple(_to_track(row) for row in rows)
    return Page(tracks[:limit], offset + limit if len(tracks) > limit else None)


def _to_track(row: Mapping[Any, Any]) -> TrackRow:
    return TrackRow(
        id=row["id"],
        title=row["title"],
        duration_ms=row["duration_ms"],
        release_date=row["release_date"],
        artists=tuple(
            NamedRef(artist_id, name)
            for artist_id, name in zip(row["artist_ids"], row["artist_names"], strict=True)
        ),
        album=NamedRef(row["album_id"], row["album_title"]) if row["album_id"] else None,
        album_image_url=row["album_image_url"],
        provider=row["provider"],
        external_ref=row["external_ref"],
        license_code=row["license_code"],
        license_url=row["license_url"],
        attribution_text=row["attribution_text"],
        source_page_url=row["source_page_url"],
        playable=row["playable"],
    )
