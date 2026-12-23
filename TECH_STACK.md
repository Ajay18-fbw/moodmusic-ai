# MoodMusic AI: Technology Stack and Decisions

Version 0.1 (draft for approval) · 2026-12-20

The product owner's preferred stack (React, Tailwind, FastAPI, PostgreSQL, Python ML, Docker) is kept. The changes and additions below are explained in §9. Exact versions are pinned in lockfiles in M0 (`uv.lock`, `pnpm-lock.yaml`), and this document records *choices*, not patch versions.

---

## 1. Summary

| Layer | Choice | Alternatives considered | Why this choice |
|---|---|---|---|
| Front-end language | **TypeScript (strict)** | JavaScript | Types generated from OpenAPI catch contract errors at compile time, and refactors are safer |
| UI framework | **React** (current major) + **Vite** SPA | Next.js, Remix | Authenticated app with no SEO need. A simple static deployment. No server runtime to secure. Same-origin with the API. |
| Styling | **Tailwind CSS** (v4) + design tokens (CSS variables) | CSS Modules, styled-components | Fast iteration and consistent tokens for the "Nocturne" identity. Purged CSS keeps bundles small. |
| Accessible primitives | **Radix UI** primitives (custom-styled) | MUI, Chakra | Unstyled, accessible building blocks, so there is no "template look" (PRD §12) |
| Server state | **TanStack Query** | Redux Toolkit Query, SWR | Caching, retries and invalidation for REST, with little boilerplate |
| Client state | **Zustand** (player/queue store) | Redux, Context | A tiny, simple store that suits the persistent player |
| Routing | **React Router** | TanStack Router | Mature, with lazy routes for code splitting |
| Charts | **Recharts** for standard charts; **custom SVG/Canvas** for the Mood Field | visx, ECharts | Quick standard charts, plus full control of the signature visual |
| Audio | **HTMLAudioElement** + **Media Session API** | Howler.js | Native, streams MP3/OGG, no extra dependency |
| Back-end framework | **FastAPI** + **Pydantic v2** | Django REST, Flask | Typed validation, async I/O, automatic OpenAPI, Python shared with ML |
| ORM / migrations | **SQLAlchemy 2.0** (async, `asyncpg`) + **Alembic** | SQLModel, Django ORM | Explicit, mature and well documented. Alembic is the standard. |
| Database | **PostgreSQL 17+** with **pgvector**, **pg_trgm**, **citext**, **pgcrypto** | + Elasticsearch, + a vector DB | One datastore for relational data, full-text and fuzzy search, and vectors, which is enough at our scale (ADR-002) |
| Python tooling | **uv** (workspace + lockfile), **Ruff** (lint + format), **mypy** (strict on domain) | Poetry, pip-tools, Black, flake8 | Fast, reproducible installs, and one tool for lint and format |
| Logging | **structlog** (JSON) | stdlib logging alone | Structured logs plus a scrubbing processor for sensitive data |
| Auth primitives | **argon2-cffi** (Argon2id), **PyJWT**, `secrets` | passlib (unmaintained), a hosted auth SaaS | Standard, auditable primitives. No third party holds user identities. |
| HTTP client | **httpx** + **tenacity** (retries with back-off) | requests, aiohttp | Async, timeouts, plays well with FastAPI |
| CLIs and pipelines | **Typer** | Click, argparse | Typed CLIs for ingest, analyse, train and infer |
| ML core | **NumPy, pandas, SciPy, scikit-learn** | n/a | Standard, transparent and good for learning |
| Audio | **librosa**, **soundfile**, **pyloudnorm**, ffmpeg | Essentia (research, Docker/WSL2) | Works on Windows, transparent maths |
| Boosting / LTR | **LightGBM** | XGBoost, CatBoost | Fast, has LambdaRank built in, Windows wheels |
| Explainability | **SHAP** (TreeSHAP) | LIME | Exact for tree models. Used where it adds value (PRD C10). |
| Experiment tracking | **MLflow** (local SQLite + artefact dir) | Weights & Biases, plain CSV | Free and local, with a model registry and UI |
| Hyperparameter search | **Optuna** (or scikit-learn's search) | Hyperopt | Simple, reproducible with seeds |
| Deep learning | **PyTorch**, **research track R2 only** | TensorFlow, JAX | The dominant research ecosystem. Deferred until baselines exist (PRD C11). |
| Containers | **Docker** + **Docker Compose** | Kubernetes | Right-sized for a beta. Kubernetes would be premature. |
| Reverse proxy | **Caddy** | Nginx, Traefik | Automatic TLS with a minimal configuration |
| CI/CD | **GitHub Actions** | GitLab CI | Assumes the repository is on GitHub (confirm in M0) |
| Scheduling | **supercronic** in a scheduler container, running Typer commands | Celery beat, APScheduler | No broker needed. Jobs are idempotent and locked. |

---

## 2. Front end

- **Structure:** feature-oriented folders (`features/checkin`, `features/recommendations`, …), a `design-system/` of tokens and primitives, `player/` (store + audio engine + Media Session), and `api/` (generated types + typed fetch + query hooks).
- **Design tokens:** colours, type scale, spacing, radii and motion durations are CSS custom properties, consumed by Tailwind's theme. Contrast is checked automatically in tests (token pairs ≥ 4.5:1).
- **Fonts:** Fraunces, Inter and JetBrains Mono (all OFL), self-hosted (no third-party font CDN, for privacy) with `font-display: swap`.
- **Performance:** route-level lazy loading, prefetch on hover for main routes, and image `loading="lazy"`. The initial JS budget is 250 KB gzipped (checked in CI with a bundle-size check).
- **Accessibility:** eslint-plugin-jsx-a11y, axe checks in component and E2E tests, a keyboard-only test path for the core flows, and `prefers-reduced-motion` honoured globally.
- **Security:** no tokens in localStorage (the access token lives in memory). A strict CSP (no inline scripts), Trusted Types where supported, and no `dangerouslySetInnerHTML` (lint rule).

## 3. Back end

- **Pattern:** clean architecture modules ([SYSTEM_ARCHITECTURE.md](SYSTEM_ARCHITECTURE.md) §4). Dependency injection through FastAPI `Depends` at the router edge only. Services receive repositories and providers through constructors (so they are testable without FastAPI).
- **Async:** async SQLAlchemy sessions, and httpx for provider calls. CPU-bound NumPy scoring runs synchronously; it is fast ([RECOMMENDATION_ENGINE.md](RECOMMENDATION_ENGINE.md) §6.1). It can be moved to a thread pool if profiling shows event-loop blocking.
- **Settings:** `pydantic-settings`, environment variables only. A `.env.example` documents every variable. Start-up fails fast if a required secret is missing.
- **Rate limiting:** a small in-process token-bucket middleware keyed by IP, user and route class (MVP, single instance). It moves to Redis when there is more than one replica.

## 4. Database

- **PostgreSQL 17+.** PostgreSQL 18 is acceptable if the pgvector image and managed provider support it. Choose in M0.
- **Extensions:** `vector` (HNSW indexes for similar-track KNN), `pg_trgm` (fuzzy search), `citext` (case-insensitive email), `pgcrypto` (UUID helpers and digest functions).
- **Roles:** an `app_rw` role for the API with access to all schemas, and an `app_wellbeing` role used only by mood and insights repositories, if separate pools prove worthwhile (evaluated in M2). A read-only `analytics_ro` role for the admin aggregates. Migrations run as `migrator`.
- **Managed hosting** must support pgvector, daily backups (35-day retention) and encryption at rest.

## 5. ML and data

- `ml/` is a separate uv workspace member with heavy dependencies (librosa, LightGBM, MLflow, and later PyTorch). It is **not** installed in the API image.
- `packages/moodmusic_core` holds pure scoring, metrics and insights code, with NumPy as its only dependency. Both the API and the ML package depend on it.
- `packages/moodmusic_song_index` holds the local song search (SQLite FTS5, standard library only). The ML package builds and measures the file; the API reads it.
- **Data versioning:** manifests with SHA-256 checksums and content-hashed derived datasets ([ML_STRATEGY.md](ML_STRATEGY.md) §3.1). DVC is optional later.
- **Notebooks** are for exploration only. Any result that matters is reimplemented in `src/` with tests and reproduced by a pipeline command.

## 6. Infrastructure and DevOps

- **Local:** `docker compose up` brings up postgres (pgvector), api, web, mailpit, scheduler and an optional mlflow. On Windows, run Docker Desktop with the WSL2 backend.
- **CI on every PR:**
  1. Ruff, mypy, ESLint, tsc
  2. pytest (unit + integration against Postgres in a container) + Vitest
  3. Alembic upgrade/downgrade test
  4. OpenAPI snapshot diff
  5. Security: gitleaks (secrets), pip-audit and pnpm audit (dependencies), Semgrep and Bandit (SAST), Trivy (images)
  6. Build images
  7. Playwright smoke tests on main
- **CD (M7):** build and push images on tag, deploy to staging automatically and to production manually, with migrations run as a separate release step.
- **Hosting:** chosen in M7 based on region (PRD Q3) and the ≤ US$50/month target. Options: (a) a container PaaS + managed Postgres, or (b) a single small VM running Compose + Caddy + managed Postgres. Object storage holds demo audio, exports and model artefacts.
- **Observability:** structured logs to the platform's log store (30-day retention), request metrics, and optional error tracking with PII scrubbing.

## 7. AI companion: LLM provider (V2)

The LLM call sits behind the `LLMProvider` interface, so the provider can change. The recommendation below should be re-checked against live provider documentation at V2 kick-off, because model line-ups and API details change quickly.

| Aspect | Recommendation |
|---|---|
| Integration surface | **Messages API with tool use, using a manual tool loop that we host in the API service.** We need per-call authorisation, consent checks, logging, a user-confirmation step for side-effecting tools (`create_playlist`) and server-side grounding validation, and a manual loop gives full control over all of these. |
| Considered and not chosen | A hosted agent platform (provider-run loop with sandbox containers). Rejected for this feature because our tools are database queries over sensitive data that should not leave our service boundary, no sandbox or code execution is needed, and per-session containers would add cost and data-retention surface. |
| Default model | **Claude Opus 5.5 (`claude-opus-5-5`)**: the provider's current default, most capable general model. Whether to use a cheaper tier for this chat workload (Claude Sonnet 5.5 or Claude Haiku 5.5) is a **cost/quality decision for the product owner**, made on the companion evaluation set ([ML_STRATEGY.md](ML_STRATEGY.md) §9.3), not assumed in advance. |
| Request settings | Adaptive thinking with an explicit `effort` setting (start low for chat and measure). Streaming to the client over SSE. `tool_choice: auto` with `strict: true` tool schemas (forced tool choice is not supported on the newest models). No sampling parameters, which current models reject. Prompt caching for the stable system prompt and tool definitions. |
| Reliability | Handle `stop_reason: "refusal"` explicitly. Enable the provider's server-side fallback option for refusals where available. Typed SDK error handling. Timeouts and a per-user daily cap. |
| Credentials | A server-side API key held in the deployment platform's secret store. Never in the repository or the client. |
| Data handling | Send only what tools return (IDs, catalogue fields, aggregated listening summaries), and nothing personal without `companion_personal_context` consent. Review the provider's data-retention and training terms before launch, and record them in the privacy notice. |
| SDK | The official Python SDK (`anthropic`). Never an OpenAI-compatible shim. |

## 8. Testing and quality

| Layer | Tools | Focus |
|---|---|---|
| Domain (Python) | pytest, **Hypothesis** (property tests) | Scoring, MMR, explanations, mood maths, insight statistics, metrics. ≥ 85% coverage. |
| API | pytest + httpx `AsyncClient` against a real Postgres container (testcontainers) | AuthN/Z, consent gates, ownership, validation, problem details, deletion completeness |
| Contract | OpenAPI snapshot + schemathesis-style fuzzing | No unreviewed breaking changes; robustness |
| ML | pytest on synthetic signals; golden-file tests for feature extraction; reproducibility test (same seed → same metrics) | Correctness and reproducibility |
| Front end | Vitest + React Testing Library + axe | Components, hooks, accessibility |
| E2E | Playwright | Onboarding → check-in → recommendations → play → feedback; export and delete; keyboard-only path |
| Performance | Locust or k6 (light), plus a pytest benchmark for the scorer | NFR-PERF-01 |
| Security | gitleaks, pip-audit, pnpm audit, Semgrep/Bandit, Trivy, OWASP ZAP baseline scan (M7) | NFR-SEC |

## 9. Changes from the preferred stack (and why)

| Change | Reason |
|---|---|
| **TypeScript instead of JavaScript** | The brief allowed either. TypeScript prevents a whole class of API-contract bugs through generated types. |
| **Vite SPA rather than Next.js** | No SEO need and simpler, cheaper, more secure hosting (static files). Same-origin auth is straightforward. |
| **pgvector + pg_trgm inside PostgreSQL** | Avoids running a separate vector DB and search engine at our scale. Fewer moving parts. |
| **Spotify removed from the MVP** | Deprecated features, Development Mode caps and the ML-training prohibition ([DATA_SOURCES.md](DATA_SOURCES.md) §2). |
| **Jamendo + local files as playback sources** | The only free, legal, API-accessible streaming catalogue found that fits non-commercial use. |
| **No Celery/Redis in the MVP** | Jobs are daily or weekly and idempotent. A broker adds operations and failure modes without a current need. |
| **MLflow added** | Required for "reproducible ML experiments and versioned models". |
| **uv instead of pip/Poetry** | Fast, deterministic lockfile, and workspace support for api/ml/core. |
| **Essentia only via Docker/WSL2** | No Windows Python bindings, and its pretrained models are non-commercial. |
| **PyTorch deferred to R2** | Baselines first. DEAM is small. |
| **A shared `moodmusic_core` package** | Guarantees offline evaluation uses the production ranking code. |

## 10. Windows development notes

The product owner's machine runs Windows 11.

- Use **WSL2 (Ubuntu)** for Python and ML work, and Docker Desktop with the WSL2 backend. Keep the repository inside the WSL filesystem for speed.
- Install **ffmpeg** in WSL (`apt install ffmpeg`) for MP3 decoding by librosa and audioread.
- Run Essentia (research) in the provided `ml-worker` Docker image.
- The front end can run natively on Windows or in WSL. Pick one to avoid `node_modules` platform clashes.
- Line endings: `.gitattributes` with `* text=auto eol=lf`.

**Lessons from building M0 natively on Windows (2026-12-21):**

- The API, web and ML spike code all run natively on Windows. Python 3.12 is pinned (`.python-version`) and installed by uv; the system Python is not used.
- If `uv python install` fails inside `AppData` (seen when uv runs from a sandboxed app), set `UV_PYTHON_INSTALL_DIR` to a folder in your profile, e.g. `%USERPROFILE%\.uv-python`.
- **Do not keep the repository in a OneDrive-synced folder.** `.venv` and `node_modules` hold tens of thousands of files: sync slows installs a lot and can lock files mid-install. Use a path such as `C:\dev\MoodAi_music`, or pause sync while installing.
  If the repository has to stay in OneDrive, keep the large parts out of it: set `UV_PROJECT_ENVIRONMENT` to a folder such as `%USERPROFILE%\.venvs\moodmusic-ai` together with `UV_LINK_MODE=copy`, and keep dataset audio in a separate data folder such as `%USERPROFILE%\moodmusic-data` (pass it with `--data-root`).
- ffmpeg is optional for now: the `soundfile` wheels bundle libsndfile 1.2, which decodes MP3, WAV, FLAC and OGG.

## 11. Deliberately not used (yet), and when to reconsider

| Technology | Reconsider when |
|---|---|
| Microservices / Kubernetes | A module needs independent scaling or a separate team ([SYSTEM_ARCHITECTURE.md](SYSTEM_ARCHITECTURE.md) §11) |
| Redis | More than one API replica (rate limits, shared caches), or a task queue is needed |
| Elasticsearch / OpenSearch | Search relevance needs beyond PostgreSQL FTS and trigram, or more than ~1M documents |
| Dedicated vector DB | More than ~10M vectors, or a need for filtered ANN that pgvector can't serve within latency |
| Kafka / event streaming | Real-time analytics at scale |
| Feature store | Multiple online models sharing features with freshness requirements |
| GraphQL | Multiple clients with diverging data needs |

## 12. Version and dependency policy

- Pin everything with lockfiles. Renovate or Dependabot opens weekly update PRs, and security patches are applied within 7 days.
- Python 3.12 (broadest ML wheel support at decision time; re-evaluate 3.13 in M0). Node.js active LTS.
- No dependency is added without a recorded reason (PR description) and a licence check (permissive licence for the app; NC licences only in research code paths, documented).
