"""Mood check-ins, stored only with the user's consent (roadmap M4, FR-MOOD-01, 02 and 04).

Revision ID: 0011_mood_checkins
Revises: 0010_plays
Created: 2026-12-31
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0011_mood_checkins"
down_revision: str | None = "0010_plays"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE wellbeing.mood_checkins (
          id               uuid CONSTRAINT mood_checkins_id_pk PRIMARY KEY,
          user_id          uuid NOT NULL
            CONSTRAINT mood_checkins_user_id_fk REFERENCES identity.users(id) ON DELETE CASCADE,
          valence          double precision NOT NULL
            CONSTRAINT mood_checkins_valence_ck CHECK (valence BETWEEN -1 AND 1),
          arousal          double precision NOT NULL
            CONSTRAINT mood_checkins_arousal_ck CHECK (arousal BETWEEN -1 AND 1),
          energy           smallint CONSTRAINT mood_checkins_energy_ck CHECK (energy BETWEEN 1 AND 5),
          stress           smallint CONSTRAINT mood_checkins_stress_ck CHECK (stress BETWEEN 1 AND 5),
          focus            smallint CONSTRAINT mood_checkins_focus_ck CHECK (focus BETWEEN 1 AND 5),
          labels           text[] NOT NULL DEFAULT '{}'
            CONSTRAINT mood_checkins_labels_ck
            CHECK (labels <@ ARRAY['calm','content','happy','excited','tense','stressed',
                                   'sad','tired','bored','focused','restless','neutral']::text[]),
          note_ciphertext  bytea,
          note_key_id      text,
          desired_goal     text
            CONSTRAINT mood_checkins_desired_goal_ck
            CHECK (desired_goal IN ('focus','relax','energise','uplift','wind_down',
                                    'match_mood','explore')),
          desired_valence  double precision
            CONSTRAINT mood_checkins_desired_valence_ck CHECK (desired_valence BETWEEN -1 AND 1),
          desired_arousal  double precision
            CONSTRAINT mood_checkins_desired_arousal_ck CHECK (desired_arousal BETWEEN -1 AND 1),
          activity         text
            CONSTRAINT mood_checkins_activity_ck
            CHECK (activity IN ('working','studying','commuting','exercising','relaxing',
                                'socialising','other')),
          data_origin      text NOT NULL DEFAULT 'real'
            CONSTRAINT mood_checkins_data_origin_ck CHECK (data_origin IN ('real','demo')),
          created_at       timestamptz NOT NULL DEFAULT now(),
          CONSTRAINT mood_checkins_note_key_ck
            CHECK ((note_ciphertext IS NULL) = (note_key_id IS NULL)),
          CONSTRAINT mood_checkins_desired_point_ck
            CHECK ((desired_valence IS NULL) = (desired_arousal IS NULL))
        )
        """
    )
    # IDs are UUIDv7, so their order is the order of the check-ins.
    op.execute("CREATE INDEX mood_checkins_user_idx ON wellbeing.mood_checkins (user_id, id DESC)")


def downgrade() -> None:
    op.execute("DROP TABLE wellbeing.mood_checkins")
