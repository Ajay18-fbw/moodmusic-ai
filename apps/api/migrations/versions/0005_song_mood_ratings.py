"""One-tap mood ratings of report songs (roadmap M2, FR-REP-03).

Revision ID: 0005_song_mood_ratings
Revises: 0004_accounts
Created: 2026-12-23
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0005_song_mood_ratings"
down_revision: str | None = "0004_accounts"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE activity.song_mood_ratings (
          user_id      uuid NOT NULL
            CONSTRAINT song_mood_ratings_user_id_fk
            REFERENCES identity.users(id) ON DELETE CASCADE,
          song_mbid    uuid NOT NULL
            CONSTRAINT song_mood_ratings_song_mbid_fk REFERENCES catalog.report_songs(mbid),
          mood         text NOT NULL
            CONSTRAINT song_mood_ratings_mood_ck
            CHECK (mood IN ('happy','sad','calm','energetic')),
          data_origin  text NOT NULL DEFAULT 'real'
            CONSTRAINT song_mood_ratings_data_origin_ck CHECK (data_origin IN ('real','demo')),
          created_at   timestamptz NOT NULL DEFAULT now(),
          updated_at   timestamptz NOT NULL DEFAULT now(),
          CONSTRAINT song_mood_ratings_user_id_song_mbid_pk PRIMARY KEY (user_id, song_mbid)
        )
        """
    )
    op.execute("CREATE INDEX song_mood_ratings_song_idx ON activity.song_mood_ratings (song_mbid)")
    op.execute(
        "CREATE TRIGGER song_mood_ratings_set_updated_at BEFORE UPDATE "
        "ON activity.song_mood_ratings FOR EACH ROW EXECUTE FUNCTION ops.set_updated_at()"
    )
    # Ratings of a merged recording count for the surviving one, so merges are read backwards.
    op.execute(
        "CREATE INDEX report_songs_merged_into_idx ON catalog.report_songs (merged_into) "
        "WHERE merged_into IS NOT NULL"
    )


def downgrade() -> None:
    op.execute("DROP INDEX catalog.report_songs_merged_into_idx")
    op.execute("DROP TABLE activity.song_mood_ratings")
