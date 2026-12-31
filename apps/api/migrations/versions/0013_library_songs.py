"""Songs from song reports can be liked, saved and put in playlists too.

Revision ID: 0013_library_songs
Revises: 0012_library
Created: 2026-12-31
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0013_library_songs"
down_revision: str | None = "0012_library"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Table, and the column that together with the track or song is unique.
_STATE = (
    ("track_ratings", "user_id"),
    ("library_tracks", "user_id"),
    ("playlist_tracks", "playlist_id"),
)
_ALL = ("feedback_events", *(table for table, _ in _STATE))


def upgrade() -> None:
    # Each row is about a catalogue track or a report song, as in activity.plays.
    for table, owner in _STATE:
        op.execute(
            f"""
            ALTER TABLE activity.{table}
              DROP CONSTRAINT {table}_pk,
              ADD COLUMN id bigint GENERATED ALWAYS AS IDENTITY CONSTRAINT {table}_id_pk PRIMARY KEY,
              ADD CONSTRAINT {table}_track_uq UNIQUE ({owner}, track_id)
            """
        )
    for table in _ALL:
        op.execute(
            f"""
            ALTER TABLE activity.{table}
              ALTER COLUMN track_id DROP NOT NULL,
              ADD COLUMN song_mbid uuid
                CONSTRAINT {table}_song_mbid_fk REFERENCES catalog.report_songs(mbid),
              ADD CONSTRAINT {table}_track_or_song_ck CHECK (num_nonnulls(track_id, song_mbid) = 1)
            """
        )
    for table, owner in _STATE:
        op.execute(
            f"ALTER TABLE activity.{table} "
            f"ADD CONSTRAINT {table}_song_uq UNIQUE ({owner}, song_mbid)"
        )


def downgrade() -> None:
    """Forgets every like, save and playlist entry of a song."""
    for table in _ALL:
        op.execute(f"DELETE FROM activity.{table} WHERE song_mbid IS NOT NULL")
        # Its constraints go with the column.
        op.execute(
            f"ALTER TABLE activity.{table} DROP COLUMN song_mbid, ALTER COLUMN track_id SET NOT NULL"
        )
    for table, owner in _STATE:
        op.execute(
            f"""
            ALTER TABLE activity.{table}
              DROP COLUMN id,
              DROP CONSTRAINT {table}_track_uq,
              ADD CONSTRAINT {table}_pk PRIMARY KEY ({owner}, track_id)
            """
        )
