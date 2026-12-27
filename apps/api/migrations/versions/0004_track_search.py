"""Search documents for playable tracks, filled for tracks that are already imported.

`catalog.refresh_track_search` is the only place that builds a document, so this migration and
the import cannot disagree. `catalog.fold_text` must also be applied to search text.

Revision ID: 0004_track_search
Revises: 0003_catalog
Created: 2026-12-23
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0004_track_search"
down_revision: str | None = "0003_catalog"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_UPGRADE = (
    """
    CREATE FUNCTION catalog.fold_text(value text) RETURNS text
    LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $$
      -- Lower case, without accents: "Beyoncé" and "beyonce" are the same search.
      SELECT normalize(regexp_replace(normalize(lower(value), NFKD), '[\u0300-\u036f]', '', 'g'), NFKC)
    $$
    """,
    """
    CREATE TABLE catalog.track_search (
      track_id      uuid CONSTRAINT track_search_track_id_pk PRIMARY KEY
                    CONSTRAINT track_search_track_id_fk
                    REFERENCES catalog.tracks(id) ON DELETE CASCADE,
      document      tsvector NOT NULL,
      title_artist  text NOT NULL
    )
    """,
    "CREATE INDEX track_search_fts ON catalog.track_search USING gin (document)",
    """
    CREATE INDEX track_search_trgm ON catalog.track_search
    USING gin (title_artist gin_trgm_ops)
    """,
    """
    CREATE FUNCTION catalog.refresh_track_search(track_ids uuid[]) RETURNS void
    LANGUAGE sql AS $$
      INSERT INTO catalog.track_search (track_id, document, title_artist)
      SELECT
        t.id,
        -- 'simple': titles come in many languages, so no stemming and no stop words.
        setweight(to_tsvector('simple', catalog.fold_text(t.title)), 'A')
          || setweight(to_tsvector('simple', catalog.fold_text(coalesce(names.artists, ''))), 'B')
          || setweight(to_tsvector('simple', catalog.fold_text(coalesce(al.title, ''))), 'C')
          || setweight(to_tsvector('simple', catalog.fold_text(coalesce(labels.words, ''))), 'D'),
        catalog.fold_text(concat_ws(' ', t.title, names.artists))
      FROM catalog.tracks t
      LEFT JOIN catalog.albums al ON al.id = t.album_id
      LEFT JOIN LATERAL (
        SELECT string_agg(a.name, ' ' ORDER BY ta.position, a.name) AS artists
        FROM catalog.track_artists ta JOIN catalog.artists a ON a.id = ta.artist_id
        WHERE ta.track_id = t.id
      ) names ON true
      LEFT JOIN LATERAL (
        SELECT string_agg(name, ' ') AS words FROM (
          SELECT g.name FROM catalog.track_genres tg JOIN catalog.genres g ON g.id = tg.genre_id
          WHERE tg.track_id = t.id
          UNION
          SELECT tag.name FROM catalog.track_tags tt JOIN catalog.tags tag ON tag.id = tt.tag_id
          WHERE tt.track_id = t.id
        ) label
      ) labels ON true
      WHERE t.id = ANY(track_ids)
      ON CONFLICT (track_id) DO UPDATE
      SET document = excluded.document, title_artist = excluded.title_artist
    $$
    """,
    "SELECT catalog.refresh_track_search(ARRAY(SELECT id FROM catalog.tracks))",
)


def upgrade() -> None:
    for statement in _UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    op.execute("DROP FUNCTION catalog.refresh_track_search(uuid[])")
    op.drop_table("track_search", schema="catalog")
    op.execute("DROP FUNCTION catalog.fold_text(text)")
