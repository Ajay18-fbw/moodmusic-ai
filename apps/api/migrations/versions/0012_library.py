"""Likes, saved tracks and playlists (roadmap M4, FR-FB-01, FR-PL-01 and FR-PL-02).

Revision ID: 0012_library
Revises: 0011_mood_checkins
Created: 2026-12-31
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0012_library"
down_revision: str | None = "0011_mood_checkins"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Removing a provider deletes its tracks, and with them everything here that points to them.
_USER = "uuid NOT NULL CONSTRAINT {}_user_id_fk REFERENCES identity.users(id) ON DELETE CASCADE"
_TRACK = "uuid NOT NULL CONSTRAINT {}_track_id_fk REFERENCES catalog.tracks(id) ON DELETE CASCADE"


def upgrade() -> None:
    op.execute(
        f"""
        CREATE TABLE activity.feedback_events (
          id           bigint GENERATED ALWAYS AS IDENTITY
            CONSTRAINT feedback_events_id_pk PRIMARY KEY,
          user_id      {_USER.format("feedback_events")},
          track_id     {_TRACK.format("feedback_events")},
          type         text NOT NULL
            CONSTRAINT feedback_events_type_ck
            CHECK (type IN ('like','unlike','dislike','undislike','save','unsave')),
          data_origin  text NOT NULL DEFAULT 'real'
            CONSTRAINT feedback_events_data_origin_ck CHECK (data_origin IN ('real','demo')),
          created_at   timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("CREATE INDEX feedback_events_user_idx ON activity.feedback_events (user_id, id)")
    op.execute(
        f"""
        CREATE TABLE activity.track_ratings (
          user_id     {_USER.format("track_ratings")},
          track_id    {_TRACK.format("track_ratings")},
          rating      smallint NOT NULL
            CONSTRAINT track_ratings_rating_ck CHECK (rating IN (-1, 1)),
          updated_at  timestamptz NOT NULL DEFAULT now(),
          CONSTRAINT track_ratings_pk PRIMARY KEY (user_id, track_id)
        )
        """
    )
    op.execute(
        f"""
        CREATE TABLE activity.library_tracks (
          user_id   {_USER.format("library_tracks")},
          track_id  {_TRACK.format("library_tracks")},
          saved_at  timestamptz NOT NULL DEFAULT now(),
          CONSTRAINT library_tracks_pk PRIMARY KEY (user_id, track_id)
        )
        """
    )
    op.execute(
        f"""
        CREATE TABLE activity.playlists (
          id           uuid CONSTRAINT playlists_id_pk PRIMARY KEY,
          user_id      {_USER.format("playlists")},
          name         text NOT NULL
            CONSTRAINT playlists_name_ck CHECK (char_length(name) BETWEEN 1 AND 100),
          description  text
            CONSTRAINT playlists_description_ck CHECK (char_length(description) <= 500),
          data_origin  text NOT NULL DEFAULT 'real'
            CONSTRAINT playlists_data_origin_ck CHECK (data_origin IN ('real','demo')),
          created_at   timestamptz NOT NULL DEFAULT now(),
          updated_at   timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("CREATE INDEX playlists_user_idx ON activity.playlists (user_id)")
    op.execute(
        f"""
        CREATE TABLE activity.playlist_tracks (
          playlist_id  uuid NOT NULL
            CONSTRAINT playlist_tracks_playlist_id_fk
            REFERENCES activity.playlists(id) ON DELETE CASCADE,
          track_id     {_TRACK.format("playlist_tracks")},
          position     integer NOT NULL,
          added_at     timestamptz NOT NULL DEFAULT now(),
          CONSTRAINT playlist_tracks_pk PRIMARY KEY (playlist_id, track_id),
          CONSTRAINT playlist_tracks_position_uq UNIQUE (playlist_id, position)
            DEFERRABLE INITIALLY DEFERRED
        )
        """
    )
    for table in ("feedback_events", "track_ratings", "library_tracks", "playlist_tracks"):
        op.execute(f"CREATE INDEX {table}_track_idx ON activity.{table} (track_id)")


def downgrade() -> None:
    for table in (
        "playlist_tracks",
        "playlists",
        "library_tracks",
        "track_ratings",
        "feedback_events",
    ):
        op.execute(f"DROP TABLE activity.{table}")
