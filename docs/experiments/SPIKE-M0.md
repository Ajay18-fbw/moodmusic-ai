# SPIKE-M0: Data feasibility report

- **Status:** Not started. Results are filled in only from real runs. Nothing below is a result yet.
- **Owner:** product owner + developer
- **Roadmap items:** [DEVELOPMENT_ROADMAP.md](../../DEVELOPMENT_ROADMAP.md) M0 items 0.8–0.12
- **Decision needed:** go / no-go / adjust on (1) Jamendo as the primary source, (2) catalogue seed size, (3) analysis throughput.

> **Data labels.** Every number in this report must say where it came from: **real** (Jamendo API, DEAM, MTG-Jamendo), or **synthetic** (unit-test fixtures). The code has only been exercised on synthetic data so far.

## Prerequisites (product-owner actions)

| Item | Who | Status |
|---|---|---|
| Jamendo developer account and client ID; accept the API terms | Product owner (account creation and terms are yours to accept) | ☐ |
| Put the client ID in `.env` as `MM_JAMENDO_CLIENT_ID=...` (never commit `.env`) | Product owner | ☐ |
| Approve downloading DEAM annotations + metadata (and later audio) from the official page | Product owner | ☐ |
| Approve downloading the MTG-Jamendo metadata TSVs from the official GitHub repository | Product owner | ☐ |
| Choose ~50 tracks we may analyse (CC-licensed demo files, or research audio under its terms) | Product owner + developer | ☐ |

## A. Catalogue (Jamendo), item 0.8

**Run:**

```powershell
py -m uv run --env-file .env mm-ml spike catalogue --total 500
```

This writes `data/spikes/jamendo/` (git-ignored): `tracks.json` (raw metadata, delete after the spike), `summary.json` and `playback_check.html`. It sends 3 requests of up to 200 tracks, one per second. To re-assess offline: `mm-ml spike assess`.

| Question | Result | Source |
|---|---|---|
| Share of tracks passing ingestion rules (licence + attribution + source page + stream URL) | _pending_ | real |
| Licence distribution; licences not yet seeded (e.g. 2.0/2.5 versions) | _pending_ | real |
| Share allowing commercial use (no NC) | _pending_ | real |
| Genre-tag coverage; vocal/instrumental field coverage | _pending_ | real |
| API latency p50/p95; any errors or limits hit | _pending_ | real |
| One track streams in `playback_check.html` with attribution shown (manual) | _pending_ | real |

## B. Analysis throughput, item 0.9

**Run** (local files only; analysis is temporary and features only are kept):

```powershell
py -m uv run mm-ml spike analyse path\to\permitted-audio --limit 50 --catalogue-size 5000
```

| Question | Result | Source |
|---|---|---|
| Seconds per track (mean / p95), single process | _pending_ | real |
| Projected hours for the seed catalogue | _pending_ | real |
| Tempo sanity: spot-check 10 tracks by ear or tap tempo; octave errors seen? | _pending_ | real |
| Key sanity: spot-check 10 tracks; relative major/minor confusions? | _pending_ | real |
| Decode failures (format, length) | _pending_ | real |

Already verified on **synthetic** audio only (unit tests): a 12 s C major triad with a click every 0.5 s gives 120 BPM ± 4% and "C major"; all 24 rotated Krumhansl–Kessler profiles are recognised.

## C. Research datasets, item 0.10

**Run** after the approved downloads, checksum pinning and extraction:

```powershell
py -m uv run mm-ml manifest hash data/manifests/deam.yaml --write
py -m uv run mm-ml manifest verify data/manifests/deam.yaml
py -m uv run mm-ml spike datasets --deam-dir data/interim/deam --mtg-dir data/raw/mtg-jamendo --jamendo-raw data/spikes/jamendo/tracks.json
```

| Question | Result | Source |
|---|---|---|
| DEAM songs annotated; label ranges after rescaling | _pending_ | real |
| **DEAM artist-field coverage** (overall and per subset year) | _pending_ | real |
| If coverage is incomplete: fallback grouping chosen (ML_STRATEGY §5.3 step 4) | _pending_ | decision |
| Quadrant balance; ambiguous items (\|v′\| or \|a′\| < 0.1) | _pending_ | real |
| MTG-Jamendo tag counts per category (verify the 56 vs 59 mood/theme discrepancy) | _pending_ | real |
| Overlap of MTG-Jamendo IDs with the spike-A catalogue sample | _pending_ | real |

## D. Terms re-verification, item 0.11

| Source | Checked on | Finding | Changes to DATA_SOURCES.md |
|---|---|---|---|
| Jamendo API terms (incl. temporary download for analysis) | _pending_ | | |
| DEAM manual licence section (official PDF) | _pending_ | | |
| MTG-Jamendo README licence + tag counts | _pending_ | | |

## E. R1 kick-off, item 0.12

```powershell
py -m uv run mm-ml r1 split --deam-dir data/interim/deam
py -m uv run mm-ml r1 baseline-mean --deam-dir data/interim/deam
```

- The test split is written to `data/splits/deam/` and **committed once**. It is then frozen: the command refuses to overwrite it.
- The split uses `StratifiedGroupKFold` (artist groups, quadrant strata), with k = round(1/0.15) = 7, so the test fraction is about 14.3%, not exactly 15%.
- The mean baseline's CCC is 0 by construction. Its RMSE/MAE are the numbers every model must beat (EXP-B1).

| Result | Valence | Arousal | Source |
|---|---|---|---|
| Mean baseline RMSE (5-fold grouped CV on the dev set) | _pending_ | _pending_ | real |
| Mean baseline MAE | _pending_ | _pending_ | real |

## Decision

| Question | Go / No-go / Adjust | Rationale |
|---|---|---|
| Jamendo as the primary catalogue and playback source | _pending_ | |
| Catalogue seed size | _pending_ | |
| Analysis throughput acceptable (hours for the seed) | _pending_ | |
| DEAM grouping strategy | _pending_ | |
