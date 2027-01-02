# MoodMusic AI

**Mood-aware discovery of independent music: transparent recommendations, honest music intelligence, private wellbeing insights.**

> **Status: milestone M0 nearly complete (2026-12-22).** The skeleton exists: API health endpoints, baseline migration, web shell, CI, ADRs and the data tooling. Song search and song reports are the first product feature, followed by accounts, one-tap song mood ratings, listening history, mood check-ins, likes and playlists. The first emotion models are trained and compared for research only: they work on 45-second excerpts, but **not yet for valence on full songs** ([EXP-B1](docs/experiments/EXP-B1.md)). The data checks are done ([SPIKE-M0](docs/experiments/SPIKE-M0.md)).

---

## What it is

MoodMusic AI is a web app where you:

1. **Check in.** Place yourself on the *Mood Field* (how pleasant and how energetic you feel) and choose a goal: focus, relax, energise, uplift, wind down, match my mood, or explore.
2. **Get recommendations that explain themselves.** "Close to the calm state you asked for · steady 88 BPM, tagged instrumental · sounds like a track you liked."
3. **Listen legally** to Creative Commons music, with attribution for every track.
4. **Explore music intelligence:** tempo, key, loudness, energy and *predicted* perceived emotion, each with its confidence and how it was computed.
5. **Reflect.** See your own mood and listening trends, described as patterns, never as health claims. Your data is opt-in, exportable and deletable.

What it is **not**: a medical or therapy product, a streaming service for mainstream songs (they get a report, and play in YouTube's player or your own music app), or a system that infers your emotions. Your mood is always **self-reported**.

## Key decisions at a glance

| Topic | Decision | Details |
|---|---|---|
| Song search and reports | MusicBrainz for any song, mainstream included; mood comes from listener ratings. | [ADR-011](docs/adr/0011-song-reports-musicbrainz-jamendo.md) |
| Catalogue and playback | Jamendo (CC-licensed, non-commercial terms) + local demo tracks, behind provider adapters. **Spotify excluded** from the MVP. | [DATA_SOURCES.md](DATA_SOURCES.md) |
| Playing famous songs | YouTube's own player on the song page and in playlists. Needs your own free key in `MM_YOUTUBE_API_KEY`. | [ADR-012](docs/adr/0012-youtube-player-for-songs.md) |
| Architecture | Modular-monolith FastAPI + React/TS SPA + PostgreSQL (pgvector, pg_trgm) + offline ML pipelines | [SYSTEM_ARCHITECTURE.md](SYSTEM_ARCHITECTURE.md) |
| Recommender | Content-based + uncertainty-aware mood fit + goal context + novelty, MMR diversity, exact explanations. CF/MF/LTR later, once data exists. | [RECOMMENDATION_ENGINE.md](RECOMMENDATION_ENGINE.md) |
| ML | Own audio features (librosa); DEAM-trained perceived-emotion model; baselines before deep learning; reproducible experiments | [ML_STRATEGY.md](ML_STRATEGY.md) |
| Privacy | Wellbeing data opt-in (explicit consent), ephemeral mode, export and deletion, no trackers | [SECURITY_AND_PRIVACY.md](SECURITY_AND_PRIVACY.md) |

## Documentation index

| Document | Contents |
|---|---|
| [PRD.md](PRD.md) | Vision, reality check of the brief, personas, journeys, functional and non-functional requirements, MVP/V2/research scope, metrics, risks, open questions |
| [SYSTEM_ARCHITECTURE.md](SYSTEM_ARCHITECTURE.md) | C4 diagrams, modules and layering, provider adapters, pipelines, data flows, deployment, ADR list |
| [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md) | Schemas, tables, constraints, indexes, export and deletion map, retention |
| [API_SPECIFICATION.md](API_SPECIFICATION.md) | REST conventions, auth, errors, endpoint catalogue, examples, rate limits |
| [ML_STRATEGY.md](ML_STRATEGY.md) | Feature extraction, emotion model, content vectors, insights statistics, companion evaluation, arc sequencing, experiment registry |
| [RECOMMENDATION_ENGINE.md](RECOMMENDATION_ENGINE.md) | Pipeline, formulas, worked examples, cold start, feedback learning, CF/ALS/BPR/LTR, evaluation protocols |
| [DEVELOPMENT_ROADMAP.md](DEVELOPMENT_ROADMAP.md) | Milestones M0–M7 (MVP), V2, research tracks, dependencies, exit criteria |
| [TECH_STACK.md](TECH_STACK.md) | Technology choices and justification, changes from the preferred stack, Windows notes |
| [SECURITY_AND_PRIVACY.md](SECURITY_AND_PRIVACY.md) | Threat model, auth, authorisation, consent, encryption, retention, wellbeing safety, review checklist |
| [DATA_SOURCES.md](DATA_SOURCES.md) | Verified assessment of Spotify, Jamendo, MusicBrainz, Last.fm, DEAM, MTG-Jamendo and others, with sources |

## Repository layout

```
apps/web            React + TypeScript + Vite + Tailwind SPA
apps/api            FastAPI modular monolith (+ Alembic migrations)
packages/moodmusic_core   Pure scoring / metrics / insights logic shared by API and ML
packages/moodmusic_song_index  Local song search file: built by ML, read by the API
ml/                 Feature extraction, emotion models, recsys experiments, pipelines (Typer CLIs)
data/manifests/     Dataset manifests with licences + checksums (raw data is git-ignored)
infra/              Docker Compose and Dockerfiles
docs/               ADRs (docs/adr), experiment reports (docs/experiments), model cards
.github/workflows/  CI: lint, types, tests with Postgres, contract, bundle budget, security scans
```

## Setup

Prerequisites:

- Git
- [uv](https://docs.astral.sh/uv/) (it installs Python 3.12 for you; `.python-version` pins it)
- Node.js 24 LTS (newer works) + pnpm 10
- Docker Desktop with the WSL2 backend, for the Compose stack and local database tests
- ffmpeg is **not** needed for M0: MP3/WAV/FLAC decode through libsndfile

Native Windows works for the API, web and ML spike code (this is how M0 was built). WSL2 is recommended once Docker is in use ([TECH_STACK.md](TECH_STACK.md) §10).

```powershell
Copy-Item .env.example .env      # fill in values locally; never commit .env
uv sync --all-packages           # Python workspace: api, core, ml
pnpm install                     # web app
```

### Run it

| What | Command |
|---|---|
| Whole stack (Postgres, migrations, API, web) | `docker compose -f infra/compose.yaml --env-file .env up --build` |
| API only (needs a Postgres in `MM_DATABASE_URL`) | `uv run uvicorn moodmusic_api.main:create_app --factory --reload` |
| Apply migrations | `uv run alembic -c apps/api/alembic.ini upgrade head` |
| Web only (proxies `/api` to `MM_WEB_API_PROXY`, default `http://localhost:8000`) | `pnpm dev` |

The API serves `/api/v1/healthz`, `/api/v1/readyz` (database and migration checks) and `/api/v1/version`. Interactive docs are at `/api/v1/docs` outside production.

### Check it

| What | Command |
|---|---|
| Python lint, format, types | `uv run ruff check .` · `uv run ruff format --check .` · `uv run mypy` |
| Python tests | `uv run pytest`. Migration tests run only when `MM_TEST_DATABASE_URL` points at a disposable database; CI provides one. |
| Web | `pnpm --dir apps/web lint` · `typecheck` · `test` · `build` · `check:bundle` |
| API contract | After an intended API change: `uv run python -m moodmusic_api.openapi_export apps/api/openapi.json`, then `pnpm --dir apps/web gen:api` |

### Local song search (optional)

Without it, every new search asks MusicBrainz's live service, which is slow and often busy. With it, searches are answered from a file on your computer, rank popular songs first and forgive misspellings. A report still asks MusicBrainz once per song, for the year and album.

1. Download and extract the newest [canonical dump](https://data.metabrainz.org/pub/musicbrainz/canonical_data/) (about 2.4 GB, CC0). Keep it, and the files below, outside the repository.
2. Fetch listen counts from ListenBrainz (CC0). `--dry-run` says how many songs it would ask for. This took a developer laptop most of a day in total, because the service was often slow. It continues where it stopped: `uv run mm-ml spike song-listens <canonical_musicbrainz_data.csv> <canonical_recording_redirect.csv> <listens.csv>`
3. Build the search file: `uv run mm-ml spike song-index <canonical_musicbrainz_data.csv> <songs.db> --source-date <date of the dump> --listens <listens.csv>`. This takes about 50 minutes and 7 GB.
4. Set `MM_SONG_INDEX` in `.env` to the path of `songs.db` and restart the API. The Docker Compose stack does not mount the file, so run the API natively for this.

Songs released after the dump are not found. MusicBrainz publishes a new dump twice a month; repeat the steps to update.

### Music catalogue

Needs a migrated database and your own Jamendo client ID in `.env`. It stores metadata only, never audio.

| What | Command |
|---|---|
| Import the most popular tracks (safe to repeat) | `uv run python -m moodmusic_api.modules.catalog.cli import --max-tracks 500` |
| Count what removing Jamendo would delete | `uv run python -m moodmusic_api.modules.catalog.cli remove --provider jamendo` |
| Delete all Jamendo content | the same command with `--yes` |

An import prints its report as JSON and stores it in `catalog.ingestion_runs`. Jamendo can take over a minute to answer.

Imported tracks are at `/discover/music`. The API needs the same client ID to play them, and you need to be signed in, unless `MM_DEV_OPEN_CATALOGUE=true`. The browser streams the audio straight from Jamendo; nothing is saved.

### Data and ML tooling (`mm-ml`)

| What | Command |
|---|---|
| Verify a dataset against its manifest | `uv run mm-ml manifest verify data/manifests/deam.yaml` |
| Pin checksums after a download | `uv run mm-ml manifest hash data/manifests/deam.yaml --write` |
| Spike A, Jamendo catalogue (your own client ID in `.env`) | `uv run --env-file .env mm-ml spike catalogue --total 500` |
| Spike B, analysis throughput | `uv run mm-ml spike analyse <folder of permitted audio>` |
| Spike C, DEAM / MTG-Jamendo checks | `uv run mm-ml spike datasets --deam-dir ... --mtg-dir ...` |
| M1a: song coverage in MusicBrainz and AcousticBrainz | `uv run mm-ml spike coverage` |
| M1a: measure the [local song search](#local-song-search-optional) | `uv run mm-ml spike song-search <songs.db>` |
| R1: freeze the DEAM test split, mean baseline | `uv run mm-ml r1 split --deam-dir ...` · `uv run mm-ml r1 baseline-mean --deam-dir ...` |
| R1: extract features, train, compare | `uv run mm-ml r1 features <audio folder>` · `uv run mm-ml r1 train --deam-dir ... --model svr` · `uv run mm-ml r1 compare` |

## Data, music and licences

- Playable music comes from Creative Commons sources and keeps its per-track licence, artist credit and source link. The platform is **non-commercial** unless and until licences are negotiated ([DATA_SOURCES.md](DATA_SOURCES.md) §7).
- Research datasets (DEAM, MTG-Jamendo) are licensed for **non-commercial** use, and models trained on them inherit that constraint.
- Third-party catalogue data is **not committed** to this repository. It is fetched by the ingestion pipeline under the operator's own API credentials and the provider's terms.

## Contributing workflow

Trunk-based development with short-lived branches and one PR per task. CI must pass (lint, types, tests, migrations, security scans). Documentation is updated in the same PR as the code. See [DEVELOPMENT_ROADMAP.md](DEVELOPMENT_ROADMAP.md) §2.

## Licence

To be decided by the product owner before the repository is made public. The music, datasets and fonts used each keep their own licences.
