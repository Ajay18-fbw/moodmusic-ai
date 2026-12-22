"""Catalogue tables, plus the Creative Commons 1.0, 2.0 and 2.5 licences.

Not included: `catalog.track_search`, which arrives with the search endpoints that define how it
is weighted and queried.

Revision ID: 0003_catalog
Revises: 0002_report_songs
Created: 2026-12-22
"""

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003_catalog"
down_revision: str | None = "0002_report_songs"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# ---------------------------------------------------------------- reference data (frozen here)
# (suffix, name, allows_commercial, share_alike, no_derivatives)
_CC_VARIANTS = (
    ("BY", "Attribution", True, False, False),
    ("BY-SA", "Attribution-ShareAlike", True, True, False),
    ("BY-ND", "Attribution-NoDerivs", True, False, True),
    ("BY-NC", "Attribution-NonCommercial", False, False, False),
    ("BY-NC-SA", "Attribution-NonCommercial-ShareAlike", False, True, False),
    ("BY-NC-ND", "Attribution-NonCommercial-NoDerivs", False, False, True),
)
_CC_VERSIONS = ("2.5", "2.0", "1.0")


def _license_rows() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for version in _CC_VERSIONS:
        for suffix, name, commercial, share_alike, no_derivs in _CC_VARIANTS:
            slug = suffix.lower()
            if (suffix, version) == ("BY-NC-ND", "1.0"):
                # Version 1.0 put the last two elements the other way round.
                slug, name = "by-nd-nc", "Attribution-NoDerivs-NonCommercial"
            rows.append(
                {
                    "code": f"CC-{suffix}-{version}",
                    "name": f"Creative Commons {name} {version} Generic",
                    "url": f"https://creativecommons.org/licenses/{slug}/{version}/",
                    "allows_commercial": commercial,
                    "requires_attribution": True,
                    "share_alike": share_alike,
                    "no_derivatives": no_derivs,
                }
            )
    return rows


_LICENSES = sa.table(
    "licenses",
    sa.column("code", sa.Text()),
    sa.column("name", sa.Text()),
    sa.column("url", sa.Text()),
    sa.column("allows_commercial", sa.Boolean()),
    sa.column("requires_attribution", sa.Boolean()),
    sa.column("share_alike", sa.Boolean()),
    sa.column("no_derivatives", sa.Boolean()),
    schema="catalog",
)

_TABLES = (
    """
    CREATE TABLE catalog.artists (
      id          uuid CONSTRAINT artists_id_pk PRIMARY KEY,
      name        text NOT NULL,
      sort_name   text,
      mbid        uuid CONSTRAINT artists_mbid_uq UNIQUE,
      country     char(2),
      image_url   text,
      status      text NOT NULL DEFAULT 'active'
                  CONSTRAINT artists_status_ck CHECK (status IN ('active','hidden')),
      created_at  timestamptz NOT NULL DEFAULT now(),
      updated_at  timestamptz NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX artists_name_trgm ON catalog.artists USING gin (name gin_trgm_ops)",
    """
    CREATE TABLE catalog.albums (
      id                 uuid CONSTRAINT albums_id_pk PRIMARY KEY,
      title              text NOT NULL,
      primary_artist_id  uuid CONSTRAINT albums_primary_artist_id_fk REFERENCES catalog.artists(id),
      release_date       date,
      mbid               uuid CONSTRAINT albums_mbid_uq UNIQUE,
      image_url          text,
      created_at         timestamptz NOT NULL DEFAULT now(),
      updated_at         timestamptz NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX albums_primary_artist_idx ON catalog.albums (primary_artist_id)",
    """
    CREATE TABLE catalog.tracks (
      id                   uuid CONSTRAINT tracks_id_pk PRIMARY KEY,
      title                text NOT NULL,
      album_id             uuid CONSTRAINT tracks_album_id_fk REFERENCES catalog.albums(id),
      duration_ms          integer NOT NULL
                           CONSTRAINT tracks_duration_ms_ck CHECK (duration_ms > 0),
      isrc                 text,
      mbid                 uuid,
      explicit             boolean,
      release_date         date,
      provider_popularity  real CONSTRAINT tracks_provider_popularity_ck
                           CHECK (provider_popularity BETWEEN 0 AND 1),
      status               text NOT NULL DEFAULT 'active'
                           CONSTRAINT tracks_status_ck
                           CHECK (status IN ('active','hidden','removed')),
      data_origin          text NOT NULL DEFAULT 'real'
                           CONSTRAINT tracks_data_origin_ck
                           CHECK (data_origin IN ('real','demo')),
      created_at           timestamptz NOT NULL DEFAULT now(),
      updated_at           timestamptz NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX tracks_album_idx ON catalog.tracks (album_id)",
    """
    CREATE TABLE catalog.track_artists (
      track_id   uuid NOT NULL CONSTRAINT track_artists_track_id_fk
                 REFERENCES catalog.tracks(id) ON DELETE CASCADE,
      artist_id  uuid NOT NULL CONSTRAINT track_artists_artist_id_fk
                 REFERENCES catalog.artists(id),
      role       text NOT NULL DEFAULT 'primary' CONSTRAINT track_artists_role_ck
                 CHECK (role IN ('primary','featured','remixer')),
      position   smallint NOT NULL DEFAULT 0,
      CONSTRAINT track_artists_pk PRIMARY KEY (track_id, artist_id, role)
    )
    """,
    "CREATE INDEX track_artists_artist_idx ON catalog.track_artists (artist_id)",
    """
    CREATE TABLE catalog.genres (
      id    smallint GENERATED ALWAYS AS IDENTITY CONSTRAINT genres_id_pk PRIMARY KEY,
      slug  text NOT NULL CONSTRAINT genres_slug_uq UNIQUE,
      name  text NOT NULL
    )
    """,
    """
    CREATE TABLE catalog.tags (
      id        integer GENERATED ALWAYS AS IDENTITY CONSTRAINT tags_id_pk PRIMARY KEY,
      slug      text NOT NULL CONSTRAINT tags_slug_uq UNIQUE,
      name      text NOT NULL,
      category  text NOT NULL CONSTRAINT tags_category_ck
                CHECK (category IN ('mood','theme','instrument','genre','other'))
    )
    """,
    """
    CREATE TABLE catalog.track_genres (
      track_id  uuid NOT NULL CONSTRAINT track_genres_track_id_fk
                REFERENCES catalog.tracks(id) ON DELETE CASCADE,
      genre_id  smallint NOT NULL CONSTRAINT track_genres_genre_id_fk
                REFERENCES catalog.genres(id),
      source    text NOT NULL CONSTRAINT track_genres_source_ck
                CHECK (source IN ('provider','mtg_jamendo','musicbrainz','admin')),
      weight    real NOT NULL DEFAULT 1.0 CONSTRAINT track_genres_weight_ck CHECK (weight > 0),
      CONSTRAINT track_genres_pk PRIMARY KEY (track_id, genre_id, source)
    )
    """,
    "CREATE INDEX track_genres_genre_idx ON catalog.track_genres (genre_id)",
    """
    CREATE TABLE catalog.track_tags (
      track_id  uuid NOT NULL CONSTRAINT track_tags_track_id_fk
                REFERENCES catalog.tracks(id) ON DELETE CASCADE,
      tag_id    integer NOT NULL CONSTRAINT track_tags_tag_id_fk REFERENCES catalog.tags(id),
      source    text NOT NULL CONSTRAINT track_tags_source_ck
                CHECK (source IN ('provider','mtg_jamendo','musicbrainz','lastfm','admin')),
      weight    real NOT NULL DEFAULT 1.0 CONSTRAINT track_tags_weight_ck CHECK (weight > 0),
      CONSTRAINT track_tags_pk PRIMARY KEY (track_id, tag_id, source)
    )
    """,
    "CREATE INDEX track_tags_tag_idx ON catalog.track_tags (tag_id)",
    """
    CREATE TABLE catalog.external_ids (
      entity_type  text NOT NULL CONSTRAINT external_ids_entity_type_ck
                   CHECK (entity_type IN ('artist','album','track')),
      entity_id    uuid NOT NULL,
      provider     text NOT NULL,
      external_id  text NOT NULL,
      url          text,
      CONSTRAINT external_ids_pk PRIMARY KEY (provider, entity_type, external_id)
    )
    """,
    "CREATE INDEX external_ids_entity_idx ON catalog.external_ids (entity_type, entity_id)",
    """
    CREATE TABLE catalog.track_sources (
      id                         uuid CONSTRAINT track_sources_id_pk PRIMARY KEY,
      track_id                   uuid NOT NULL CONSTRAINT track_sources_track_id_fk
                                 REFERENCES catalog.tracks(id) ON DELETE CASCADE,
      provider                   text NOT NULL CONSTRAINT track_sources_provider_ck
                                 CHECK (provider IN ('jamendo','local_file')),
      kind                       text NOT NULL CONSTRAINT track_sources_kind_ck
                                 CHECK (kind IN ('stream','file','embed')),
      external_ref               text NOT NULL,
      license_code               text NOT NULL CONSTRAINT track_sources_license_code_fk
                                 REFERENCES catalog.licenses(code),
      license_url                text NOT NULL,
      attribution_text           text NOT NULL,
      source_page_url            text NOT NULL,
      commercial_use_allowed     boolean NOT NULL,
      provider_download_allowed  boolean,
      analysis_allowed           boolean NOT NULL,
      priority                   smallint NOT NULL DEFAULT 100,
      status                     text NOT NULL DEFAULT 'active' CONSTRAINT track_sources_status_ck
                                 CHECK (status IN ('active','needs_recheck','unavailable')),
      last_checked_at            timestamptz,
      created_at                 timestamptz NOT NULL DEFAULT now(),
      CONSTRAINT track_sources_provider_ref_uq UNIQUE (provider, external_ref)
    )
    """,
    "CREATE INDEX track_sources_track_idx ON catalog.track_sources (track_id)",
    """
    CREATE INDEX track_sources_active_idx ON catalog.track_sources (track_id)
    WHERE status = 'active'
    """,
    """
    CREATE TABLE catalog.ingestion_runs (
      id           uuid CONSTRAINT ingestion_runs_id_pk PRIMARY KEY,
      provider     text NOT NULL,
      kind         text NOT NULL DEFAULT 'import' CONSTRAINT ingestion_runs_kind_ck
                   CHECK (kind IN ('import','removal')),
      started_at   timestamptz NOT NULL DEFAULT now(),
      finished_at  timestamptz,
      status       text NOT NULL CONSTRAINT ingestion_runs_status_ck
                   CHECK (status IN ('running','succeeded','failed','partial')),
      stats        jsonb NOT NULL DEFAULT '{}'
    )
    """,
    """
    CREATE INDEX ingestion_runs_provider_started_idx
    ON catalog.ingestion_runs (provider, started_at DESC)
    """,
)
_UPDATED_AT_TABLES = ("artists", "albums", "tracks")


def upgrade() -> None:
    for statement in _TABLES:
        op.execute(statement)
    for table in _UPDATED_AT_TABLES:
        op.execute(
            f"CREATE TRIGGER {table}_set_updated_at BEFORE UPDATE ON catalog.{table} "
            "FOR EACH ROW EXECUTE FUNCTION ops.set_updated_at()"
        )
    op.execute(
        postgresql.insert(_LICENSES)
        .values(_license_rows())
        .on_conflict_do_nothing(index_elements=["code"])
    )


def downgrade() -> None:
    for table in (
        "ingestion_runs",
        "track_sources",
        "external_ids",
        "track_tags",
        "track_genres",
        "tags",
        "genres",
        "track_artists",
        "tracks",
        "albums",
        "artists",
    ):
        op.drop_table(table, schema="catalog")
    codes = [row["code"] for row in _license_rows()]
    op.execute(sa.delete(_LICENSES).where(_LICENSES.c.code.in_(codes)))
