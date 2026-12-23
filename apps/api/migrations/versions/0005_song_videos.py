"""YouTube videos found for report songs, kept for less than the 30 days YouTube allows.

Revision ID: 0005_song_videos
Revises: 0004_track_search
Created: 2026-12-23
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0005_song_videos"
down_revision: str | None = "0004_track_search"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE catalog.song_videos (
          song_mbid     uuid CONSTRAINT song_videos_song_mbid_pk PRIMARY KEY
                        CONSTRAINT song_videos_song_mbid_fk
                        REFERENCES catalog.report_songs(mbid) ON DELETE CASCADE,
          videos        jsonb NOT NULL
                        CONSTRAINT song_videos_videos_ck CHECK (jsonb_typeof(videos) = 'array'),
          retrieved_at  timestamptz NOT NULL
        )
        """
    )
    op.execute("CREATE INDEX song_videos_retrieved_idx ON catalog.song_videos (retrieved_at)")


def downgrade() -> None:
    op.execute("DROP TABLE catalog.song_videos")
