"""SQL for the `catalog` schema. Callers own the transactions."""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Iterable, Mapping
from typing import Any, Literal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from moodmusic_api.core.ids import uuid7
from moodmusic_api.modules.catalog.rules import CatalogTrack

EntityType = Literal["artist", "album", "track"]
RunKind = Literal["import", "removal"]
Outcome = Literal["created", "updated", "unchanged"]


class CatalogRepository:
    def __init__(self, conn: AsyncConnection, provider: str) -> None:
        self._conn = conn
        self._provider = provider

    async def _execute(self, sql: str, **params: Any) -> Any:
        return await self._conn.execute(text(sql), {"provider": self._provider, **params})

    async def _changed(self, sql: str, **params: Any) -> bool:
        return bool((await self._execute(sql, **params)).rowcount)

    # ------------------------------------------------------------------ locking and runs
    async def try_lock(self) -> bool:
        """Session-level lock: held across transactions, released with the connection."""
        result = await self._execute(
            "SELECT pg_try_advisory_lock(hashtextextended('catalog:' || :provider, 0))"
        )
        return bool(result.scalar_one())

    async def unlock(self) -> None:
        await self._execute(
            "SELECT pg_advisory_unlock(hashtextextended('catalog:' || :provider, 0))"
        )

    async def start_run(self, kind: RunKind) -> uuid.UUID:
        """Call with the lock held: a run still marked running must then have crashed."""
        await self._execute(
            """
            UPDATE catalog.ingestion_runs
            SET status = 'failed', finished_at = now(),
                stats = stats || '{"error": "interrupted"}'::jsonb
            WHERE provider = :provider AND status = 'running'
            """
        )
        run_id = uuid7()
        await self._execute(
            "INSERT INTO catalog.ingestion_runs (id, provider, kind, status) "
            "VALUES (:id, :provider, :kind, 'running')",
            id=run_id,
            kind=kind,
        )
        return run_id

    async def finish_run(self, run_id: uuid.UUID, status: str, stats: Mapping[str, Any]) -> None:
        await self._execute(
            "UPDATE catalog.ingestion_runs SET status = :status, finished_at = now(), "
            "stats = CAST(:stats AS jsonb) WHERE id = :id",
            id=run_id,
            status=status,
            stats=json.dumps(stats),
        )

    # ------------------------------------------------------------------ import
    async def known_licences(self) -> dict[str, bool]:
        rows = await self._execute("SELECT code, allows_commercial FROM catalog.licenses")
        return {code: commercial for code, commercial in rows}

    async def _find(self, entity_type: EntityType, external_id: str) -> uuid.UUID | None:
        result = await self._execute(
            "SELECT entity_id FROM catalog.external_ids WHERE provider = :provider "
            "AND entity_type = :entity_type AND external_id = :external_id",
            entity_type=entity_type,
            external_id=external_id,
        )
        found: uuid.UUID | None = result.scalar_one_or_none()
        return found

    async def _link(
        self, entity_type: EntityType, external_id: str, entity_id: uuid.UUID, url: str | None
    ) -> None:
        await self._execute(
            """
            INSERT INTO catalog.external_ids (provider, entity_type, external_id, entity_id, url)
            VALUES (:provider, :entity_type, :external_id, :entity_id, :url)
            """,
            entity_type=entity_type,
            external_id=external_id,
            entity_id=entity_id,
            url=url,
        )

    async def _upsert_artist(self, track: CatalogTrack) -> tuple[uuid.UUID, bool]:
        artist_id = await self._find("artist", track.artist_external_id)
        if artist_id is not None:
            changed = await self._changed(
                "UPDATE catalog.artists SET name = :name WHERE id = :id AND name <> :name",
                id=artist_id,
                name=track.artist_name,
            )
            return artist_id, changed
        artist_id = uuid7()
        await self._execute(
            "INSERT INTO catalog.artists (id, name) VALUES (:id, :name)",
            id=artist_id,
            name=track.artist_name,
        )
        await self._link("artist", track.artist_external_id, artist_id, None)
        return artist_id, True

    async def _upsert_album(
        self, track: CatalogTrack, artist_id: uuid.UUID
    ) -> tuple[uuid.UUID | None, bool]:
        if track.album_external_id is None:
            return None, False
        params = {"title": track.album_title, "image_url": track.album_image_url}
        album_id = await self._find("album", track.album_external_id)
        if album_id is not None:
            # The primary artist is set once. Tracks on a compilation name different artists and
            # would otherwise overwrite each other on every run.
            changed = await self._changed(
                "UPDATE catalog.albums SET title = :title, image_url = :image_url "
                "WHERE id = :id AND (title, image_url) IS DISTINCT FROM (:title, :image_url)",
                id=album_id,
                **params,
            )
            return album_id, changed
        album_id = uuid7()
        # release_date stays empty: a track response only dates the track.
        await self._execute(
            "INSERT INTO catalog.albums (id, title, image_url, primary_artist_id) "
            "VALUES (:id, :title, :image_url, :artist_id)",
            id=album_id,
            artist_id=artist_id,
            **params,
        )
        await self._link("album", track.album_external_id, album_id, None)
        return album_id, True

    async def upsert_track(self, track: CatalogTrack) -> Outcome:
        artist_id, artist_changed = await self._upsert_artist(track)
        album_id, album_changed = await self._upsert_album(track, artist_id)
        changed = artist_changed or album_changed

        params = {
            "title": track.title,
            "album_id": album_id,
            "duration_ms": track.duration_ms,
            "release_date": track.release_date,
        }
        track_id = await self._find("track", track.external_id)
        created = track_id is None
        if track_id is None:
            track_id = uuid7()
            await self._execute(
                "INSERT INTO catalog.tracks (id, title, album_id, duration_ms, release_date) "
                "VALUES (:id, :title, :album_id, :duration_ms, :release_date)",
                id=track_id,
                **params,
            )
            await self._link("track", track.external_id, track_id, track.source_page_url)
        else:
            # `status` is left alone: hiding a track is our decision, not the provider's.
            changed |= await self._changed(
                """
                UPDATE catalog.tracks
                SET title = :title, album_id = :album_id, duration_ms = :duration_ms,
                    release_date = :release_date
                WHERE id = :id AND (title, album_id, duration_ms, release_date)
                  IS DISTINCT FROM (:title, :album_id, :duration_ms, :release_date)
                """,
                id=track_id,
                **params,
            )
            await self._execute(
                "UPDATE catalog.external_ids SET url = :url WHERE provider = :provider "
                "AND entity_type = 'track' AND external_id = :external_id "
                "AND url IS DISTINCT FROM :url",
                external_id=track.external_id,
                url=track.source_page_url,
            )

        changed |= await self._set_primary_artist(track_id, artist_id)
        changed |= await self._upsert_source(track_id, track)
        changed |= await self._set_genres(track_id, track.genres)
        changed |= await self._set_tags(track_id, track)
        if changed or created:
            await self._refresh_search(
                track_id,
                # A new name also appears in the documents of the artist's or album's other tracks.
                artist_id if artist_changed else None,
                album_id if album_changed else None,
            )
        if created:
            return "created"
        return "updated" if changed else "unchanged"

    async def _refresh_search(
        self, track_id: uuid.UUID, artist_id: uuid.UUID | None, album_id: uuid.UUID | None
    ) -> None:
        await self._execute(
            """
            SELECT catalog.refresh_track_search(ARRAY(
              SELECT CAST(:track_id AS uuid)
              UNION
              SELECT track_id FROM catalog.track_artists WHERE artist_id = CAST(:artist_id AS uuid)
              UNION
              SELECT id FROM catalog.tracks WHERE album_id = CAST(:album_id AS uuid)
            ))
            """,
            track_id=track_id,
            artist_id=artist_id,
            album_id=album_id,
        )

    async def _set_primary_artist(self, track_id: uuid.UUID, artist_id: uuid.UUID) -> bool:
        removed = await self._changed(
            "DELETE FROM catalog.track_artists "
            "WHERE track_id = :track_id AND role = 'primary' AND artist_id <> :artist_id",
            track_id=track_id,
            artist_id=artist_id,
        )
        added = await self._changed(
            "INSERT INTO catalog.track_artists (track_id, artist_id) "
            "VALUES (:track_id, :artist_id) ON CONFLICT DO NOTHING",
            track_id=track_id,
            artist_id=artist_id,
        )
        return removed or added

    async def _upsert_source(self, track_id: uuid.UUID, track: CatalogTrack) -> bool:
        params = {
            "external_ref": track.external_id,
            "kind": track.source_kind,
            "license_code": track.license_code,
            "license_url": track.license_url,
            "attribution_text": track.attribution_text,
            "source_page_url": track.source_page_url,
            "commercial": track.commercial_use_allowed,
            "download": track.provider_download_allowed,
            "analysis": track.analysis_allowed,
        }
        changed = await self._changed(
            """
            INSERT INTO catalog.track_sources AS s
              (id, track_id, provider, kind, external_ref, license_code, license_url,
               attribution_text, source_page_url, commercial_use_allowed,
               provider_download_allowed, analysis_allowed)
            VALUES
              (:id, :track_id, :provider, :kind, :external_ref, :license_code, :license_url,
               :attribution_text, :source_page_url, :commercial, :download, :analysis)
            ON CONFLICT (provider, external_ref) DO UPDATE SET
              kind = excluded.kind,
              license_code = excluded.license_code,
              license_url = excluded.license_url,
              attribution_text = excluded.attribution_text,
              source_page_url = excluded.source_page_url,
              commercial_use_allowed = excluded.commercial_use_allowed,
              provider_download_allowed = excluded.provider_download_allowed,
              analysis_allowed = excluded.analysis_allowed,
              status = 'active'
            WHERE (s.kind, s.license_code, s.license_url, s.attribution_text, s.source_page_url,
                   s.commercial_use_allowed, s.provider_download_allowed, s.analysis_allowed,
                   s.status)
              IS DISTINCT FROM
                  (excluded.kind, excluded.license_code, excluded.license_url,
                   excluded.attribution_text, excluded.source_page_url,
                   excluded.commercial_use_allowed, excluded.provider_download_allowed,
                   excluded.analysis_allowed, 'active')
            """,
            id=uuid7(),
            track_id=track_id,
            **params,
        )
        await self._execute(
            "UPDATE catalog.track_sources SET last_checked_at = now() "
            "WHERE provider = :provider AND external_ref = :external_ref",
            external_ref=track.external_id,
        )
        return changed

    async def _set_genres(self, track_id: uuid.UUID, names: Iterable[str]) -> bool:
        wanted = _by_slug(names)
        # Look first, insert only what is missing: ON CONFLICT DO NOTHING uses up an identity value
        # even when it inserts nothing, and genre IDs are smallint.
        slugs = list(wanted)
        known = await self._execute(
            "SELECT slug FROM catalog.genres WHERE slug = ANY(:slugs)", slugs=slugs
        )
        for slug in wanted.keys() - set(known.scalars()):
            await self._execute(
                "INSERT INTO catalog.genres (slug, name) VALUES (:slug, :name) "
                "ON CONFLICT DO NOTHING",
                slug=slug,
                name=wanted[slug],
            )
        removed = await self._changed(
            """
            DELETE FROM catalog.track_genres AS tg USING catalog.genres AS g
            WHERE g.id = tg.genre_id AND tg.track_id = :track_id AND tg.source = 'provider'
              AND g.slug <> ALL(:slugs)
            """,
            track_id=track_id,
            slugs=slugs,
        )
        added = await self._changed(
            """
            INSERT INTO catalog.track_genres (track_id, genre_id, source)
            SELECT CAST(:track_id AS uuid), id, 'provider'
            FROM catalog.genres WHERE slug = ANY(:slugs)
            ON CONFLICT DO NOTHING
            """,
            track_id=track_id,
            slugs=slugs,
        )
        return removed or added

    async def _set_tags(self, track_id: uuid.UUID, track: CatalogTrack) -> bool:
        # The provider does not say which of its other tags are moods or themes. The category of an
        # existing tag is never changed here, so a curated taxonomy wins.
        instruments = _by_slug(track.instruments)
        wanted = {**_by_slug(track.other_tags), **instruments}
        slugs = list(wanted)
        known = await self._execute(
            "SELECT slug FROM catalog.tags WHERE slug = ANY(:slugs)", slugs=slugs
        )
        for slug in wanted.keys() - set(known.scalars()):
            await self._execute(
                "INSERT INTO catalog.tags (slug, name, category) VALUES (:slug, :name, :category) "
                "ON CONFLICT DO NOTHING",
                slug=slug,
                name=wanted[slug],
                category="instrument" if slug in instruments else "other",
            )
        removed = await self._changed(
            """
            DELETE FROM catalog.track_tags AS tt USING catalog.tags AS t
            WHERE t.id = tt.tag_id AND tt.track_id = :track_id AND tt.source = 'provider'
              AND t.slug <> ALL(:slugs)
            """,
            track_id=track_id,
            slugs=slugs,
        )
        added = await self._changed(
            """
            INSERT INTO catalog.track_tags (track_id, tag_id, source)
            SELECT CAST(:track_id AS uuid), id, 'provider'
            FROM catalog.tags WHERE slug = ANY(:slugs)
            ON CONFLICT DO NOTHING
            """,
            track_id=track_id,
            slugs=slugs,
        )
        return removed or added

    async def deactivate_source(self, external_ref: str) -> bool:
        """A track we already have no longer passes the rules, so it must stop being playable."""
        return await self._changed(
            """
            UPDATE catalog.track_sources SET status = 'unavailable', last_checked_at = now()
            WHERE provider = :provider AND external_ref = :external_ref
              AND status <> 'unavailable'
            """,
            external_ref=external_ref,
        )

    # ------------------------------------------------------------------ provider removal
    async def remove_provider_content(self) -> dict[str, int]:
        """Delete everything that came from the provider. Rows another provider uses are kept."""
        counts: dict[str, int] = {}

        async def count(key: str, sql: str) -> None:
            counts[key] = (await self._execute(sql)).rowcount

        await self._execute(
            """
            CREATE TEMP TABLE removed_entities ON COMMIT DROP AS
            SELECT entity_type, entity_id FROM catalog.external_ids WHERE provider = :provider
            UNION
            SELECT 'track', track_id FROM catalog.track_sources WHERE provider = :provider
            """
        )
        await count("sources", "DELETE FROM catalog.track_sources WHERE provider = :provider")
        await self._execute("DELETE FROM catalog.external_ids WHERE provider = :provider")
        await count(
            "tracks",
            """
            DELETE FROM catalog.tracks AS t USING removed_entities AS r
            WHERE r.entity_type = 'track' AND r.entity_id = t.id
              AND NOT EXISTS (SELECT 1 FROM catalog.track_sources s WHERE s.track_id = t.id)
            """,
        )
        # 'provider' does not say which provider. On a track that survives through another one,
        # drop them all; that provider's next import restores its own.
        for table in ("track_genres", "track_tags"):
            await self._execute(
                f"DELETE FROM catalog.{table} AS x USING removed_entities AS r "  # noqa: S608
                "WHERE r.entity_type = 'track' AND r.entity_id = x.track_id "
                "AND x.source = 'provider'"
            )
        await count(
            "albums",
            """
            DELETE FROM catalog.albums AS a USING removed_entities AS r
            WHERE r.entity_type = 'album' AND r.entity_id = a.id
              AND NOT EXISTS (SELECT 1 FROM catalog.tracks t WHERE t.album_id = a.id)
            """,
        )
        await count(
            "artists",
            """
            DELETE FROM catalog.artists AS a USING removed_entities AS r
            WHERE r.entity_type = 'artist' AND r.entity_id = a.id
              AND NOT EXISTS (SELECT 1 FROM catalog.track_artists ta WHERE ta.artist_id = a.id)
              AND NOT EXISTS (SELECT 1 FROM catalog.albums al WHERE al.primary_artist_id = a.id)
            """,
        )
        # external_ids has no foreign key, so clear other providers' links to deleted rows.
        await self._execute(
            """
            DELETE FROM catalog.external_ids AS e USING removed_entities AS r
            WHERE e.entity_type = r.entity_type AND e.entity_id = r.entity_id
              AND NOT EXISTS (SELECT 1 FROM catalog.tracks WHERE id = e.entity_id)
              AND NOT EXISTS (SELECT 1 FROM catalog.albums WHERE id = e.entity_id)
              AND NOT EXISTS (SELECT 1 FROM catalog.artists WHERE id = e.entity_id)
            """
        )
        return counts


def _by_slug(names: Iterable[str]) -> dict[str, str]:
    slugs: dict[str, str] = {}
    for name in names:
        slug = re.sub(r"[\W_]+", "-", name.lower()).strip("-")
        if slug:
            slugs.setdefault(slug, name)
    return slugs
