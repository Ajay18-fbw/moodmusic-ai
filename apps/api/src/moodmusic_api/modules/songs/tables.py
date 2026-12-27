"""Table definitions used to build queries. The schema itself is owned by the migrations."""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg

metadata = sa.MetaData()

report_songs = sa.Table(
    "report_songs",
    metadata,
    sa.Column("mbid", sa.Uuid(), primary_key=True),
    sa.Column("title", sa.Text()),
    sa.Column("artist_credit", sa.Text()),
    sa.Column("artists", pg.JSONB()),
    sa.Column("disambiguation", sa.Text()),
    sa.Column("album_mbid", sa.Uuid()),
    sa.Column("album_title", sa.Text()),
    sa.Column("first_release_date", sa.Text()),
    sa.Column("duration_ms", sa.Integer()),
    sa.Column("is_complete", sa.Boolean()),
    sa.Column("retrieved_at", sa.DateTime(timezone=True)),
    sa.Column("merged_into", sa.Uuid()),
    schema="catalog",
)

song_search_cache = sa.Table(
    "song_search_cache",
    metadata,
    sa.Column("provider", sa.Text(), primary_key=True),
    sa.Column("query_hash", sa.LargeBinary(), primary_key=True),
    sa.Column("song_mbids", pg.ARRAY(sa.Uuid())),
    sa.Column("retrieved_at", sa.DateTime(timezone=True)),
    schema="catalog",
)

song_videos = sa.Table(
    "song_videos",
    metadata,
    sa.Column("song_mbid", sa.Uuid(), primary_key=True),
    sa.Column("videos", pg.JSONB()),
    sa.Column("retrieved_at", sa.DateTime(timezone=True)),
    schema="catalog",
)
