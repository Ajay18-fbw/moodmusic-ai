"""Listening history (roadmap M2, FR-PLY-05 and FR-HIS-01).

Revision ID: 0010_plays
Revises: 0009_consents
Created: 2026-12-31
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0010_plays"
down_revision: str | None = "0009_consents"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # A play is of a catalogue track, or of a report song in YouTube's player. YouTube's player
    # does not tell us how much was heard, so songs have only a start time.
    # Removing a provider deletes its tracks, and the plays of them with it.
    op.execute(
        """
        CREATE TABLE activity.plays (
          id                 bigint GENERATED ALWAYS AS IDENTITY
            CONSTRAINT plays_id_pk PRIMARY KEY,
          user_id            uuid NOT NULL
            CONSTRAINT plays_user_id_fk REFERENCES identity.users(id) ON DELETE CASCADE,
          track_id           uuid
            CONSTRAINT plays_track_id_fk REFERENCES catalog.tracks(id) ON DELETE CASCADE,
          song_mbid          uuid
            CONSTRAINT plays_song_mbid_fk REFERENCES catalog.report_songs(mbid),
          source_provider    text NOT NULL,
          started_at         timestamptz NOT NULL DEFAULT now(),
          ended_at           timestamptz,
          ms_played          integer CONSTRAINT plays_ms_played_ck CHECK (ms_played >= 0),
          track_duration_ms  integer
            CONSTRAINT plays_track_duration_ms_ck CHECK (track_duration_ms > 0),
          end_reason         text
            CONSTRAINT plays_end_reason_ck
            CHECK (end_reason IN ('completed','skipped','stopped','error')),
          completed          boolean NOT NULL GENERATED ALWAYS AS
            (coalesce(ms_played >= 0.8 * track_duration_ms, false)) STORED,
          skipped_early      boolean NOT NULL GENERATED ALWAYS AS
            (coalesce(end_reason = 'skipped' AND ms_played < 30000, false)) STORED,
          data_origin        text NOT NULL DEFAULT 'real'
            CONSTRAINT plays_data_origin_ck CHECK (data_origin IN ('real','demo')),
          CONSTRAINT plays_track_or_song_ck CHECK (num_nonnulls(track_id, song_mbid) = 1),
          CONSTRAINT plays_measured_ck CHECK (
            (track_id IS NOT NULL) = (ms_played IS NOT NULL)
            AND (track_id IS NOT NULL) = (track_duration_ms IS NOT NULL)
            AND (track_id IS NOT NULL OR end_reason IS NULL))
        )
        """
    )
    op.execute("CREATE INDEX plays_user_idx ON activity.plays (user_id, id DESC)")
    op.execute("CREATE INDEX plays_track_idx ON activity.plays (track_id)")


def downgrade() -> None:
    op.execute("DROP TABLE activity.plays")
