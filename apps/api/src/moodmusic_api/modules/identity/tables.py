"""Table definitions used to build queries. The schema itself is owned by the migrations."""

from __future__ import annotations

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg

metadata = sa.MetaData()

users = sa.Table(
    "users",
    metadata,
    sa.Column("id", sa.Uuid(), primary_key=True),
    sa.Column("email", pg.CITEXT()),
    sa.Column("password_hash", sa.Text()),
    sa.Column("display_name", sa.Text()),
    sa.Column("timezone", sa.Text()),
    sa.Column("role", sa.Text()),
    sa.Column("status", sa.Text()),
    sa.Column("age_confirmed_at", sa.DateTime(timezone=True)),
    sa.Column("email_verified_at", sa.DateTime(timezone=True)),
    sa.Column("onboarding_completed_at", sa.DateTime(timezone=True)),
    sa.Column("deletion_requested_at", sa.DateTime(timezone=True)),
    sa.Column("created_at", sa.DateTime(timezone=True)),
    schema="identity",
)

auth_sessions = sa.Table(
    "auth_sessions",
    metadata,
    sa.Column("id", sa.Uuid(), primary_key=True),
    sa.Column("user_id", sa.Uuid()),
    sa.Column("family_id", sa.Uuid()),
    sa.Column("family_started_at", sa.DateTime(timezone=True)),
    sa.Column("refresh_token_hash", sa.LargeBinary()),
    sa.Column("user_agent_summary", sa.Text()),
    sa.Column("issued_at", sa.DateTime(timezone=True)),
    sa.Column("expires_at", sa.DateTime(timezone=True)),
    sa.Column("rotated_at", sa.DateTime(timezone=True)),
    sa.Column("revoked_at", sa.DateTime(timezone=True)),
    sa.Column("revoke_reason", sa.Text()),
    schema="identity",
)

consents = sa.Table(
    "consents",
    metadata,
    sa.Column("id", sa.BigInteger(), primary_key=True),
    sa.Column("user_id", sa.Uuid()),
    sa.Column("purpose", sa.Text()),
    sa.Column("granted", sa.Boolean()),
    sa.Column("policy_version", sa.Text()),
    sa.Column("source", sa.Text()),
    sa.Column("created_at", sa.DateTime(timezone=True)),
    schema="identity",
)

# A view: the newest row of each purpose.
current_consents = sa.Table(
    "current_consents",
    metadata,
    sa.Column("user_id", sa.Uuid()),
    sa.Column("purpose", sa.Text()),
    sa.Column("granted", sa.Boolean()),
    sa.Column("policy_version", sa.Text()),
    sa.Column("created_at", sa.DateTime(timezone=True)),
    schema="identity",
)
