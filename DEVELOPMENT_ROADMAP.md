# MoodMusic AI: Development Roadmap

Version 0.1 (draft for approval) · 2026-12-20

**Planning assumptions** (PRD A2, Q2): a solo developer at about 15–20 focused hours a week. Estimates are in **focused weeks** at that pace and include tests and documentation. They are deliberately ranges. We re-plan at every milestone review instead of pretending to precision.

---

## 1. Overview

| Phase | Milestones | Outcome | Estimate |
|---|---|---|---|
| **MVP** | M0–M7 | Private beta for 10–30 testers. All P0 requirements done. | ~19–25 focused weeks |
| **V2** | M8–M12 | CF hybrid, companion, listening arcs, pattern insights, provider expansion | Planned after beta learnings |
| **Research** | R1–R5 (parallel tracks) | Emotion models, deep and transfer learning, CF/MF from scratch, LTR and off-policy evaluation | Interleaved; never blocks the MVP |

```mermaid
flowchart LR
    M0[M0 Foundations<br/>+ data spike] --> M1[M1 Catalogue<br/>+ playback]
    M0 --> R1[R1 MER baselines<br/>DEAM]
    M1 --> M2[M2 Accounts, consent,<br/>privacy, play logging]
    M1 --> M3[M3 Music intelligence<br/>pipeline]
    R1 --> M3
    M2 --> M4[M4 Mood check-in,<br/>feedback, library]
    M3 --> M5[M5 Recommender v1<br/>+ explanations + eval]
    M4 --> M5
    M4 --> M6[M6 Insights<br/>+ analytics]
    M5 --> M6
    M5 --> M7[M7 Hardening<br/>+ beta launch]
    M6 --> M7
    M3 --> R2[R2 CNN]
    R2 --> R3[R3 Transfer +<br/>cross-dataset]
    M5 --> R4[R4 CF/MF from scratch<br/>ListenBrainz]
    M7 --> V2[V2: M8–M12]
    R4 --> V2
    M7 --> R5[R5 LTR + OPE<br/>needs beta data]
```

---

## 2. Ways of working

- **Branching:** trunk-based. Short-lived feature branches, one PR per task, and squash merges using conventional commit messages.
- **Definition of done (each task):** code + tests (unit, plus integration where relevant) + docs updated in the same PR + CI green (lint, types, tests, security scans) + acceptance criteria demonstrated.
- **Tracking:** GitHub Issues/Projects (or similar), labelled `P0`, `P1`, `P2`, `R`, by milestone and by module.
- **Milestone review (end of each milestone):**
  1. a demo
  2. exit criteria checked
  3. metrics captured
  4. the security checklist ([SECURITY_AND_PRIVACY.md](SECURITY_AND_PRIVACY.md) §14)
  5. a retrospective
  6. a re-estimate of the remaining milestones
  7. documentation updated
- **Learning notes:** each milestone ends with a short "what I learned" section in `docs/experiments/` or `docs/adr/`, covering the algorithms implemented and the surprises.

---

## 3. MVP milestones

### M0: Foundations and data feasibility spike (≈2 weeks), proposed first milestone

**Goal:** a runnable, tested skeleton, plus evidence that the riskiest assumptions hold: catalogue access, licences, analysis throughput and datasets.

| # | Task | Deliverable |
|---|---|---|
| 0.1 | Monorepo scaffold: uv workspace (`apps/api`, `packages/moodmusic_core`, `ml`), pnpm (`apps/web`), `.gitattributes`, `.editorconfig`, pre-commit (Ruff, gitleaks) | Repo structure per [SYSTEM_ARCHITECTURE.md](SYSTEM_ARCHITECTURE.md) §7 |
| 0.2 | Docker Compose: postgres (pgvector), api, web, mailpit; `.env.example` | `docker compose up` works on Windows (WSL2) |
| 0.3 | FastAPI skeleton: settings, structlog + request IDs + scrubbing processor, problem-details handler, `/healthz`, `/readyz`, `/version` | Tested app factory |
| 0.4 | Alembic baseline: extensions, schemas, reference seeds (licences, genres, tags, `feature_sets.v1`, `algorithm_versions.hybrid-1.0.0`) | Migration tests in CI |
| 0.5 | React + Vite + TS + Tailwind shell: design tokens (Nocturne), fonts, app layout (rail + bottom bar), player placeholder, routing, generated API client pipeline | Contrast test for tokens |
| 0.6 | CI: lint, types, tests (with a Postgres service), migrations, OpenAPI snapshot, security scans, bundle budget | Green pipeline |
| 0.7 | ADR-001…010 written | `docs/adr/` |
| 0.8 | **Data spike A (catalogue):** with the product owner's Jamendo client ID, fetch ~500 tracks of metadata; verify licence, attribution and source-page fields; stream one track in a test page; measure API behaviour | Spike report section A |
| 0.9 | **Data spike B (analysis):** analyse 50 permitted tracks with librosa; measure seconds per track; sanity-check tempo and key | Spike report section B + throughput estimate |
| 0.10 | **Data spike C (datasets):** download DEAM and MTG-Jamendo metadata; write manifests with checksums; check DEAM artist-field coverage, tag counts and Jamendo ID overlap | Manifests + spike report section C |
| 0.11 | **Terms re-verification** ([DATA_SOURCES.md](DATA_SOURCES.md) §9), including whether temporary analysis downloads are permitted | Updated DATA_SOURCES.md |
| 0.12 | **R1 kick-off:** DEAM exploratory analysis notebook + mean baseline + grouped split IDs frozen | `EXP-B1` started |

**M0 progress (2026-12-22)**

| # | Status | Notes |
|---|---|---|
| 0.1 | Done | Pre-commit runs Ruff and file-hygiene hooks; gitleaks runs in CI (it needs a Go toolchain as a local hook). |
| 0.2 | Written, not yet run | `postgres`, one-shot `migrate`, `api`, `web`. Mailpit moves to M2 (email), the scheduler to M1, MLflow to the first tracked R1 run. Docker is not installed on the development machine yet. |
| 0.3 | Done | `/version` returns version, git SHA and API version; model and algorithm versions come when they exist. |
| 0.4 | Done, with changes | Extensions, schemas, licences and `hybrid-1.0.0`. Genre/tag seeds move to M1 (from spike C's measured tag list) and `feature_sets.v1` to M3. Checked locally against PostgreSQL 16 + pgvector (round trip, seeds, trigger, `/readyz`); the full migration test runs in CI with PostgreSQL 17. |
| 0.5 | Done | Contrast, landmark and axe tests; 94 KB gzipped JS (budget 250 KB). |
| 0.6 | Done | Runs on GitHub Actions; green on `main` since 7b556fd. |
| 0.7 | Done | [docs/adr](docs/adr/README.md) |
| 0.8 | Done (2026-12-22) | 98% of 500 popular Jamendo tracks are usable, and playback works. The API is slow. See [SPIKE-M0.md](docs/experiments/SPIKE-M0.md). |
| 0.9 | Done (2026-12-22), except the by-ear check | Measured on DEAM audio: about 1.4 hours for 5,000 full tracks on 8 processes. |
| 0.10 | Done | DEAM: 1,802 songs, 100% artist coverage, Q2/Q4 under-represented. MTG-Jamendo: 55,609 tracks, 95/41/59 tags; it covers 38% of the popular Jamendo sample. |
| 0.11 | Done, waiting for an answer | All three sources checked. Jamendo's terms don't mention audio analysis; the product owner asked them on 2026-12-22 ([SPIKE-M0.md](docs/experiments/SPIKE-M0.md) section D). |
| 0.12 | Done | Split frozen, mean baseline and exploration in [EXP-B1.md](docs/experiments/EXP-B1.md). The exploration is a tested command (`mm-ml r1 explore`) instead of a notebook, so it can be rerun. |

**Exit criteria**

- `docker compose up` on a clean machine gives a healthy API and the web shell. CI is green.
- The spike report `docs/experiments/SPIKE-M0.md` reaches a **go / no-go / adjust** decision on: Jamendo as the primary source, the catalogue seed size, and analysis throughput (hours for the full seed).
- Open questions Q1–Q7 are answered or defaults are accepted.

**Product-owner actions in M0:** apply for a Jamendo developer client ID and accept its terms (PRD Q7); choose the repository host; confirm Q1–Q6.

**You will learn:** clean architecture set-up, migrations, structured logging, STFT and onset basics (spike B), and dataset hygiene.

### M1: Song reports, catalogue and playback vertical slice (≈3–5 weeks)

**Goal:** search any song → read its report; search Jamendo → play. Built in that order ([ADR-011](docs/adr/0011-song-reports-musicbrainz-jamendo.md)).

**M1a: song reports (needs no Jamendo client ID)**

- Coverage test: **done 2026-12-22** ([SPIKE-M1A](docs/experiments/SPIKE-M1A.md)). MusicBrainz knows all 51 test songs, but its live search is unreliable. AcousticBrainz covers 23, with moods we should not show.
- Update DATABASE_SCHEMA.md and API_SPECIFICATION.md for report songs and song mood ratings.
- Song search on a local copy of MusicBrainz's canonical metadata (**done 2026-12-30**: ranked by popularity and forgiving of misspellings, used by the API when `MM_SONG_INDEX` is set; results in [SPIKE-M1A](docs/experiments/SPIKE-M1A.md) section 6). The search bar suggests songs while typing. A MusicBrainz API adapter fills in details such as the year in the background: cache, one shared limiter of about 1 request per second, contact in the User-Agent from configuration.
- Report page: facts with sources, "not enough data yet", "Open in" links. Check each linked service's terms.
- Ratings need accounts, so the one-tap rating ships in M2.
- **Progress (2026-12-22):** the search and report endpoints and pages are written. Search lives on Discover and Home; reports are at `/songs/{mbid}`. The E2E check in the exit criteria was run by hand against a simulated MusicBrainz and is not in CI yet. **2026-12-23:** song pages can play the song in YouTube's own player ([ADR-012](docs/adr/0012-youtube-player-for-songs.md)).

**M1b: Jamendo catalogue and playback**

- `catalog` schema. `CatalogProvider` and `PlaybackProvider` adapters for Jamendo, plus a `local_file` adapter and a demo catalogue manifest.
- Ingestion pipeline: idempotent upserts, licence normalisation and rejection, the provider's download-permission flag, removal of all content from one provider, run reports, MTG-Jamendo tag enrichment by Jamendo ID.
- Search (FTS + trigram) and browse endpoints. Track, artist and album endpoints. `GET /tracks/{id}/playback`.
- Web: Discover (search and browse), track/artist/album pages, **persistent player + queue + attribution**, keyboard shortcuts, failure auto-advance.
- Scheduler container plus the daily source-availability job.
- **Progress (2026-12-23):** import, search, browse, track, artist and album pages, playback from Jamendo, the player with queue, credits and shortcuts, and failure auto-advance are written. A real import stored 491 tracks. The search → play check was run by hand in Chromium against a simulated Jamendo and is not in CI yet; search p95 has not been measured on real data. Left: MTG-Jamendo tags, the demo catalogue with `local_file` playback, the scheduler with the daily availability job.
- *Until M2 lands, catalogue endpoints run behind a local-only development flag. Production always requires auth.*

**Exit:** E2E search → report for a mainstream song, with no invented values and a working MusicBrainz-down state. E2E search → play on the seeded catalogue. Attribution contract tests pass. Search p95 under 300 ms. Forced source error auto-advances. axe passes on the player.

**You will learn:** adapter pattern, full-text search ranking, trigram similarity, HTML media APIs.

### M2: Accounts, consent, privacy foundation and play logging (≈2–3 weeks)

- `identity` schema. Register, login, refresh (rotation + reuse detection) and logout. `/me`, preferences, the consent ledger, rate limiting, security headers, audit events.
- Onboarding UI: consent screen (equal-weight choices), taste grid, taste submission.
- Privacy UI: consents, export (JSON v1), account deletion with grace period and purge job.
- **One-tap song mood rating** and listener summary on reports (FR-REP-03, FR-REP-04), included in export and deletion.
- `activity.plays`, listening sessions, history page with delete.
- Test harnesses: **IDOR generator**, **deletion-completeness**, **log scrubbing**.
- **Progress (2026-12-31):** register, login, refresh with reuse detection, logout, `GET /me`, the first audit events, and one-tap song mood ratings with the listener summary are written, API and web. Users can download their data (JSON v1) and delete their account with a 7-day grace period; tests check that both are complete. The welcome screen after sign-up asks for the three privacy choices, which can be changed in Settings; the check-ins of M4 use the first one, and insights and analytics do not exist yet. What a signed-in user plays is remembered, and the History page shows it with filters and delete. Still to do: preferences, the taste grid (needs mood data on tracks), listening sessions (with M5), and the optional Mood Field point on a rating. There is no password reset (P1).

**Exit:** auth E2E. Reuse-detection test. Deletion completeness passes. Export validates against its schema. A 3-person hallway test reaches first play in under 3 minutes.

**You will learn:** token rotation, Argon2id, consent modelling, data-lifecycle engineering.

### M3: Music intelligence pipeline (≈3 weeks; consumes R1)

- `intel` schema. `pipelines analyse` (librosa v1 features + heuristics + quality report).
- Emotion model v1 promoted from R1 with a **model card**. Batch windowed inference with uncertainty.
- `content_v1` embeddings + `matrix_builds`. Similar tracks (exact + HNSW).
- **Track Intelligence** page: features, Mood Field position, percentiles, explainers, provenance, confidence labels.
- Experiments EXP-A1/A2/A3/B7. Tempo and key benchmark (or the hand-annotated set).

**Exit:** ≥ 95% feature coverage. Benchmark results recorded. Model card linked from the UI. HNSW recall@10 measured. No feature claims parity with another service.

**You will learn:** MFCC, chroma, onset detection, beat tracking, LUFS, grouped CV, CCC, uncertainty calibration, TF-IDF and SVD.

### M4: Mood check-in, feedback, library and playlists (≈2–3 weeks)

- `wellbeing` schema. **Mood Field component** (pointer + keyboard + screen-reader announcements). Check-in flow with desired state. Daily log (P1).
- **Ephemeral mode.** Consent enforcement. Check-in history edit and delete. `DELETE /me/wellbeing`. Scheduled deletion on consent withdrawal.
- Feedback endpoints and UI: like, dislike, save, "not for me" with reasons. `track_ratings`.
- Library and playlists CRUD with reordering.
- **Progress (2026-12-31):** the Mood Field picker, the check-in page with goal, target, scales and encrypted note, past check-ins with correct and delete, `DELETE /me/wellbeing`, the consent gate, and deletion 30 days after a withdrawal are written, API and web. Without consent nothing leaves the page; using an unsaved mood for one recommendation comes with recommendations (M5). Likes, "not for me", saved tracks and playlists with sorting are written too, for catalogue tracks and for songs with a report. A playlist plays its songs in YouTube's player on the playlist page. Still to do: reasons for "not for me" (with recommendations), generated playlists (M5), the daily log (P1), the usability test, a test with a real screen reader, and a professional review of the support page.

**Exit:** median check-in ≤ 15 seconds (usability test). Consent-gate tests (granted, denied, withdrawn). Log-scrub tests on wellbeing payloads. Playlist reorder tests.

### M5: Recommender v1, explanations and offline evaluation (≈3–4 weeks)

- `moodmusic_core`: mood fit (uncertainty-aware), taste (profiles + cold-start blend), similarity, goal context, novelty, penalty, filters, MMR, explanations. Property tests and a latency benchmark.
- Taste-profile incremental updates plus a nightly decay job. Context assembly. `POST /recommendations` + logging. Explanation endpoint.
- **For You** page with "Why this?" chips and a detail view. Save as playlist. Seeded radio (P1). Exploration slots (P1, behind a flag).
- **Offline evaluation harness** (protocol A) with random, popularity, mood-only and content-only baselines. EXP-C1, C2, D1.

**Exit:** FR-REC acceptance criteria met (mood-fit beats baselines with CI excluding 0; ILD ≥ 0.8 × random; p95 under 600 ms). 100% explanation-trace property test.

**You will learn:** cosine similarity, KNN (exact vs HNSW), Gaussian kernels under uncertainty, MMR, ranking metrics, bootstrap CIs.

### M6: Insights and analytics (≈2 weeks)

- `moodmusic_core.insights`: summary, mood trends, listening summary, sufficiency states. Template library + banned-term lint.
- **Insights** page with accessible charts (data-table alternatives, summaries). Overlay (P1).
- Admin dashboard (P1): catalogue health, model versions, recommendation metrics with n and CIs, k ≥ 5.
- EXP-E1 simulation groundwork (false-positive rate of a future pattern display rule).

**Exit:** consent 403 tests. Sufficiency-state tests. Template lint in CI. Chart accessibility check.

**You will learn:** rolling statistics, the pitfalls of observational data (regression to the mean), simulation-based validation.

### M7: Hardening and private-beta launch (≈2–3 weeks)

- Security review checklist, OWASP ZAP baseline, ASVS L2 auth/session review.
- Performance tests (NFR-PERF), accessibility audit (axe + manual NVDA/VoiceOver), mobile responsiveness pass.
- Privacy notice, DPIA draft, support-resources page, "About the music" (licensing) page.
- Choose hosting. CD pipeline. Backups + **restore drill**. Monitoring and alerts. Staging environment with demo data.
- Seed the beta catalogue. Invite testers. Set up a feedback channel. Update README and runbooks.

**Exit = MVP done** (PRD §9.3).

---

## 4. Research tracks (parallel; never block the MVP)

| Track | Content | Starts | Feeds |
|---|---|---|---|
| **R1** | MER baselines on DEAM: mean, Ridge (from the closed form, verified against sklearn), SVR, RF, GBM, MLP; nested grouped CV; EXP-B1–B3 | M0 | M3 production model |
| **R2** | PyTorch CNN on log-mel spectrograms; augmentation; CCC loss; EXP-B4 | After M3 | Possible model upgrade (promotion rule) |
| **R3** | Pretrained embeddings (licence-checked) + Ridge; cross-dataset generalisation; EXP-B5/B6 | After R2 or in parallel | Possible model upgrade; confidence labels |
| **R4** | CF/MF learning lab on a ListenBrainz sample: item-CF, **ALS from scratch**, **BPR from scratch**, compared with a library and popularity; EXP-D2/D3 | During M5–M7 | M8 design |
| **R5** | Learning-to-rank (LightGBM LambdaRank) and off-policy evaluation on **beta logs**; EXP-D4 | After about 8 weeks of beta data | Algorithm v2 decision |

---

## 5. V2 milestones (outline; detailed after the beta)

| Milestone | Scope | Entry condition |
|---|---|---|
| **M8: CF hybrid** | Item-CF / ALS component behind a flag; activation thresholds; team-draft interleaving to compare v1 and v2 | R4 done; data thresholds met (RECOMMENDATION_ENGINE §10.1) |
| **M9: AI companion** | Tool loop, grounding validation, consent gating, eval suite, cost caps, SSE UI | Product owner chooses provider and budget (PRD Q6); eval set built first |
| **M10: Listening arcs** | Waypoint DP, arc visualisation, "experimental" framing; EXP-G1/G2 | M5 stable |
| **M11: Pattern insights** | Statistical patterns with display rule from EXP-E1/E2; external review of wording | Simulation results meet the FPR target; expert review |
| **M12: Platform extras** | Password reset and email verification (if not done), MFA, OAuth, PWA, optional external-library linking (if terms allow), additional providers via adapters | Prioritised from beta feedback |

---

## 6. Critical path and risks to the schedule

- **Critical path:** M0 → M1 → (M2 ∥ M3) → M4 → M5 → M7. R1 must finish its baseline before M3 needs a model; a fallback is to ship M3 with the Ridge baseline, for **arousal only**: no EXP-B1 model predicts valence on full songs yet ([EXP-B1](docs/experiments/EXP-B1.md) §7).
- **Biggest schedule risks:**
  - Jamendo access or terms (mitigated by the M0 spike and the local demo catalogue)
  - audio-analysis throughput (mitigated by parallelism and a smaller seed)
  - auth and privacy taking longer than expected (well-specified here and test-driven)
  - scope creep from V2 ideas (the backlog is enforced by milestone exit criteria)
- **Buffer:** each estimate range includes about 20% contingency. If M5 slips by more than 2 weeks, cut P1 items (exploration, seeded radio, overlay, admin dashboard) to v1.1 rather than delaying the beta.

---

## 7. Proposed first milestone: summary for approval

**M0, "Foundations + data feasibility spike", about 2 focused weeks.**

1. A runnable, CI-tested skeleton (API, web shell, database with migrations, design tokens, logging, error handling) that follows the architecture.
2. Evidence on the riskiest assumptions: can we ingest, legally play and analyse a Jamendo-based catalogue at the needed scale, and are DEAM and MTG-Jamendo usable as planned?
3. The R1 emotion-model baseline started.

**Output:** a go / no-go / adjust spike report, before any feature work. **No product features are built in M0.** This is deliberate, so that the expensive parts of the MVP rest on verified foundations.
