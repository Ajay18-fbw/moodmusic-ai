# MoodMusic AI: System Architecture

Version 0.1 (draft for approval) · 2026-12-20 · Companion to [PRD.md](PRD.md)

---

## 1. Architectural summary

| Decision | Choice | Why |
|---|---|---|
| Overall style | **Modular monolith** (one FastAPI service, strict internal module boundaries) + **offline ML/data pipelines** + **SPA** | A small team, one database, and low operational cost. Clear module boundaries keep a later split possible without paying the microservice tax now. |
| Front end | React + TypeScript SPA (Vite), served same-origin with the API | Rich interactive UI. No SEO need for authenticated pages. Same-origin keeps cookies simple and secure. |
| Back end | FastAPI (Python), layered clean architecture | Same language as ML, typed (Pydantic v2), async I/O for provider calls. |
| Database | PostgreSQL + `pgvector` + `pg_trgm` | One store for relational data, full-text and fuzzy search, and vector KNN. No separate search engine or vector DB. |
| ML | Offline batch pipelines (CLI) write features and predictions to Postgres. The API serves precomputed results and does lightweight online scoring with NumPy. | Heavy audio and ML dependencies stay out of the request path. Fast, predictable latency. |
| Shared logic | `moodmusic_core`, a pure-Python package used by **both** the API and offline evaluation | Offline evaluation tests the **exact** production scorer, with no train/serve skew in ranking code. |
| Integrations | Provider **adapters** behind interfaces (catalogue, playback, enrichment, LLM) | Swap or add providers without touching domain code (PRD principle 5, risk R2). |
| Background work | Idempotent jobs run by a scheduler container plus CLI pipelines. No message broker in the MVP. | Enough for daily or weekly jobs. Redis/queue added only when a measured need appears. |

---

## 2. System context (C4 level 1)

```mermaid
flowchart LR
    user([Listener<br/>browser])
    admin([Admin<br/>browser])
    subgraph MM[MoodMusic AI]
      sys[MoodMusic AI platform]
    end
    jam[(Jamendo API<br/>CC catalogue + streams)]
    mb[(MusicBrainz API<br/>open metadata)]
    lfm[(Last.fm API<br/>tags - V2, non-commercial)]
    mail[(Email provider<br/>password reset - P1)]
    llm[(LLM provider<br/>companion - V2)]
    ds[(Research datasets<br/>DEAM, MTG-Jamendo,<br/>ListenBrainz dumps)]

    user -- HTTPS --> sys
    admin -- HTTPS --> sys
    sys -- metadata, stream URLs --> jam
    user -. audio stream (direct, attributed) .-> jam
    sys -- enrichment, 1 req/s --> mb
    sys -. V2 .-> lfm
    sys --> mail
    sys -. V2, consent-gated .-> llm
    ds -. offline download for training/eval .-> sys
```

> **Playback note:** for Jamendo tracks the browser streams audio from the URL the API resolves, and the UI shows the required attribution and a link back to the track's Jamendo page. Local demo audio is served from our own storage.

---

## 3. Containers (C4 level 2)

```mermaid
flowchart TB
    subgraph Client
      web[Web SPA<br/>React + TS + Tailwind<br/>player, Mood Field, charts]
    end

    subgraph Edge
      proxy[Reverse proxy / CDN<br/>TLS, static assets,<br/>/api → API]
    end

    subgraph Backend
      api[API service<br/>FastAPI modular monolith<br/>+ moodmusic_core]
      sched[Scheduler<br/>runs idempotent jobs:<br/>availability checks, purges,<br/>retention, catalogue refresh]
    end

    subgraph Data
      pg[(PostgreSQL<br/>+ pgvector + pg_trgm)]
      obj[(Object storage<br/>demo audio, model artefacts,<br/>exports)]
    end

    subgraph Offline["Offline ML & data (developer machine / CI runner)"]
      pipe[Pipelines CLI<br/>ingest → analyse → embed → infer]
      train[Training & experiments<br/>scikit-learn, PyTorch*, MLflow]
      reg[(MLflow tracking +<br/>model registry)]
    end

    web --> proxy --> api
    api --> pg
    api --> obj
    sched --> pg
    sched --> obj
    pipe --> pg
    pipe --> obj
    train --> reg
    pipe -- loads production model --> reg
```

\* PyTorch only in research track R2.

| Container | Responsibility | Scales by |
|---|---|---|
| Web SPA | UI, client-side playback (HTMLAudioElement), local state, accessibility | CDN |
| API | Auth, catalogue reads, playback source resolution, mood, recommendations (online scoring), feedback, insights, privacy operations, admin metrics | Horizontal (stateless apart from an in-memory catalogue matrix cache) |
| Scheduler | Cron-like idempotent jobs, each recorded in `ops.job_runs` | Single instance (jobs take a Postgres advisory lock) |
| PostgreSQL | System of record, search, vectors | Vertical, then read replica |
| Object storage | Demo audio, model artefacts, generated exports (short-lived) | Managed |
| Pipelines and training | Ingestion, audio analysis, embeddings, model training and batch inference | Run on demand (laptop/WSL2, later CI or a cloud runner) |

---

## 4. API service internals (C4 level 3)

### 4.1 Layering (clean architecture)

```
routers (HTTP: FastAPI)  →  application services (use cases, transactions, authz)
                                   │
                                   ▼
                         domain (pure logic: moodmusic_core + module domain)
                                   ▲
                                   │ (interfaces / Protocols)
infrastructure (SQLAlchemy repositories, provider adapters, crypto, email, LLM)
```

Rules:

1. **Domain code imports no framework.** It never imports FastAPI, SQLAlchemy or `httpx`. Scoring, mood maths, explanations and insight statistics are pure functions on plain data, which is easy to unit- and property-test.
2. **Routers are thin.** They validate input (Pydantic), call one application service, and map the result to a response schema.
3. **Modules talk to each other through application-service interfaces**, never through each other's tables. Recommendations ask `catalog.get_playable_track_ids()`, not `SELECT … FROM catalog.track_sources`.
4. **Each module owns its own Postgres schema** (`identity`, `catalog`, `intel`, `wellbeing`, `activity`, `reco`, `companion`, `ops`). Cross-schema foreign keys are allowed for integrity, but writes go only through the owning module.

### 4.2 Modules

| Module | Owns (schema) | Key responsibilities |
|---|---|---|
| `identity` | `identity` | Users, credentials, sessions and refresh tokens, profiles, preferences, consents |
| `catalog` | `catalog` | Artists, albums, tracks, tags, licences, external IDs, playable sources, search |
| `playback` | (uses `catalog`, writes `activity.plays`) | Resolve a playable source, log plays |
| `intelligence` | `intel` | Audio features, emotion predictions, embeddings, model registry mirror, similar tracks |
| `mood` | `wellbeing` | Check-ins, daily logs, ephemeral handling, consent enforcement |
| `feedback` | `activity` | Song mood ratings, feedback events, ratings state, "did this fit?" ratings |
| `library` | `activity` | Library saves, playlists |
| `recommendations` | `reco` | Context assembly, candidates, scoring, re-ranking, explanations, logging, taste profiles |
| `insights` | (reads `wellbeing`, `activity`) | On-read descriptive statistics, sufficiency checks, template rendering |
| `privacy` | `ops` | Export, deletion workflow, retention policies, audit events |
| `admin` | (read-only aggregates) | Catalogue health, model versions, recommendation metrics (k-anonymised) |
| `companion` (V2) | `companion` | Conversation storage, LLM tool loop, grounding validation |

### 4.3 Provider adapter interfaces

All external sources are reached through Python `Protocol`s, defined in `moodmusic_api/providers/base.py` and implemented in `providers/<name>/`. Domain and application code depend only on the protocol.

```python
class CatalogProvider(Protocol):
    name: str  # "jamendo", "local_file", ...
    display_name: str  # used in attribution
    analysis_permitted: bool  # do the provider's terms allow audio analysis?

    def iter_pages(self, *, max_tracks: int) -> AsyncIterator[Sequence[ProviderTrack]]: ...
    async def get_track(self, external_id: str) -> ProviderTrack | None: ...


class PlaybackProvider(Protocol):
    name: str

    async def resolve(
        self, external_ref: str
    ) -> PlayableStream | None: ...  # None: the provider no longer offers the track


class EnrichmentProvider(Protocol):  # MusicBrainz, Last.fm (V2)
    name: str

    def match_recording(
        self, title: str, artist: str, duration_ms: int | None
    ) -> MatchResult | None: ...


class AudioFetcher(Protocol):  # offline analysis only; respects licence + provider terms
    def fetch_for_analysis(self, source: TrackSource, dest: Path) -> Path: ...


class LLMProvider(Protocol):  # V2 companion
    def run_turn(
        self, messages: list[ChatMessage], tools: list[ToolSpec], budget: TokenBudget
    ) -> LLMTurn: ...
```

The playback endpoint answers with a discriminated union, so the front end can support new kinds of source without changing the domain:

```json
{ "kind": "stream",  "url": "https://…", "mime": "audio/mpeg" }
{ "kind": "embed",   "provider": "example", "embed_url": "https://…" }     // V2
{ "kind": "unavailable", "reason": "source_removed" }
```

Each `ProviderTrack` carries the licence URL, credit and source page as the provider sent them. The `catalog` module, not the adapter, normalises the licence, builds the attribution text and rejects incomplete tracks. Every provider therefore goes through the same licence rules during ingestion.

---

## 5. Offline ML and data pipelines

```mermaid
flowchart LR
    subgraph Ingest
      A1[Catalog ingest<br/>Jamendo / local manifest] --> A2[Normalise + licence check]
      A2 --> A3[(catalog.*)]
      A3 --> A4[MusicBrainz match<br/>1 req/s, cached]
    end
    subgraph Analyse
      B1[Fetch audio for analysis<br/>licence-permitted, temp storage] --> B2[Feature extraction<br/>librosa v1 feature set]
      B2 --> B3[(intel.audio_features)]
      B1 --> B4[Emotion inference<br/>windowed, production model]
      B4 --> B5[(intel.track_emotion_predictions)]
      B1 -. delete temp audio after analysis .-> B1
    end
    subgraph Embed
      C1[Build content vectors<br/>standardise + tag SVD + weighting] --> C2[(intel.track_embeddings<br/>pgvector)]
    end
    subgraph Train["Training (research → production)"]
      T1[DEAM / MTG-Jamendo<br/>manifests + checksums] --> T2[Feature extraction<br/>same code as B2]
      T2 --> T3[Train + grouped CV<br/>MLflow run]
      T3 --> T4[Model card + promotion check]
      T4 --> T5[(MLflow registry<br/>stage=production)]
    end
    A3 --> B1
    B3 --> C1
    B5 --> C1
    T5 --> B4
```

Key properties:

- **One feature-extraction implementation.** Training (DEAM) and catalogue inference use the same `moodmusic_ml.features` code and config, so feature definitions cannot drift between them.
- **Temporary audio.** Audio fetched for analysis sits in a temp directory, is deleted after extraction, and is never served. This respects Jamendo's "not designed to cache" term. Analysis happens only for tracks whose licence and provider terms permit it (checked in `AudioFetcher`). For Jamendo that means a track with `audiodownload_allowed = true`, and only once Jamendo has confirmed that analysis is acceptable ([DATA_SOURCES.md](DATA_SOURCES.md) §3).
- **Idempotent and incremental.** Each stage processes only items whose inputs changed (keyed on `feature_set_version`, `model_version_id` and the audio checksum).
- **Lineage.** Every prediction row carries `model_version_id`, which maps to an MLflow run, a git SHA and a dataset manifest hash.
- **Promotion.** Production predictions change only when a model passes its promotion rule ([ML_STRATEGY.md](ML_STRATEGY.md) §9). A pipeline run then re-infers, and the API picks up the new `catalog_matrix_version`.

---

## 6. Key data flows

### 6.1 Check-in → recommendations → play → feedback (the core loop)

```mermaid
sequenceDiagram
    autonumber
    actor U as User
    participant W as Web SPA
    participant A as API
    participant M as mood svc
    participant R as recommendations svc
    participant C as moodmusic_core (scoring)
    participant DB as PostgreSQL

    U->>W: Drag on Mood Field, choose goal "focus"
    W->>A: POST /api/v1/mood-checkins (if consented) or inline mood in reco request
    A->>M: create_checkin()
    M->>DB: INSERT wellbeing.mood_checkins (only if mood_tracking consent)
    W->>A: POST /api/v1/recommendations {goal, checkin_id | inline mood, limit:20}
    A->>R: recommend(user, context)
    R->>DB: load taste profile, recent plays, dislikes, preferences
    R->>R: candidates (in-memory catalogue matrix, playable only)
    R->>C: score(candidates, context, profile, weights_vN)
    C-->>R: scores + component traces
    R->>C: rerank_mmr(…) + explain(traces)
    R->>DB: INSERT reco.recommendation_requests + items (traces)
    A-->>W: 20 items with explanations
    U->>W: Play item #1
    W->>A: GET /api/v1/tracks/{id}/playback
    A-->>W: {kind:"stream", url, expires_at, attribution}
    W->>A: POST /api/v1/plays {track_id, recommendation_item_id}
    U->>W: Skip after 12 s
    W->>A: PATCH /api/v1/plays/{id} {end_reason:"skipped", ms_played:12000}
    A->>R: on_feedback() → update taste profile + session penalties
```

### 6.2 Playback source resolution

1. The SPA requests `GET /tracks/{id}/playback`.
2. The `playback` service loads the track's best active source (priority: `local_file` > `jamendo_stream`, configurable).
3. It calls the right `PlaybackProvider.resolve()`.
   - Jamendo returns a stream URL.
   - Local files return a short-lived signed object-storage URL (in development, the proxy's static route).
4. The response includes `attribution` and `license`. The player shows them for as long as the track plays.
5. If the provider no longer offers the track, the source is marked `unavailable`, `kind:"unavailable"` is returned, and the SPA auto-advances after 3 seconds. If the provider is down, nothing is marked and the SPA stops with a message, because the next track would fail too.

### 6.3 Insights (on-read computation)

`GET /insights/summary?period=30d`:

1. The consent check (`wellbeing_insights`) is enforced in the application layer.
2. The service loads the user's check-ins, daily logs and plays for the period (indexed by `user_id, created_at`).
3. Pure functions in `moodmusic_core.insights` compute the descriptive statistics, check sufficiency thresholds and pick templates.
4. The response is not persisted. An optional in-process cache keyed by `(user_id, period, data_version)` lasts 24 hours at most and is invalidated on any write or delete.

### 6.4 Account deletion

```mermaid
sequenceDiagram
    actor U as User
    participant A as API
    participant P as privacy svc
    participant DB as PostgreSQL
    participant S as Scheduler
    U->>A: DELETE /api/v1/me (with password re-auth)
    A->>P: request_deletion(user)
    P->>DB: users.status='pending_deletion', revoke all sessions, record ops.data_requests
    A-->>U: 202 Accepted (account inaccessible immediately)
    S->>DB: purge job: for requests older than the grace period (7 days)
    S->>DB: hard-delete all user-owned rows (cascade) in one transaction per user
    S->>DB: pseudonymise retained aggregates (recommendation logs → user_id NULL)
    S->>DB: ops.data_requests.status='completed' (no personal data kept)
```

Until the scheduler container exists, the API process runs the purge itself: at start and then every hour. A run that is lost is made up by the next one, and row locks keep several instances from doing the same work twice. The API must therefore run at least once in the 23 days after the grace period.

The grace period (7 days, during which the user may cancel by signing in and confirming) plus purge processing keeps completion **within 30 days** (FR-ACC-09). Backups age out within 35 days, as documented in the privacy notice.

### 6.5 Companion turn (V2)

```mermaid
sequenceDiagram
    actor U as User
    participant A as API (companion)
    participant L as LLMProvider
    participant T as Tool executors (catalog/reco/insights)
    U->>A: message
    A->>A: check consent → choose tool set (personal tools only with consent)
    loop until final answer or budget hit
      A->>L: messages + tool specs
      L-->>A: tool_use(search_catalog, …)
      A->>T: execute with user's authz
      T-->>A: results (IDs, features from DB)
    end
    A->>A: grounding validation: strip unknown/unplayable track IDs; render cards from DB
    A-->>U: streamed answer + validated track cards
```

---

## 7. Repository structure

A single monorepo, using a uv workspace for Python and pnpm for the front end.

```
moodmusic/
├── apps/
│   ├── web/                          # React + TS + Vite + Tailwind
│   │   ├── src/{app,routes,components,features,player,design-system,lib,api}/
│   │   └── tests/                    # Vitest + RTL; e2e/ with Playwright
│   └── api/
│       ├── src/moodmusic_api/
│       │   ├── main.py               # app factory, middleware, routers
│       │   ├── core/                 # config, logging, errors, security, db session, crypto
│       │   ├── modules/<module>/     # router.py schemas.py service.py repository.py models.py
│       │   └── providers/            # base.py, jamendo/, local_files/, musicbrainz/, llm/ (V2)
│       ├── migrations/               # Alembic
│       └── tests/{unit,integration,contract}/
├── packages/
│   └── moodmusic_core/               # PURE domain logic shared by API + ML evaluation
│       └── src/moodmusic_core/{mood,scoring,rerank,explain,insights,journey,metrics}/
│   └── moodmusic_song_index/         # local song search file: built by ml, read by the API
├── ml/
│   ├── src/moodmusic_ml/{features,emotion,embeddings,recsys,datasets,eval,registry}/
│   ├── pipelines/                    # Typer CLIs: ingest, analyse, embed, infer, train, evaluate
│   ├── configs/                      # YAML experiment configs (versioned)
│   ├── notebooks/                    # exploration only; findings re-implemented in src + tests
│   └── tests/
├── data/                             # gitignored except manifests/
│   ├── manifests/                    # dataset manifests (URLs, licences, checksums) - tracked
│   └── raw/ interim/ processed/
├── infra/
│   ├── compose.yaml                  # postgres(pgvector), migrate, api, web; later mailpit, scheduler, mlflow
│   ├── docker/                       # Dockerfiles (api, scheduler, ml-worker w/ Essentia optional)
│   └── proxy/                        # Caddy/Nginx config
├── docs/
│   ├── adr/                          # architecture decision records
│   ├── model-cards/
│   └── experiments/                  # experiment reports (one per study)
├── .github/workflows/                # lint, type-check, test, build, security scans
├── .env.example
└── PRD.md, SYSTEM_ARCHITECTURE.md, … README.md
```

---

## 8. Deployment architecture

### 8.1 Local development

`docker compose up` starts:

- `postgres`: a pgvector-enabled image, with initialisation scripts that enable `vector`, `pg_trgm`, `citext` and `pgcrypto`
- `api`: uvicorn with reload
- `web`: Vite dev server
- `migrate`: one-shot `alembic upgrade head` before the API starts
- later, when a milestone needs them: `scheduler` (M1 jobs), `mailpit` email catcher (M2 email), `mlflow` local UI (first tracked R1 run)

ML work runs in WSL2 or the `ml-worker` container on Windows. Essentia's Python bindings are not supported on native Windows.

### 8.2 Private beta (recommended low-cost topology)

```mermaid
flowchart LR
    b[Browser] --> cdn[CDN / static host<br/>SPA assets]
    b --> px[Reverse proxy<br/>TLS, same-origin /api]
    px --> api1[API container]
    api1 --> mpg[(Managed PostgreSQL<br/>pgvector, daily backups,<br/>PITR if available)]
    api1 --> s3[(Object storage<br/>private bucket, signed URLs)]
    cron[Scheduler container] --> mpg
```

- **Same-origin:** `app.<domain>` serves the SPA, and `app.<domain>/api` routes to the API. Refresh cookies can then be `SameSite=Strict`, with no CORS needed.
- **Hosting options**, chosen in M7 based on region (PRD Q3) and budget:
  - (a) a PaaS for containers plus managed Postgres, which needs the least ops work, or
  - (b) a single small VM with Docker Compose and Caddy, plus managed Postgres, which is the cheapest.

  Both meet NFR-COST-01 at beta scale.
- **Environments:** `local`, `staging` (seeded demo data only) and `production`. Configuration comes only from environment variables (12-factor).

---

## 9. Cross-cutting concerns

| Concern | Approach |
|---|---|
| Configuration | `pydantic-settings`, typed settings from the environment. `.env.example` lists every variable without values. Startup fails fast if a required secret is missing. |
| Logging | `structlog` JSON output. A request ID middleware (accepting an inbound `X-Request-ID`). Fields: `ts`, `level`, `event`, `request_id`, `route`, `status`, `latency_ms`, `user_ref` (a keyed hash, never the email). **A scrub processor drops mood values, notes, tokens and email addresses**, and a test enforces it. |
| Errors | RFC 9457 `application/problem+json` with a stable `type` URI per error class. Domain exceptions map to HTTP in a single handler. Unhandled errors return a generic 500 with the `request_id`. |
| Validation | Pydantic v2 models for every request and response. Strict types. Enum validation for goals and labels. Size limits (e.g. a note of at most 500 characters). |
| AuthN/AuthZ | See [SECURITY_AND_PRIVACY.md](SECURITY_AND_PRIVACY.md). A per-request `Principal` is injected, and **ownership checks happen in application services**, not routers. |
| Consent enforcement | A `ConsentGate` service called by the mood, insights and companion services. There is a decorator-style guard plus explicit checks for ephemeral mode. |
| Caching | An in-memory catalogue matrix in each API process, versioned by `catalog_matrix_version`, re-checked every 60 seconds. ETag/`Cache-Control` on public catalogue endpoints. No Redis in the MVP. |
| Background jobs | Scheduler container (supercronic + CLI commands). Each job is idempotent, takes a Postgres advisory lock, and records itself in `ops.job_runs`. |
| Observability | Logs, plus request metrics (latency histograms per route), plus domain metrics (recommendations served, skips, errors by provider). OpenTelemetry instrumentation can be added in V2. Optional error tracking with PII scrubbing. |
| Feature flags | A simple `ops.feature_flags` table plus environment overrides (e.g. `exploration_enabled`, `cf_enabled`). |
| Time | Everything is stored in UTC (`timestamptz`). The user's timezone is used to bucket daily logs and insights. |
| IDs | UUIDv7 for entities (time-ordered and index-friendly). `bigint` identities for high-volume event tables. |

---

## 10. Failure modes and graceful degradation

| Failure | Detection | Behaviour |
|---|---|---|
| Jamendo API down or slow | Timeouts, circuit breaker (5 failures in 60 s) | Playback offers demo catalogue tracks and a banner. Recommendations restrict to playable local sources. Ingestion retries later. |
| A stream URL fails in the browser | Audio element error event | Auto-advance and report `end_reason=error`. The backend marks the source `needs_recheck`. |
| MusicBrainz rate-limited (503) | HTTP status | Exponential back-off. Enrichment is optional, so nothing user-facing breaks. |
| Emotion predictions missing for a track | Null in matrix | Mood-fit falls back to a heuristic (arousal from energy, valence neutral with high uncertainty). The explanation says "estimated". |
| Database unavailable | Readiness probe fails | 503 problem response. The SPA shows offline state, and playback of the current track continues. |
| LLM provider error (V2) | Exception or timeout | The companion shows a "temporarily unavailable" message. The core app is unaffected. |

---

## 11. Scalability path (do not build ahead of need)

| Trigger (measured) | Change |
|---|---|
| Catalogue over ~200k tracks, or in-memory matrix memory over ~500 MB per worker | Move candidate generation to pgvector HNSW queries and keep only re-ranking in memory |
| Many API replicas, or slow catalogue refresh | Shared cache (Redis) for the catalogue matrix version and session penalties |
| Job runtime or concurrency limits reached | Introduce a task queue (e.g. arq or Celery with Redis) for ingestion and analysis |
| Personal CF models need frequent retraining | A dedicated `ml-worker` service with a training schedule and a model artefact store |
| Read load on Postgres | Read replica for insights and admin analytics |
| A team grows around one module (e.g. companion) | Extract that module as a service. Its boundary already exists. |

---

## 12. Architecture decision records

| ADR | Title | Status |
|---|---|---|
| [ADR-001](docs/adr/0001-modular-monolith.md) | Modular monolith over microservices | Accepted (2026-12-21) |
| [ADR-002](docs/adr/0002-postgres-pgvector-pgtrgm.md) | PostgreSQL + pgvector + pg_trgm instead of a separate vector DB or search engine | Accepted (2026-12-21) |
| [ADR-003](docs/adr/0003-offline-batch-ml.md) | Offline batch ML; the API serves precomputed features and predictions | Accepted (2026-12-21) |
| [ADR-004](docs/adr/0004-shared-core-package.md) | Shared pure `moodmusic_core` package for scoring and evaluation parity | Accepted (2026-12-21) |
| [ADR-005](docs/adr/0005-provider-adapters-no-spotify-mvp.md) | Provider adapters; Spotify excluded from the MVP | Accepted (2026-12-21) |
| [ADR-006](docs/adr/0006-same-origin-auth-tokens.md) | Same-origin SPA + API; refresh token in an httpOnly cookie; access token in memory | Accepted (2026-12-21) |
| [ADR-007](docs/adr/0007-self-reported-mood-only.md) | Self-reported mood only; no emotion inference about users | Accepted (2026-12-21) |
| [ADR-008](docs/adr/0008-insights-on-read.md) | Insights computed on read; nothing stored | Accepted (2026-12-21) |
| [ADR-009](docs/adr/0009-mlflow-and-manifests.md) | MLflow (local) for experiment tracking and registry; dataset manifests with checksums | Accepted (2026-12-21) |
| [ADR-010](docs/adr/0010-no-broker-in-mvp.md) | No message broker in the MVP; scheduler + idempotent jobs | Accepted (2026-12-21) |

ADR files are created in `docs/adr/` during M0, and each is accepted when the product owner approves this document.
