# MoodMusic AI: Database Schema

Version 0.1 (draft for approval) · 2026-12-20 · PostgreSQL 17+ with `vector` (pgvector), `pg_trgm`, `citext`, `pgcrypto`

The DDL below is **design-level**. The authoritative schema will be the Alembic migrations created from it in M0–M2. Types, constraints and indexes are meant to be implemented as written unless a migration review changes them, and any such change must update this document.

---

## 1. Conventions

| Topic | Convention |
|---|---|
| Schemas | One per owning module: `identity`, `catalog`, `intel`, `wellbeing`, `activity`, `reco`, `companion` (V2), `ops`. Write access goes only through the owning module ([SYSTEM_ARCHITECTURE.md](SYSTEM_ARCHITECTURE.md) §4). |
| Primary keys | `uuid` (UUIDv7, generated in the application) for entities. `bigint GENERATED ALWAYS AS IDENTITY` for high-volume event tables. |
| Timestamps | `timestamptz`, always UTC. `created_at` / `updated_at` default `now()`. `updated_at` is maintained by a trigger. |
| Naming | `snake_case`. Tables are plural. Foreign keys are `<entity>_id`. Constraints are named `<table>_<cols>_<type>` (`_pk`, `_fk`, `_uq`, `_ck`). |
| Enums | `text` plus a `CHECK` constraint (easier to migrate than native enums). Allowed values are mirrored in Pydantic enums. |
| Deletes | User-owned data is **hard-deleted** (`ON DELETE CASCADE` from `identity.users`). Catalogue data uses a `status` field. |
| Data origin | Tables holding user-generated rows have `data_origin text NOT NULL DEFAULT 'real' CHECK (data_origin IN ('real','demo'))`. Mock data exists only in test databases, and synthetic data never enters the app database (PRD §13.2). |
| Sensitive columns | Free-text notes and companion messages are stored as application-level ciphertext (`bytea`) with a `key_id`. Numeric mood values are protected by access control, encryption at rest and the `wellbeing` schema's restricted role ([SECURITY_AND_PRIVACY.md](SECURITY_AND_PRIVACY.md) §6). |

---

## 2. Entity-relationship overview

```mermaid
erDiagram
    USERS ||--o| USER_PREFERENCES : has
    USERS ||--o{ CONSENTS : records
    USERS ||--o{ AUTH_SESSIONS : holds
    USERS ||--o{ MOOD_CHECKINS : reports
    USERS ||--o{ DAILY_LOGS : reports
    USERS ||--o{ LISTENING_SESSIONS : starts
    USERS ||--o{ PLAYS : makes
    USERS ||--o{ FEEDBACK_EVENTS : gives
    USERS ||--o{ PLAYLISTS : owns
    USERS ||--o{ RECOMMENDATION_REQUESTS : receives
    USERS ||--o| USER_TASTE_PROFILES : has

    ARTISTS ||--o{ TRACK_ARTISTS : credited
    ALBUMS ||--o{ TRACKS : contains
    TRACKS ||--o{ TRACK_ARTISTS : credits
    TRACKS ||--o{ TRACK_SOURCES : "playable via"
    LICENSES ||--o{ TRACK_SOURCES : governs
    TRACKS ||--o{ TRACK_TAGS : tagged
    TRACKS ||--o{ AUDIO_FEATURES : analysed
    TRACKS ||--o{ TRACK_EMOTION_PREDICTIONS : predicted
    TRACKS ||--o{ TRACK_EMBEDDINGS : embedded
    MODEL_VERSIONS ||--o{ TRACK_EMOTION_PREDICTIONS : produced

    LISTENING_SESSIONS ||--o{ PLAYS : groups
    RECOMMENDATION_REQUESTS ||--o{ RECOMMENDATION_ITEMS : serves
    RECOMMENDATION_ITEMS ||--o{ PLAYS : "led to"
    TRACKS ||--o{ PLAYS : "played in"
    PLAYLISTS ||--o{ PLAYLIST_TRACKS : contains
    MOOD_CHECKINS ||--o{ RECOMMENDATION_REQUESTS : "context for"
```

---

## 3. `identity` schema

`users` and `auth_sessions` are created in migration `0006_accounts`, with `ops.audit_events`. The other tables come with the features that use them.

```sql
CREATE TABLE identity.users (
  id                     uuid PRIMARY KEY,
  email                  citext NOT NULL,
  password_hash          text   NOT NULL,                 -- Argon2id encoded string
  display_name           text   CHECK (char_length(display_name) BETWEEN 1 AND 50),
  timezone               text   NOT NULL DEFAULT 'UTC',   -- IANA name, validated in app
  role                   text   NOT NULL DEFAULT 'user'   CHECK (role IN ('user','admin')),
  status                 text   NOT NULL DEFAULT 'active' CHECK (status IN ('active','pending_deletion','disabled')),
  age_confirmed_at       timestamptz NOT NULL,            -- 18+ confirmation; no DOB stored (minimisation)
  email_verified_at      timestamptz,
  onboarding_completed_at timestamptz,
  deletion_requested_at  timestamptz,
  data_origin            text NOT NULL DEFAULT 'real' CHECK (data_origin IN ('real','demo')),
  created_at             timestamptz NOT NULL DEFAULT now(),
  updated_at             timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT users_email_uq UNIQUE (email)
);

-- Refresh-token families (rotation + reuse detection)
CREATE TABLE identity.auth_sessions (
  id                  uuid PRIMARY KEY,
  user_id             uuid NOT NULL REFERENCES identity.users(id) ON DELETE CASCADE,
  family_id           uuid NOT NULL,                 -- all rotations of one login share a family
  family_started_at   timestamptz NOT NULL,          -- sign-in time; a session ends 90 days later
  refresh_token_hash  bytea NOT NULL UNIQUE,         -- SHA-256 of 256-bit random token
  user_agent_summary  text CHECK (char_length(user_agent_summary) <= 120),  -- "Firefox on Windows"
  issued_at           timestamptz NOT NULL DEFAULT now(),
  expires_at          timestamptz NOT NULL,
  rotated_at          timestamptz,                   -- set when exchanged for a new token
  revoked_at          timestamptz,
  revoke_reason       text CHECK (revoke_reason IN ('logout','reuse_detected','password_change','account_deletion','admin'))
);
CREATE INDEX auth_sessions_user_idx   ON identity.auth_sessions (user_id);
CREATE INDEX auth_sessions_family_idx ON identity.auth_sessions (family_id);

-- Password reset / email verification (P1)
CREATE TABLE identity.one_time_tokens (
  id          uuid PRIMARY KEY,
  user_id     uuid NOT NULL REFERENCES identity.users(id) ON DELETE CASCADE,
  purpose     text NOT NULL CHECK (purpose IN ('password_reset','email_verification')),
  token_hash  bytea NOT NULL UNIQUE,
  expires_at  timestamptz NOT NULL,
  used_at     timestamptz,
  created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE identity.user_preferences (
  user_id          uuid PRIMARY KEY REFERENCES identity.users(id) ON DELETE CASCADE,
  discovery_level  smallint NOT NULL DEFAULT 30 CHECK (discovery_level BETWEEN 0 AND 100),
  default_goal     text CHECK (default_goal IN ('focus','relax','energise','uplift','wind_down','match_mood','explore')),
  explicit_filter  boolean NOT NULL DEFAULT false,
  updated_at       timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE identity.user_genre_preferences (
  user_id     uuid NOT NULL REFERENCES identity.users(id) ON DELETE CASCADE,
  genre_id    smallint NOT NULL REFERENCES catalog.genres(id),
  preference  text NOT NULL CHECK (preference IN ('favourite','blocked')),
  created_at  timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (user_id, genre_id)
);

-- Append-only consent ledger; current state = latest row per (user, purpose)
CREATE TABLE identity.consents (
  id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_id         uuid NOT NULL REFERENCES identity.users(id) ON DELETE CASCADE,
  purpose         text NOT NULL CHECK (purpose IN
                    ('mood_tracking','wellbeing_insights','product_analytics',
                     'companion_personal_context','research')),
  granted         boolean NOT NULL,
  policy_version  text NOT NULL,                     -- e.g. 'privacy-2026-12'
  source          text NOT NULL CHECK (source IN ('onboarding','settings','api','system')),
  created_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX consents_current_idx ON identity.consents (user_id, purpose, id DESC);

CREATE VIEW identity.current_consents AS
SELECT DISTINCT ON (user_id, purpose) user_id, purpose, granted, policy_version, created_at
FROM identity.consents
ORDER BY user_id, purpose, id DESC;  -- created_at is the start of the transaction, not the order
```

---

## 4. `catalog` schema

Created in migration `0003_catalog` (licences in `0001_baseline`), except `track_search` and its two functions, which are in `0004_track_search`. Constraint names and indexes on foreign keys are in the migration.

```sql
CREATE TABLE catalog.licenses (
  code                 text PRIMARY KEY,               -- 'CC-BY-4.0', 'CC-BY-NC-SA-3.0', 'CC0-1.0'
  name                 text NOT NULL,
  url                  text NOT NULL,
  allows_commercial    boolean NOT NULL,
  requires_attribution boolean NOT NULL,
  share_alike          boolean NOT NULL,
  no_derivatives       boolean NOT NULL
);

CREATE TABLE catalog.artists (
  id          uuid PRIMARY KEY,
  name        text NOT NULL,
  sort_name   text,
  mbid        uuid UNIQUE,                             -- MusicBrainz ID when confidently matched
  country     char(2),
  image_url   text,
  status      text NOT NULL DEFAULT 'active' CHECK (status IN ('active','hidden')),
  created_at  timestamptz NOT NULL DEFAULT now(),
  updated_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX artists_name_trgm ON catalog.artists USING gin (name gin_trgm_ops);

CREATE TABLE catalog.albums (
  id                 uuid PRIMARY KEY,
  title              text NOT NULL,
  primary_artist_id  uuid REFERENCES catalog.artists(id),
  release_date       date,
  mbid               uuid UNIQUE,
  image_url          text,
  created_at         timestamptz NOT NULL DEFAULT now(),
  updated_at         timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE catalog.tracks (
  id                   uuid PRIMARY KEY,
  title                text NOT NULL,
  album_id             uuid REFERENCES catalog.albums(id),
  duration_ms          integer NOT NULL CHECK (duration_ms > 0),
  isrc                 text,
  mbid                 uuid,
  explicit             boolean,                        -- NULL = unknown
  release_date         date,
  provider_popularity  real CHECK (provider_popularity BETWEEN 0 AND 1),  -- normalised provider stat; documented per provider
  status               text NOT NULL DEFAULT 'active' CHECK (status IN ('active','hidden','removed')),
  data_origin          text NOT NULL DEFAULT 'real' CHECK (data_origin IN ('real','demo')),
  created_at           timestamptz NOT NULL DEFAULT now(),
  updated_at           timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX tracks_album_idx ON catalog.tracks (album_id);

CREATE TABLE catalog.track_artists (
  track_id   uuid NOT NULL REFERENCES catalog.tracks(id) ON DELETE CASCADE,
  artist_id  uuid NOT NULL REFERENCES catalog.artists(id),
  role       text NOT NULL DEFAULT 'primary' CHECK (role IN ('primary','featured','remixer')),
  position   smallint NOT NULL DEFAULT 0,
  PRIMARY KEY (track_id, artist_id, role)
);
CREATE INDEX track_artists_artist_idx ON catalog.track_artists (artist_id);

CREATE TABLE catalog.genres (
  id    smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  slug  text NOT NULL UNIQUE,
  name  text NOT NULL
);

CREATE TABLE catalog.tags (
  id        integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  slug      text NOT NULL UNIQUE,
  name      text NOT NULL,
  category  text NOT NULL CHECK (category IN ('mood','theme','instrument','genre','other'))
);

CREATE TABLE catalog.track_genres (
  track_id  uuid NOT NULL REFERENCES catalog.tracks(id) ON DELETE CASCADE,
  genre_id  smallint NOT NULL REFERENCES catalog.genres(id),
  source    text NOT NULL CHECK (source IN ('provider','mtg_jamendo','musicbrainz','admin')),
  weight    real NOT NULL DEFAULT 1.0 CHECK (weight > 0),
  PRIMARY KEY (track_id, genre_id, source)
);

CREATE TABLE catalog.track_tags (
  track_id  uuid NOT NULL REFERENCES catalog.tracks(id) ON DELETE CASCADE,
  tag_id    integer NOT NULL REFERENCES catalog.tags(id),
  source    text NOT NULL CHECK (source IN ('provider','mtg_jamendo','musicbrainz','lastfm','admin')),
  weight    real NOT NULL DEFAULT 1.0 CHECK (weight > 0),
  PRIMARY KEY (track_id, tag_id, source)
);
CREATE INDEX track_tags_tag_idx ON catalog.track_tags (tag_id);

-- Provider-agnostic identifiers
CREATE TABLE catalog.external_ids (
  entity_type  text NOT NULL CHECK (entity_type IN ('artist','album','track')),
  entity_id    uuid NOT NULL,
  provider     text NOT NULL,                          -- 'jamendo','musicbrainz','mtg_jamendo',...
  external_id  text NOT NULL,
  url          text,
  PRIMARY KEY (provider, entity_type, external_id)
);
CREATE INDEX external_ids_entity_idx ON catalog.external_ids (entity_type, entity_id);

-- Where and under what terms a track can be played / analysed
CREATE TABLE catalog.track_sources (
  id                      uuid PRIMARY KEY,
  track_id                uuid NOT NULL REFERENCES catalog.tracks(id) ON DELETE CASCADE,
  provider                text NOT NULL CHECK (provider IN ('jamendo','local_file')),  -- extended by migration per adapter
  kind                    text NOT NULL CHECK (kind IN ('stream','file','embed')),
  external_ref            text NOT NULL,              -- provider track id or object-storage key
  license_code            text NOT NULL REFERENCES catalog.licenses(code),
  license_url             text NOT NULL,              -- the licence chosen, incl. a national version ('.../2.0/fr/')
  attribution_text        text NOT NULL,
  source_page_url         text NOT NULL,              -- link-back required by Jamendo terms
  commercial_use_allowed  boolean NOT NULL,
  provider_download_allowed boolean,                  -- the artist's download flag; NULL = unknown
  analysis_allowed        boolean NOT NULL,           -- provider terms AND the flag above; false for all Jamendo
  priority                smallint NOT NULL DEFAULT 100,
  status                  text NOT NULL DEFAULT 'active' CHECK (status IN ('active','needs_recheck','unavailable')),
  last_checked_at         timestamptz,
  created_at              timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT track_sources_provider_ref_uq UNIQUE (provider, external_ref)
);
CREATE INDEX track_sources_active_idx ON catalog.track_sources (track_id) WHERE status = 'active';

-- Denormalised search document, written only by catalog.refresh_track_search()
CREATE TABLE catalog.track_search (
  track_id     uuid PRIMARY KEY REFERENCES catalog.tracks(id) ON DELETE CASCADE,
  document     tsvector NOT NULL,                     -- weighted: title A, artists B, album C, genres and tags D
  title_artist text NOT NULL                          -- for trigram fuzzy match
);
CREATE INDEX track_search_fts  ON catalog.track_search USING gin (document);
CREATE INDEX track_search_trgm ON catalog.track_search USING gin (title_artist gin_trgm_ops);

CREATE TABLE catalog.ingestion_runs (
  id           uuid PRIMARY KEY,
  provider     text NOT NULL,
  kind         text NOT NULL DEFAULT 'import' CHECK (kind IN ('import','removal')),
  started_at   timestamptz NOT NULL DEFAULT now(),
  finished_at  timestamptz,
  status       text NOT NULL CHECK (status IN ('running','succeeded','failed','partial')),
  stats        jsonb NOT NULL DEFAULT '{}'           -- see "Import and removal" below
);
```

**Search**

- `catalog.fold_text(text)` lower-cases and strips accents, so "Beyoncé" and "beyonce" match. It is applied to the stored text and to the search text. It needs a **UTF8** database.
- `catalog.refresh_track_search(uuid[])` builds the rows. The import calls it for new and changed tracks, and for all tracks of a renamed artist or album. The migration fills it for tracks that are already there.
- The text search configuration is `simple`, because titles come in many languages. Words match by prefix. Trigram similarity catches misspelt titles and artists. A word that no track has is also read as a genre or tag with one typing mistake.

**Import and removal**

- **Matching:** a provider's artist, album or track is found again through `external_ids`. An unchanged track is not rewritten, so `updated_at` keeps its meaning.
- **Import stats:** `fetched` = `created` + `updated` + `unchanged` + `rejected` + `duplicates`. Also `deactivated`, `pages`, `licences` (accepted, by code), `rejections` (by reason; a track can have several), `rejected_licence_urls` and `error`.
- **A stored track that no longer passes the rules** gets `track_sources.status = 'unavailable'`. It becomes active again if a later import accepts it. An import never changes `tracks.status`, which is our own decision.
- **Genres and tags** from the provider use `source = 'provider'`. New tags get the category `instrument` or `other`, because Jamendo does not separate moods from themes. An import never changes the category of an existing tag.
- **Removing a provider** deletes its sources, external IDs, and every track, album and artist nothing else uses, in one transaction. Genre and tag names stay as vocabulary, and past run reports stay as a record. Plays of those tracks are deleted with them, because without the track they say nothing. The preview of the removal does not count them. **Still to decide:** library and playlists, or removal will fail on the foreign key.

### 4.1 Report songs (M1a, migration `0002_report_songs`)

Songs that users search for and read reports on ([ADR-011](docs/adr/0011-song-reports-musicbrainz-jamendo.md)). They are kept apart from `catalog.tracks`, because they cannot be played or analysed and often lack facts that a track must have.

```sql
CREATE TABLE catalog.report_songs (
  mbid                uuid PRIMARY KEY,               -- MusicBrainz recording ID, also the public ID
  title               text NOT NULL,
  artist_credit       text NOT NULL,                  -- as printed: 'A feat. B'
  artists             jsonb NOT NULL,                 -- [{"mbid", "name"}]
  disambiguation      text,                           -- 'live, 2015'
  album_mbid          uuid,                           -- MusicBrainz release group
  album_title         text,                           -- both or neither
  first_release_date  text CHECK (first_release_date ~ '^[0-9]{4}(-[0-9]{2}(-[0-9]{2})?)?$'),
  duration_ms         integer CHECK (duration_ms > 0),
  source              text NOT NULL DEFAULT 'musicbrainz' CHECK (source IN ('musicbrainz')),
  is_complete         boolean NOT NULL,               -- false: a lookup may still fill the gaps
  retrieved_at        timestamptz NOT NULL,           -- when the source's data was read
  merged_into         uuid REFERENCES catalog.report_songs(mbid),  -- MusicBrainz merged this recording
  created_at          timestamptz NOT NULL DEFAULT now(),
  updated_at          timestamptz NOT NULL DEFAULT now(),
  CHECK ((album_mbid IS NULL) = (album_title IS NULL)),
  CHECK (merged_into <> mbid)
);

-- Remote searches only; a local index needs no cache
CREATE TABLE catalog.song_search_cache (
  provider      text NOT NULL,                        -- 'musicbrainz_api'
  query_hash    bytea NOT NULL CHECK (octet_length(query_hash) = 32),  -- SHA-256 of the normalised search
  song_mbids    uuid[] NOT NULL,                      -- best match first
  retrieved_at  timestamptz NOT NULL,
  PRIMARY KEY (provider, query_hash)
);
CREATE INDEX song_search_cache_retrieved_idx ON catalog.song_search_cache (retrieved_at);
```

- **Key:** the MusicBrainz ID is the primary key instead of a UUIDv7, so any search source leads to the same song. `merged_into` keeps old IDs working after a merge. Listener ratings (section 7) are written to the surviving row and read from every merged one.
- **NULL means "the source does not say"**, and the API shows "not enough data yet".
- **Every fact in a row has the same source**, named in `source`. The value list is extended by migration.
- **Incomplete rows** come from sources without every field (the MusicBrainz canonical dump has no release year). They never overwrite a complete row.
- **No search text and no user reference** is stored, only a hash of the search.

### 4.2 Videos for report songs (migration `0005_song_videos`)

```sql
CREATE TABLE catalog.song_videos (
  song_mbid    uuid PRIMARY KEY REFERENCES catalog.report_songs(mbid) ON DELETE CASCADE,
  videos       jsonb NOT NULL,          -- [{video_id, title, channel, duration_ms}] in YouTube's order; [] = none found
  retrieved_at timestamptz NOT NULL
);
CREATE INDEX song_videos_retrieved_idx ON catalog.song_videos (retrieved_at);
```

YouTube data may be kept for 30 days at most. Rows are used for 28 days (an empty answer for 1 day). Every request for videos deletes older rows. **Before launch:** the scheduler must do this too, because an idle server deletes nothing.

---

## 5. `intel` schema (music intelligence and ML outputs)

```sql
CREATE TABLE intel.feature_sets (
  version            text PRIMARY KEY,                -- 'v1'
  extractor          text NOT NULL,                   -- 'librosa'
  extractor_version  text NOT NULL,
  params             jsonb NOT NULL,                  -- sr, hop_length, n_mfcc, window strategy...
  created_at         timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE intel.audio_features (
  track_id                uuid NOT NULL REFERENCES catalog.tracks(id) ON DELETE CASCADE,
  feature_set_version     text NOT NULL REFERENCES intel.feature_sets(version),
  audio_sha256            bytea NOT NULL,             -- input fingerprint for idempotency
  analysed_seconds        real NOT NULL CHECK (analysed_seconds > 0),
  tempo_bpm               real CHECK (tempo_bpm BETWEEN 30 AND 300),
  tempo_confidence        real CHECK (tempo_confidence BETWEEN 0 AND 1),
  key_pitch_class         smallint CHECK (key_pitch_class BETWEEN 0 AND 11),  -- 0 = C
  mode                    smallint CHECK (mode IN (0,1)),                    -- 0 minor, 1 major
  key_confidence          real CHECK (key_confidence BETWEEN 0 AND 1),
  loudness_lufs           real CHECK (loudness_lufs BETWEEN -70 AND 5),
  rms_mean                real, rms_std real,
  spectral_centroid_mean  real, spectral_rolloff_mean real,
  spectral_flatness_mean  real, spectral_contrast_mean real,
  onset_rate              real,                        -- onsets per second
  zcr_mean                real,
  mfcc_mean               real[] CHECK (cardinality(mfcc_mean) = 20),
  mfcc_std                real[] CHECK (cardinality(mfcc_std) = 20),
  chroma_mean             real[] CHECK (cardinality(chroma_mean) = 12),
  energy                  real CHECK (energy BETWEEN 0 AND 1),        -- heuristic v1 (documented formula)
  danceability            real CHECK (danceability BETWEEN 0 AND 1),  -- heuristic v1
  brightness              real CHECK (brightness BETWEEN 0 AND 1),    -- heuristic v1
  extra                   jsonb NOT NULL DEFAULT '{}',
  computed_at             timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (track_id, feature_set_version)
);

CREATE TABLE intel.model_versions (
  id                       uuid PRIMARY KEY,
  name                     text NOT NULL,              -- 'emotion_va', 'emotion_quadrant', 'content_embedding'
  version                  text NOT NULL,              -- semver
  task                     text NOT NULL CHECK (task IN ('regression_va','quadrant_clf','embedding','recsys_cf','ltr')),
  mlflow_run_id            text,
  git_sha                  text NOT NULL,
  dataset_manifest_sha256  text,
  metrics                  jsonb NOT NULL DEFAULT '{}',
  license_constraints      text,                       -- e.g. 'Trained on DEAM (CC BY-NC): non-commercial only'
  stage                    text NOT NULL DEFAULT 'staging' CHECK (stage IN ('staging','production','archived')),
  created_at               timestamptz NOT NULL DEFAULT now(),
  promoted_at              timestamptz,
  CONSTRAINT model_versions_name_version_uq UNIQUE (name, version)
);
CREATE UNIQUE INDEX model_versions_one_production ON intel.model_versions (name) WHERE stage = 'production';

CREATE TABLE intel.track_emotion_predictions (
  track_id          uuid NOT NULL REFERENCES catalog.tracks(id) ON DELETE CASCADE,
  model_version_id  uuid NOT NULL REFERENCES intel.model_versions(id),
  valence           real NOT NULL CHECK (valence BETWEEN -1 AND 1),
  arousal           real NOT NULL CHECK (arousal BETWEEN -1 AND 1),
  valence_std       real CHECK (valence_std >= 0),     -- uncertainty (window spread and/or ensemble spread)
  arousal_std       real CHECK (arousal_std >= 0),
  n_windows         smallint NOT NULL CHECK (n_windows > 0),
  created_at        timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (track_id, model_version_id)
);

CREATE TABLE intel.track_embeddings (
  track_id          uuid NOT NULL REFERENCES catalog.tracks(id) ON DELETE CASCADE,
  embedding_name    text NOT NULL,                     -- 'content_v1' (48-d, see RECOMMENDATION_ENGINE.md §4)
  model_version_id  uuid REFERENCES intel.model_versions(id),
  embedding         vector(48) NOT NULL,
  created_at        timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (track_id, embedding_name)
);
CREATE INDEX track_embeddings_hnsw ON intel.track_embeddings
  USING hnsw (embedding vector_cosine_ops) WITH (m = 16, ef_construction = 64);

-- Tells API processes when to reload the in-memory catalogue matrix
CREATE TABLE intel.matrix_builds (
  id                   uuid PRIMARY KEY,
  embedding_name       text NOT NULL,
  feature_set_version  text NOT NULL REFERENCES intel.feature_sets(version),
  emotion_model_id     uuid REFERENCES intel.model_versions(id),
  track_count          integer NOT NULL,
  is_current           boolean NOT NULL DEFAULT false,
  built_at             timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX matrix_builds_one_current ON intel.matrix_builds (embedding_name) WHERE is_current;
```

---

## 6. `wellbeing` schema (sensitive: restricted DB role)

```sql
-- Built (0011_mood_checkins)
CREATE TABLE wellbeing.mood_checkins (
  id                uuid PRIMARY KEY,                  -- UUIDv7, so ordered by time
  user_id           uuid NOT NULL REFERENCES identity.users(id) ON DELETE CASCADE,
  valence           double precision NOT NULL CHECK (valence BETWEEN -1 AND 1),
  arousal           double precision NOT NULL CHECK (arousal BETWEEN -1 AND 1),
  energy            smallint CHECK (energy BETWEEN 1 AND 5),
  stress            smallint CHECK (stress BETWEEN 1 AND 5),
  focus             smallint CHECK (focus  BETWEEN 1 AND 5),
  labels            text[] NOT NULL DEFAULT '{}'
                    CHECK (labels <@ ARRAY['calm','content','happy','excited','tense','stressed',
                                           'sad','tired','bored','focused','restless','neutral']::text[]),
  note_ciphertext   bytea,                             -- nonce + AES-256-GCM, ≤500 chars plaintext
  note_key_id       text,
  desired_goal      text CHECK (desired_goal IN ('focus','relax','energise','uplift','wind_down','match_mood','explore')),
  desired_valence   double precision CHECK (desired_valence BETWEEN -1 AND 1),
  desired_arousal   double precision CHECK (desired_arousal BETWEEN -1 AND 1),
  activity          text CHECK (activity IN ('working','studying','commuting','exercising','relaxing','socialising','other')),
  data_origin       text NOT NULL DEFAULT 'real' CHECK (data_origin IN ('real','demo')),
  created_at        timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT mood_checkins_note_key_ck CHECK ((note_ciphertext IS NULL) = (note_key_id IS NULL)),
  CONSTRAINT mood_checkins_desired_point_ck CHECK ((desired_valence IS NULL) = (desired_arousal IS NULL))
);
CREATE INDEX mood_checkins_user_idx ON wellbeing.mood_checkins (user_id, id DESC);
-- Later, with listening sessions: kind ('standalone','pre_session','post_session') and session_id.


-- P1, not built
CREATE TABLE wellbeing.daily_logs (
  id             uuid PRIMARY KEY,
  user_id        uuid NOT NULL REFERENCES identity.users(id) ON DELETE CASCADE,
  local_date     date NOT NULL,                        -- in the user's timezone at entry time
  sleep_quality  smallint CHECK (sleep_quality BETWEEN 1 AND 5),
  sleep_hours    numeric(3,1) CHECK (sleep_hours BETWEEN 0 AND 24),
  energy         smallint CHECK (energy BETWEEN 1 AND 5),
  focus          smallint CHECK (focus BETWEEN 1 AND 5),
  data_origin    text NOT NULL DEFAULT 'real' CHECK (data_origin IN ('real','demo')),
  created_at     timestamptz NOT NULL DEFAULT now(),
  updated_at     timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT daily_logs_user_date_uq UNIQUE (user_id, local_date)
);
```

> Ephemeral mode (no `mood_tracking` consent) writes **nothing** to this schema (FR-MOOD-05).

---

## 7. `activity` schema (plays, feedback, library)

Built so far: `song_mood_ratings` (migration `0007_song_mood_ratings`), `plays` (`0010_plays`), and likes, saved tracks and playlists (`0012_library`, for songs `0013_library_songs`). `listening_sessions` waits for recommendations: until a session has a goal, it can be read from gaps of 30 minutes between plays.

```sql
-- One-tap mood of a report song (FR-REP-03). It describes the song, not the user (ADR-007).
CREATE TABLE activity.song_mood_ratings (
  user_id      uuid NOT NULL REFERENCES identity.users(id) ON DELETE CASCADE,
  song_mbid    uuid NOT NULL REFERENCES catalog.report_songs(mbid),
  mood         text NOT NULL CHECK (mood IN ('happy','sad','calm','energetic')),
  data_origin  text NOT NULL DEFAULT 'real' CHECK (data_origin IN ('real','demo')),
  created_at   timestamptz NOT NULL DEFAULT now(),
  updated_at   timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (user_id, song_mbid)
);
CREATE INDEX song_mood_ratings_song_idx ON activity.song_mood_ratings (song_mbid);
```

When MusicBrainz merges two recordings, their ratings are counted together through `report_songs.merged_into`: the latest rating of each listener counts.

```sql
CREATE TABLE activity.listening_sessions (
  id                         uuid PRIMARY KEY,
  user_id                    uuid NOT NULL REFERENCES identity.users(id) ON DELETE CASCADE,
  started_at                 timestamptz NOT NULL DEFAULT now(),
  ended_at                   timestamptz,              -- closed after 30 min inactivity by job or next play
  goal                       text CHECK (goal IN ('focus','relax','energise','uplift','wind_down','match_mood','explore')),
  recommendation_request_id  uuid,                     -- FK to reco.recommendation_requests (SET NULL)
  data_origin                text NOT NULL DEFAULT 'real' CHECK (data_origin IN ('real','demo'))
);
CREATE INDEX listening_sessions_user_idx ON activity.listening_sessions (user_id, started_at DESC);

ALTER TABLE wellbeing.mood_checkins
  ADD COLUMN session_id uuid REFERENCES activity.listening_sessions(id) ON DELETE SET NULL;

-- Built (0010_plays). A play is of a catalogue track, or of a report song in YouTube's player.
CREATE TABLE activity.plays (
  id                 bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_id            uuid NOT NULL REFERENCES identity.users(id) ON DELETE CASCADE,
  track_id           uuid REFERENCES catalog.tracks(id) ON DELETE CASCADE,
  song_mbid          uuid REFERENCES catalog.report_songs(mbid),
  source_provider    text NOT NULL,                    -- 'jamendo', 'youtube', …
  started_at         timestamptz NOT NULL DEFAULT now(),
  ended_at           timestamptz,
  ms_played          integer CHECK (ms_played >= 0),   -- NULL for songs: not measured
  track_duration_ms  integer CHECK (track_duration_ms > 0),
  end_reason         text CHECK (end_reason IN ('completed','skipped','stopped','error')),  -- NULL: not known (yet)
  completed          boolean NOT NULL GENERATED ALWAYS AS (coalesce(ms_played >= 0.8 * track_duration_ms, false)) STORED,
  skipped_early      boolean NOT NULL GENERATED ALWAYS AS (coalesce(end_reason = 'skipped' AND ms_played < 30000, false)) STORED,
  data_origin        text NOT NULL DEFAULT 'real' CHECK (data_origin IN ('real','demo')),
  CHECK (num_nonnulls(track_id, song_mbid) = 1)        -- plus: only tracks have the measured columns
);
CREATE INDEX plays_user_idx  ON activity.plays (user_id, id DESC);
CREATE INDEX plays_track_idx ON activity.plays (track_id);
-- With recommendations (M5): recommendation_item_id, and session_id if sessions get a table.

-- Built (0012_library, 0013_library_songs). Each row is about a catalogue track or a report song.
-- Removing a provider deletes its tracks, and what is here about them.
-- Append-only log of explicit feedback, for recommendations to learn from
CREATE TABLE activity.feedback_events (
  id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_id      uuid NOT NULL REFERENCES identity.users(id) ON DELETE CASCADE,
  track_id     uuid REFERENCES catalog.tracks(id) ON DELETE CASCADE,
  song_mbid    uuid REFERENCES catalog.report_songs(mbid),
  type         text NOT NULL CHECK (type IN ('like','unlike','dislike','undislike','save','unsave')),
  data_origin  text NOT NULL DEFAULT 'real' CHECK (data_origin IN ('real','demo')),
  created_at   timestamptz NOT NULL DEFAULT now(),
  CHECK (num_nonnulls(track_id, song_mbid) = 1)
);
CREATE INDEX feedback_events_user_idx ON activity.feedback_events (user_id, id);
-- With recommendations (M5): types not_for_me and fit_rating, reason, value, recommendation_item_id.

-- Current rating, changed in the same transaction as the log
CREATE TABLE activity.track_ratings (
  id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_id     uuid NOT NULL REFERENCES identity.users(id) ON DELETE CASCADE,
  track_id    uuid REFERENCES catalog.tracks(id) ON DELETE CASCADE,
  song_mbid   uuid REFERENCES catalog.report_songs(mbid),
  rating      smallint NOT NULL CHECK (rating IN (-1, 1)),   -- dislike / like (neutral = no row)
  updated_at  timestamptz NOT NULL DEFAULT now(),
  UNIQUE (user_id, track_id), UNIQUE (user_id, song_mbid),
  CHECK (num_nonnulls(track_id, song_mbid) = 1)
);

CREATE TABLE activity.library_tracks (
  id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  user_id   uuid NOT NULL REFERENCES identity.users(id) ON DELETE CASCADE,
  track_id   uuid REFERENCES catalog.tracks(id) ON DELETE CASCADE,
  song_mbid  uuid REFERENCES catalog.report_songs(mbid),
  saved_at  timestamptz NOT NULL DEFAULT now(),
  UNIQUE (user_id, track_id), UNIQUE (user_id, song_mbid),
  CHECK (num_nonnulls(track_id, song_mbid) = 1)
);

CREATE TABLE activity.playlists (
  id           uuid PRIMARY KEY,
  user_id      uuid NOT NULL REFERENCES identity.users(id) ON DELETE CASCADE,
  name         text NOT NULL CHECK (char_length(name) BETWEEN 1 AND 100),
  description  text CHECK (char_length(description) <= 500),
  data_origin  text NOT NULL DEFAULT 'real' CHECK (data_origin IN ('real','demo')),
  created_at   timestamptz NOT NULL DEFAULT now(),
  updated_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX playlists_user_idx ON activity.playlists (user_id);
-- With generated playlists (M5): is_generated, generation_params. With shared links (P2): visibility.

CREATE TABLE activity.playlist_tracks (
  id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  playlist_id  uuid NOT NULL REFERENCES activity.playlists(id) ON DELETE CASCADE,
  track_id     uuid REFERENCES catalog.tracks(id) ON DELETE CASCADE,
  song_mbid    uuid REFERENCES catalog.report_songs(mbid),
  position     integer NOT NULL,                       -- only the order counts; gaps are fine
  added_at     timestamptz NOT NULL DEFAULT now(),
  UNIQUE (playlist_id, track_id), UNIQUE (playlist_id, song_mbid),
  CHECK (num_nonnulls(track_id, song_mbid) = 1),
  UNIQUE (playlist_id, position) DEFERRABLE INITIALLY DEFERRED   -- reorder in one transaction
);
-- Plus an index on track_id for each table that has one.
```

---

## 8. `reco`, `companion` (V2) and `ops` schemas

```sql
CREATE TABLE reco.algorithm_versions (
  version      text PRIMARY KEY,                       -- 'hybrid-1.0.0'
  config       jsonb NOT NULL,                         -- weights, MMR lambda, filters, thresholds
  description  text NOT NULL,
  created_at   timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE reco.recommendation_requests (
  id                   uuid PRIMARY KEY,
  user_id              uuid REFERENCES identity.users(id) ON DELETE SET NULL,  -- NULL after de-identification
  algorithm_version    text NOT NULL REFERENCES reco.algorithm_versions(version),
  goal                 text NOT NULL,
  mood_source          text NOT NULL CHECK (mood_source IN ('stored_checkin','ephemeral','none')),
  checkin_id           uuid REFERENCES wellbeing.mood_checkins(id) ON DELETE SET NULL,
  target_valence       real,                           -- NULL when mood_source = 'ephemeral' (never persisted)
  target_arousal       real,
  context              jsonb NOT NULL DEFAULT '{}',     -- discovery_level, time_bucket, seed_track_ids
  candidate_count      integer NOT NULL,
  exploration_epsilon  real NOT NULL DEFAULT 0,
  latency_ms           integer NOT NULL,
  data_origin          text NOT NULL DEFAULT 'real' CHECK (data_origin IN ('real','demo')),
  created_at           timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT reco_requests_ephemeral_ck
    CHECK (mood_source <> 'ephemeral' OR (target_valence IS NULL AND target_arousal IS NULL))
);
CREATE INDEX reco_requests_user_time_idx ON reco.recommendation_requests (user_id, created_at DESC);

CREATE TABLE reco.recommendation_items (
  id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  request_id      uuid NOT NULL REFERENCES reco.recommendation_requests(id) ON DELETE CASCADE,
  rank            smallint NOT NULL CHECK (rank >= 1),
  track_id        uuid NOT NULL REFERENCES catalog.tracks(id),
  score           real NOT NULL,
  components      jsonb NOT NULL,   -- {"mood_fit":0.82,"taste":0.64,"similarity":0,"context":0.7,"novelty":0.3,"penalty":0}
  contributions   jsonb NOT NULL,   -- weight × component, used for explanations
  reason_codes    text[] NOT NULL,  -- e.g. {'mood_fit_high','similar_to_liked','new_artist'}
  is_exploration  boolean NOT NULL DEFAULT false,
  propensity      real CHECK (propensity > 0 AND propensity <= 1),  -- P(item shown at rank) for off-policy eval
  CONSTRAINT reco_items_rank_uq UNIQUE (request_id, rank)
);
CREATE INDEX reco_items_track_idx ON reco.recommendation_items (track_id);

ALTER TABLE activity.plays ADD CONSTRAINT plays_reco_item_fk
  FOREIGN KEY (recommendation_item_id) REFERENCES reco.recommendation_items(id) ON DELETE SET NULL;
ALTER TABLE activity.feedback_events ADD CONSTRAINT feedback_reco_item_fk
  FOREIGN KEY (recommendation_item_id) REFERENCES reco.recommendation_items(id) ON DELETE SET NULL;
ALTER TABLE activity.listening_sessions ADD CONSTRAINT sessions_reco_request_fk
  FOREIGN KEY (recommendation_request_id) REFERENCES reco.recommendation_requests(id) ON DELETE SET NULL;

CREATE TABLE reco.user_taste_profiles (
  user_id         uuid PRIMARY KEY REFERENCES identity.users(id) ON DELETE CASCADE,
  embedding_name  text NOT NULL,
  positive        vector(48),       -- decayed weighted mean of positive-signal track vectors
  negative        vector(48),       -- same for negative signals
  n_positive      integer NOT NULL DEFAULT 0,
  n_negative      integer NOT NULL DEFAULT 0,
  updated_at      timestamptz NOT NULL DEFAULT now()
);

-- V2 companion
CREATE TABLE companion.conversations (
  id          uuid PRIMARY KEY,
  user_id     uuid NOT NULL REFERENCES identity.users(id) ON DELETE CASCADE,
  created_at  timestamptz NOT NULL DEFAULT now(),
  expires_at  timestamptz NOT NULL                   -- default created_at + 30 days
);
CREATE TABLE companion.messages (
  id                  bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  conversation_id     uuid NOT NULL REFERENCES companion.conversations(id) ON DELETE CASCADE,
  role                text NOT NULL CHECK (role IN ('user','assistant','tool')),
  content_ciphertext  bytea NOT NULL,
  content_key_id      text NOT NULL,
  tool_calls          jsonb,                         -- tool names + referenced IDs only (no personal values)
  model               text,
  input_tokens        integer, output_tokens integer,
  created_at          timestamptz NOT NULL DEFAULT now()
);

-- Operations
CREATE TABLE ops.audit_events (
  id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  actor_ref   text,                                  -- HMAC(user_id) - survives account purge without being reversible
  action      text NOT NULL CHECK (action IN (
                'login_success','login_failed','logout','refresh_reuse_detected','password_changed',
                'consent_changed','export_requested','export_completed','deletion_requested',
                'deletion_cancelled','deletion_completed','admin_metrics_viewed')),
  metadata    jsonb NOT NULL DEFAULT '{}',           -- never personal data or mood values
  created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX audit_events_time_idx ON ops.audit_events (created_at);

CREATE TABLE ops.data_requests (
  id            uuid PRIMARY KEY,
  user_id       uuid REFERENCES identity.users(id) ON DELETE SET NULL,
  subject_ref   text NOT NULL,                       -- HMAC(user_id)
  type          text NOT NULL CHECK (type IN ('export','deletion','wellbeing_deletion')),
  status        text NOT NULL CHECK (status IN ('pending','processing','completed','cancelled','failed')),
  artifact_key  text,                                -- unused while exports are sent directly
  requested_at  timestamptz NOT NULL DEFAULT now(),
  scheduled_for timestamptz,                          -- deletion purge time (grace period)
  completed_at  timestamptz
);
CREATE INDEX data_requests_user_idx ON ops.data_requests (user_id);
CREATE UNIQUE INDEX data_requests_one_pending_uq ON ops.data_requests (user_id, type) WHERE status = 'pending';

CREATE TABLE ops.job_runs (
  id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  job_name     text NOT NULL,
  started_at   timestamptz NOT NULL DEFAULT now(),
  finished_at  timestamptz,
  status       text NOT NULL CHECK (status IN ('running','succeeded','failed')),
  stats        jsonb NOT NULL DEFAULT '{}',
  error        text
);

CREATE TABLE ops.feature_flags (
  key         text PRIMARY KEY,
  enabled     boolean NOT NULL DEFAULT false,
  payload     jsonb NOT NULL DEFAULT '{}',
  updated_at  timestamptz NOT NULL DEFAULT now()
);
```

---

## 9. User-owned data: export and deletion map

Every table below is included in `POST /me/export` and is purged on account deletion. The automated "deletion completeness" test asserts that **no** row references the deleted user's ID afterwards in any table, apart from the explicit `SET NULL` de-identifications listed. The "export completeness" test fails when a table references `identity.users` and is not part of the export.

| Table | Export | On account deletion | On wellbeing-only deletion |
|---|---|---|---|
| `identity.users` | profile fields (no hash) | delete | n/a |
| `identity.user_preferences`, `identity.user_genre_preferences` | yes | cascade delete | n/a |
| `identity.consents` | full ledger | cascade delete | n/a |
| `identity.auth_sessions`, `identity.one_time_tokens` | session list (no hashes) | cascade delete | n/a |
| `wellbeing.mood_checkins` (notes decrypted for the owner) | yes | cascade delete | **delete** |
| `wellbeing.daily_logs` | yes | cascade delete | **delete** |
| `activity.listening_sessions`, `activity.plays` | yes | cascade delete | n/a |
| `activity.feedback_events`, `activity.track_ratings`, `activity.song_mood_ratings` | yes | cascade delete | `fit_rating` events kept (not wellbeing data) |
| `activity.library_tracks`, `activity.playlists`, `activity.playlist_tracks` | yes | cascade delete | n/a |
| `reco.recommendation_requests` / `items` | yes (last 180 days) | With `product_analytics` granted: **de-identify** (`user_id`, `checkin_id`, `target_*` set to NULL). Otherwise: delete. | `checkin_id`, `target_*` set to NULL |
| `reco.user_taste_profiles` | yes | cascade delete | n/a |
| `companion.*` (V2) | yes (decrypted) | cascade delete | n/a |
| `ops.data_requests` | yes (type, status, dates) | `user_id` set to NULL (keeps `subject_ref`, type, dates) | n/a |
| `ops.audit_events` | security events only | kept with pseudonymous `actor_ref` for 12 months | n/a |

> **Withdrawing `mood_tracking` consent** stops collection immediately and schedules deletion of stored check-ins and daily logs after 30 days (`ops.data_requests.type='wellbeing_deletion'`). The user can export them first, or re-grant consent to cancel. Under GDPR-style rules, data held on the basis of consent should not be kept once consent is withdrawn and no other lawful basis exists.

---

## 10. Retention policy

| Data | Retention | Mechanism |
|---|---|---|
| Account, profile, preferences | Life of the account. Purged within 30 days of a deletion request (7-day grace period + purge job). | `PrivacyService.purge_deleted_accounts`: at every API start, then hourly, until a scheduler exists |
| Mood check-ins, daily logs | Until the user deletes them, withdraws consent (+30 days), or deletes the account | User action / `PrivacyService.purge_withdrawn_checkins`: at every API start, then hourly, until a scheduler exists |
| Plays, feedback, library, playlists | Life of the account, or until the user deletes them | User action / cascade |
| Recommendation logs | Identifiable for 180 days. After that: if the user granted `product_analytics`, de-identified (`user_id`, `checkin_id`, `target_*` set to NULL) and kept for 24 months for offline evaluation, then deleted. Otherwise deleted at 180 days ([SECURITY_AND_PRIVACY.md](SECURITY_AND_PRIVACY.md) §5.1). | `deidentify_reco_logs` and `expire_reco_logs` jobs |
| Auth sessions | 30-day expiry. Rows deleted 30 days after expiry or revocation. | Until a scheduler exists: the user's old rows go at each sign-in. Later: `cleanup_sessions` job |
| One-time tokens | Expire in 1 hour. Deleted after 7 days. | `cleanup_tokens` job |
| Audit events | 12 months, pseudonymous actor | Until a scheduler exists: when a new event is written. Later: `expire_audit_events` job |
| Export files | Not stored. The file goes straight to the user. | n/a |
| Companion conversations (V2) | 30 days by default. User can delete sooner. | `expire_companion` job |
| Application logs | 30 days, contain no personal data | Log platform setting |
| Database backups | 35-day rolling window. Documented in the privacy notice as the maximum lag for deletion. | Provider configuration |
| Cached song searches | Refreshed after 7 days (1 day when empty). Deleted after 30 days. No user reference. | Deleted when a later search is stored |
| Temporary analysis audio | Deleted as soon as extraction finishes | Pipeline `finally` block + temp directory sweep |

---

## 11. Indexing and performance notes

- **Hot paths:**
  - user history: `plays (user_id, id DESC)`
  - check-ins: `(user_id, id DESC)`
  - recommendation filters: `track_ratings` primary key, plus recent plays by user
  - search: GIN FTS + trigram
  - similar tracks: HNSW on `track_embeddings`
- **Recommendation scoring** reads a precomputed in-memory matrix (track IDs × 48-d content vectors + mood predictions + playable flag), built from `intel` and `catalog` tables when `matrix_builds.is_current` changes. At ≤50k tracks, exact brute-force scoring in NumPy takes milliseconds. HNSW serves "similar tracks" and is the scale path ([SYSTEM_ARCHITECTURE.md](SYSTEM_ARCHITECTURE.md) §11).
- **HNSW recall check:** an M5 experiment compares HNSW top-K results to exact cosine top-K (recall@10) and tunes `ef_search`.
- **Growth plan:** partition `activity.plays`, `activity.feedback_events` and `reco.recommendation_items` by month once any of them exceeds ~10M rows. Not needed at beta scale.
- **`EXPLAIN ANALYZE`** reviews are required for any new query on a hot path. Slow-query logging is set at 200 ms.

---

## 12. Migrations and seed data

**Alembic migrations**

- One migration per change, in the same PR as the code.
- Reversible where feasible.
- Follow expand → migrate → contract for any destructive change.
- CI runs "upgrade from empty → downgrade one step → upgrade" against a real Postgres (container), plus the deletion-completeness test.

**Extensions** are created in the first migration: `vector`, `pg_trgm`, `citext`, `pgcrypto`.

**Reference seeds** are version-controlled and idempotent:

- `catalog.licenses` (CC family + CC0): 31 rows. **Migration 0001:** CC0 1.0, plus BY, BY-SA, BY-ND, BY-NC, BY-NC-SA and BY-NC-ND at 4.0 and 3.0. **Migration 0003:** the same six at 2.5, 2.0 and 1.0. Version 2.1 has only national texts and is not seeded; an import reports it as `licence_not_seeded`.
- `catalog.genres`, `catalog.tags` (taxonomy aligned with MTG-Jamendo tag names): tables in migration 0003, filled from provider tags during import. The MTG-Jamendo list measured in spike C is added with the tag enrichment (M1b)
- `reco.algorithm_versions` (`hybrid-1.0.0`): **seeded in migration 0001**
- `intel.feature_sets` (`v1`): **seeded in M3** with the feature pipeline that defines it

**Catalogue seed.** The catalogue is **not** committed to git. It is produced by `python -m moodmusic_api.modules.catalog.cli import`, using the developer's own Jamendo client ID, so the provider's terms apply to whoever runs it. A small demo catalogue (~50 CC0/CC-BY tracks) is fetched by `pipelines demo-catalog` from a manifest with checksums and licence fields.

**Demo users.** `pipelines seed-demo` creates 3 demo personas with synthetic histories (fixed seed), all with `data_origin='demo'`, and excludes them from analytics and training.

**Test data.** Factory-based fixtures (`factory_boy` or plain builders) are used in test databases only.
