"""Account deletion requests (roadmap M2, FR-ACC-09).

Revision ID: 0008_data_requests
Revises: 0007_song_mood_ratings
Created: 2026-12-27
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0008_data_requests"
down_revision: str | None = "0007_song_mood_ratings"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Outlives the user: after restoring a backup, subject_ref says whose data to delete again.
    op.execute(
        """
        CREATE TABLE ops.data_requests (
          id             uuid CONSTRAINT data_requests_id_pk PRIMARY KEY,
          user_id        uuid
            CONSTRAINT data_requests_user_id_fk
            REFERENCES identity.users(id) ON DELETE SET NULL,
          subject_ref    text NOT NULL,
          type           text NOT NULL
            CONSTRAINT data_requests_type_ck
            CHECK (type IN ('export','deletion','wellbeing_deletion')),
          status         text NOT NULL
            CONSTRAINT data_requests_status_ck
            CHECK (status IN ('pending','processing','completed','cancelled','failed')),
          artifact_key   text,
          requested_at   timestamptz NOT NULL DEFAULT now(),
          scheduled_for  timestamptz,
          completed_at   timestamptz
        )
        """
    )
    op.execute("CREATE INDEX data_requests_user_idx ON ops.data_requests (user_id)")
    op.execute(
        "CREATE UNIQUE INDEX data_requests_one_pending_uq ON ops.data_requests (user_id, type) "
        "WHERE status = 'pending'"
    )


def downgrade() -> None:
    op.execute("DROP TABLE ops.data_requests")
