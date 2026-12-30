"""Privacy choices: an append-only ledger of consents (roadmap M2, FR-ACC-07).

Revision ID: 0009_consents
Revises: 0008_data_requests
Created: 2026-12-30
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0009_consents"
down_revision: str | None = "0008_data_requests"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE identity.consents (
          id              bigint GENERATED ALWAYS AS IDENTITY
            CONSTRAINT consents_id_pk PRIMARY KEY,
          user_id         uuid NOT NULL
            CONSTRAINT consents_user_id_fk REFERENCES identity.users(id) ON DELETE CASCADE,
          purpose         text NOT NULL
            CONSTRAINT consents_purpose_ck CHECK (purpose IN
              ('mood_tracking','wellbeing_insights','product_analytics',
               'companion_personal_context','research')),
          granted         boolean NOT NULL,
          policy_version  text NOT NULL,
          source          text NOT NULL
            CONSTRAINT consents_source_ck
            CHECK (source IN ('onboarding','settings','api','system')),
          created_at      timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    # By id, not created_at: now() is when a transaction started, not the order of the answers.
    op.execute("CREATE INDEX consents_current_idx ON identity.consents (user_id, purpose, id DESC)")
    op.execute(
        """
        CREATE VIEW identity.current_consents AS
        SELECT DISTINCT ON (user_id, purpose)
          user_id, purpose, granted, policy_version, created_at
        FROM identity.consents
        ORDER BY user_id, purpose, id DESC
        """
    )


def downgrade() -> None:
    op.execute("DROP VIEW identity.current_consents")
    op.execute("DROP TABLE identity.consents")
