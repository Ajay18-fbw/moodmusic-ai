"""Report songs and the song search cache (roadmap M1a, ADR-011).

Revision ID: 0002_report_songs
Revises: 0001_baseline
Created: 2026-12-22
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0002_report_songs"
down_revision: str | None = "0001_baseline"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE catalog.report_songs (
          mbid                uuid CONSTRAINT report_songs_mbid_pk PRIMARY KEY,
          title               text NOT NULL,
          artist_credit       text NOT NULL,
          artists             jsonb NOT NULL,
          disambiguation      text,
          album_mbid          uuid,
          album_title         text,
          first_release_date  text
            CONSTRAINT report_songs_first_release_date_ck
            CHECK (first_release_date ~ '^[0-9]{4}(-[0-9]{2}(-[0-9]{2})?)?$'),
          duration_ms         integer
            CONSTRAINT report_songs_duration_ms_ck CHECK (duration_ms > 0),
          source              text NOT NULL DEFAULT 'musicbrainz'
            CONSTRAINT report_songs_source_ck CHECK (source IN ('musicbrainz')),
          is_complete         boolean NOT NULL,
          retrieved_at        timestamptz NOT NULL,
          merged_into         uuid
            CONSTRAINT report_songs_merged_into_fk REFERENCES catalog.report_songs(mbid),
          created_at          timestamptz NOT NULL DEFAULT now(),
          updated_at          timestamptz NOT NULL DEFAULT now(),
          CONSTRAINT report_songs_album_ck CHECK ((album_mbid IS NULL) = (album_title IS NULL)),
          CONSTRAINT report_songs_not_merged_into_itself_ck CHECK (merged_into <> mbid)
        )
        """
    )
    op.execute(
        "CREATE TRIGGER report_songs_set_updated_at BEFORE UPDATE ON catalog.report_songs "
        "FOR EACH ROW EXECUTE FUNCTION ops.set_updated_at()"
    )
    op.execute(
        """
        CREATE TABLE catalog.song_search_cache (
          provider      text NOT NULL,
          query_hash    bytea NOT NULL
            CONSTRAINT song_search_cache_query_hash_ck CHECK (octet_length(query_hash) = 32),
          song_mbids    uuid[] NOT NULL,
          retrieved_at  timestamptz NOT NULL,
          CONSTRAINT song_search_cache_provider_query_hash_pk PRIMARY KEY (provider, query_hash)
        )
        """
    )
    op.execute(
        "CREATE INDEX song_search_cache_retrieved_idx ON catalog.song_search_cache (retrieved_at)"
    )


def downgrade() -> None:
    op.execute("DROP TABLE catalog.song_search_cache")
    op.execute("DROP TABLE catalog.report_songs")
