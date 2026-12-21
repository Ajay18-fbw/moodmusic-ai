"""Baseline: extensions, module schemas, shared trigger function, reference tables and seeds.

Scope (M0). Module tables arrive with their milestones: catalog content and the
genre/tag taxonomy (M1, taken from the MTG-Jamendo tag list found by the M0 data
spike), identity and audit (M2), intel incl. feature_sets v1 (M3, when the extractor
version is known), wellbeing and activity (M2/M4), the rest of reco (M5).

Revision ID: 0001_baseline
Revises:
Created: 2026-12-21
"""

import json
from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_baseline"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

EXTENSIONS = ("vector", "pg_trgm", "citext", "pgcrypto")
SCHEMAS = ("identity", "catalog", "intel", "wellbeing", "activity", "reco", "ops")

# ---------------------------------------------------------------- reference data (frozen here)
# (suffix, 4.0 name, 3.0 name, allows_commercial, share_alike, no_derivatives)
_CC_VARIANTS = (
    ("BY", "Attribution", "Attribution", True, False, False),
    ("BY-SA", "Attribution-ShareAlike", "Attribution-ShareAlike", True, True, False),
    ("BY-ND", "Attribution-NoDerivatives", "Attribution-NoDerivs", True, False, True),
    ("BY-NC", "Attribution-NonCommercial", "Attribution-NonCommercial", False, False, False),
    (
        "BY-NC-SA",
        "Attribution-NonCommercial-ShareAlike",
        "Attribution-NonCommercial-ShareAlike",
        False,
        True,
        False,
    ),
    (
        "BY-NC-ND",
        "Attribution-NonCommercial-NoDerivatives",
        "Attribution-NonCommercial-NoDerivs",
        False,
        False,
        True,
    ),
)
_CC_VERSIONS = (("4.0", "International"), ("3.0", "Unported"))


def _license_rows() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = [
        {
            "code": "CC0-1.0",
            "name": "Creative Commons Zero v1.0 Universal (public domain dedication)",
            "url": "https://creativecommons.org/publicdomain/zero/1.0/",
            "allows_commercial": True,
            "requires_attribution": False,
            "share_alike": False,
            "no_derivatives": False,
        }
    ]
    for version, port in _CC_VERSIONS:
        for suffix, name_4, name_3, commercial, share_alike, no_derivs in _CC_VARIANTS:
            name = name_4 if version == "4.0" else name_3
            rows.append(
                {
                    "code": f"CC-{suffix}-{version}",
                    "name": f"Creative Commons {name} {version} {port}",
                    "url": f"https://creativecommons.org/licenses/{suffix.lower()}/{version}/",
                    "allows_commercial": commercial,
                    "requires_attribution": True,
                    "share_alike": share_alike,
                    "no_derivatives": no_derivs,
                }
            )
    return rows


# RECOMMENDATION_ENGINE.md section 12. Every number is an initial hypothesis to be tuned.
HYBRID_1_0_0_CONFIG: dict[str, Any] = {
    "version": "hybrid-1.0.0",
    "weights": {
        "mood_fit": 0.35,
        "taste": 0.25,
        "similarity": 0.15,
        "context": 0.15,
        "novelty": 0.10,
        "penalty": 0.30,
    },
    "mood_fit": {"tau": 0.35, "missing_prediction_sigma": 0.6},
    "taste": {
        "signal_weights": {
            "like": 1.0,
            "save": 1.0,
            "onboarding": 0.8,
            "complete": 0.4,
            "replay": 0.3,
            "dislike": -1.0,
            "not_for_me": -0.8,
            "early_skip": -0.3,
        },
        "half_life_days": 60,
        "negative_beta": 0.5,
        "cold_start_k": 10,
        "prior": {"genre_match": 0.6, "popularity": 0.4},
    },
    "goal_targets": {
        "focus": [0.1, -0.2],
        "relax": [0.4, -0.6],
        "energise": [0.5, 0.7],
        "uplift": [0.7, 0.3],
        "wind_down": [0.2, -0.8],
    },
    "filters": {"recent_hours": 24, "artist_dislike_threshold": 2, "artist_block_days": 30},
    "penalty": {"skipped_artist": 0.6, "played_7d": 0.4, "wrong_for_goal": 0.5},
    "rerank": {"mmr_lambda": 0.75, "pool": 200, "artist_cap_per_20": 2, "no_shared_artist_top": 3},
    "exploration": {"enabled": False, "epsilon": 0.10, "min_position": 4, "min_mood_fit": 0.5},
    "explanations": {"min_contribution": 0.08, "max_reasons": 3},
}


def upgrade() -> None:
    for extension in EXTENSIONS:
        op.execute(f'CREATE EXTENSION IF NOT EXISTS "{extension}"')
    for schema in SCHEMAS:
        op.execute(f"CREATE SCHEMA IF NOT EXISTS {schema}")

    op.execute(
        """
        CREATE FUNCTION ops.set_updated_at() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
          NEW.updated_at := now();
          RETURN NEW;
        END;
        $$
        """
    )

    licenses = op.create_table(
        "licenses",
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("allows_commercial", sa.Boolean(), nullable=False),
        sa.Column("requires_attribution", sa.Boolean(), nullable=False),
        sa.Column("share_alike", sa.Boolean(), nullable=False),
        sa.Column("no_derivatives", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("code", name="licenses_code_pk"),
        schema="catalog",
    )

    algorithm_versions = op.create_table(
        "algorithm_versions",
        sa.Column("version", sa.Text(), nullable=False),
        sa.Column("config", postgresql.JSONB(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("version", name="algorithm_versions_version_pk"),
        schema="reco",
    )

    op.create_table(
        "job_runs",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("job_name", sa.Text(), nullable=False),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column(
            "stats", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False
        ),
        sa.Column("error", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id", name="job_runs_id_pk"),
        sa.CheckConstraint("status IN ('running','succeeded','failed')", name="job_runs_status_ck"),
        schema="ops",
    )
    op.create_index(
        "job_runs_job_started_idx",
        "job_runs",
        ["job_name", sa.text("started_at DESC")],
        schema="ops",
    )

    op.create_table(
        "feature_flags",
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column(
            "payload", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("key", name="feature_flags_key_pk"),
        schema="ops",
    )
    op.execute(
        "CREATE TRIGGER feature_flags_set_updated_at BEFORE UPDATE ON ops.feature_flags "
        "FOR EACH ROW EXECUTE FUNCTION ops.set_updated_at()"
    )

    # Idempotent reference seeds (safe to re-run).
    license_insert = postgresql.insert(licenses).values(_license_rows())
    op.execute(
        license_insert.on_conflict_do_update(
            index_elements=["code"],
            set_={
                column: license_insert.excluded[column]
                for column in (
                    "name",
                    "url",
                    "allows_commercial",
                    "requires_attribution",
                    "share_alike",
                    "no_derivatives",
                )
            },
        )
    )
    op.execute(
        postgresql.insert(algorithm_versions)
        .values(
            version="hybrid-1.0.0",
            # JSON text cast to JSONB renders both online and in offline `--sql` mode;
            # a dict bind value has no literal form for offline SQL.
            config=sa.cast(
                sa.literal(json.dumps(HYBRID_1_0_0_CONFIG, sort_keys=True), type_=sa.Text()),
                postgresql.JSONB,
            ),
            description=(
                "Hybrid content + uncertainty-aware mood-fit scorer, version 1. "
                "Weights are initial hypotheses (RECOMMENDATION_ENGINE.md section 12)."
            ),
        )
        .on_conflict_do_nothing(index_elements=["version"])
    )


def downgrade() -> None:
    op.drop_table("feature_flags", schema="ops")
    op.drop_index("job_runs_job_started_idx", table_name="job_runs", schema="ops")
    op.drop_table("job_runs", schema="ops")
    op.drop_table("algorithm_versions", schema="reco")
    op.drop_table("licenses", schema="catalog")
    op.execute("DROP FUNCTION ops.set_updated_at()")
    for schema in reversed(SCHEMAS):
        op.execute(f"DROP SCHEMA IF EXISTS {schema}")
    for extension in reversed(EXTENSIONS):
        op.execute(f'DROP EXTENSION IF EXISTS "{extension}"')
