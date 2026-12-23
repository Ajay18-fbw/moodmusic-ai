"""Accounts: users, refresh-token sessions and security audit events (roadmap M2).

Revision ID: 0005_accounts
Revises: 0004_track_search
Created: 2026-12-23
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0005_accounts"
down_revision: str | None = "0004_track_search"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE identity.users (
          id                       uuid CONSTRAINT users_id_pk PRIMARY KEY,
          email                    citext NOT NULL CONSTRAINT users_email_uq UNIQUE,
          password_hash            text NOT NULL,
          display_name             text
            CONSTRAINT users_display_name_ck CHECK (char_length(display_name) BETWEEN 1 AND 50),
          timezone                 text NOT NULL DEFAULT 'UTC',
          role                     text NOT NULL DEFAULT 'user'
            CONSTRAINT users_role_ck CHECK (role IN ('user','admin')),
          status                   text NOT NULL DEFAULT 'active'
            CONSTRAINT users_status_ck
            CHECK (status IN ('active','pending_deletion','disabled')),
          age_confirmed_at         timestamptz NOT NULL,
          email_verified_at        timestamptz,
          onboarding_completed_at  timestamptz,
          deletion_requested_at    timestamptz,
          data_origin              text NOT NULL DEFAULT 'real'
            CONSTRAINT users_data_origin_ck CHECK (data_origin IN ('real','demo')),
          created_at               timestamptz NOT NULL DEFAULT now(),
          updated_at               timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        "CREATE TRIGGER users_set_updated_at BEFORE UPDATE ON identity.users "
        "FOR EACH ROW EXECUTE FUNCTION ops.set_updated_at()"
    )
    op.execute(
        """
        CREATE TABLE identity.auth_sessions (
          id                  uuid CONSTRAINT auth_sessions_id_pk PRIMARY KEY,
          user_id             uuid NOT NULL
            CONSTRAINT auth_sessions_user_id_fk
            REFERENCES identity.users(id) ON DELETE CASCADE,
          family_id           uuid NOT NULL,
          family_started_at   timestamptz NOT NULL,
          refresh_token_hash  bytea NOT NULL
            CONSTRAINT auth_sessions_refresh_token_hash_uq UNIQUE
            CONSTRAINT auth_sessions_refresh_token_hash_ck
            CHECK (octet_length(refresh_token_hash) = 32),
          user_agent_summary  text
            CONSTRAINT auth_sessions_user_agent_summary_ck
            CHECK (char_length(user_agent_summary) <= 120),
          issued_at           timestamptz NOT NULL DEFAULT now(),
          expires_at          timestamptz NOT NULL,
          rotated_at          timestamptz,
          revoked_at          timestamptz,
          revoke_reason       text
            CONSTRAINT auth_sessions_revoke_reason_ck
            CHECK (revoke_reason IN
              ('logout','reuse_detected','password_change','account_deletion','admin'))
        )
        """
    )
    op.execute("CREATE INDEX auth_sessions_user_idx ON identity.auth_sessions (user_id)")
    op.execute("CREATE INDEX auth_sessions_family_idx ON identity.auth_sessions (family_id)")
    op.execute(
        """
        CREATE TABLE ops.audit_events (
          id          bigint GENERATED ALWAYS AS IDENTITY
            CONSTRAINT audit_events_id_pk PRIMARY KEY,
          actor_ref   text,
          action      text NOT NULL
            CONSTRAINT audit_events_action_ck CHECK (action IN (
              'login_success','login_failed','logout','refresh_reuse_detected',
              'password_changed','consent_changed','export_requested','export_completed',
              'deletion_requested','deletion_cancelled','deletion_completed',
              'admin_metrics_viewed')),
          metadata    jsonb NOT NULL DEFAULT '{}',
          created_at  timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("CREATE INDEX audit_events_time_idx ON ops.audit_events (created_at)")


def downgrade() -> None:
    op.execute("DROP TABLE ops.audit_events")
    op.execute("DROP TABLE identity.auth_sessions")
    op.execute("DROP TABLE identity.users")
