# SPIKE-M0: Data feasibility report

- **Status:** In progress. Section C has real results and section D is partly done (2026-12-21). Sections A, B and E are not run yet. Results come only from real runs.
- **Owner:** product owner + developer
- **Roadmap items:** [DEVELOPMENT_ROADMAP.md](../../DEVELOPMENT_ROADMAP.md) M0 items 0.8–0.12
- **Decision needed:** go / no-go / adjust on (1) Jamendo as the primary source, (2) catalogue seed size, (3) analysis throughput.

> **Data labels.** Every number in this report must say where it came from: **real** (Jamendo API, DEAM, MTG-Jamendo), or **synthetic** (unit-test fixtures).

## Prerequisites (product-owner actions)

| Item | Who | Status |
|---|---|---|
| Jamendo developer account and client ID; accept the API terms | Product owner (account creation and terms are yours to accept) | ☐ |
| Put the client ID in `.env` as `MM_JAMENDO_CLIENT_ID=...` (never commit `.env`) | Product owner | ☐ |
| Approve downloading DEAM annotations + metadata (and later audio) from the official page | Product owner | ☑ annotations, metadata, manual (2026-12-21); audio not yet |
| Approve downloading the MTG-Jamendo metadata TSVs from the official GitHub repository | Product owner | ☑ (2026-12-21) |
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

**Done 2026-12-21** with the approved files (DEAM annotations, metadata and manual; four MTG-Jamendo metadata TSVs; about 22 MB). Checksums are pinned in `data/manifests/`. The DEAM zips were extracted into `data/interim/deam/` by a path-checking unzip (no entry may escape the folder).

```powershell
py -m uv run mm-ml manifest hash data/manifests/deam.yaml --write   # pins in place, keeps comments
py -m uv run mm-ml manifest verify data/manifests/mtg_jamendo.yaml
py -m uv run mm-ml spike datasets --deam-dir data/interim/deam --mtg-dir data/raw/mtg-jamendo
```

**DEAM** (all real)

| Question | Result |
|---|---|
| Songs with static annotations | **1,802** (1,744 in `…songs_1_2000.csv` + 58 in `…songs_2000_2058.csv`) |
| Songs with metadata | 1,802: 744 in `metadata_2013.csv` (ids 2–1000), 1,000 in `metadata_2014.csv` (1001–2000), 58 in `metadata_2015.csv` (2001–2058). The manual names the first file's songs the "2014 development set". |
| **Artist-field coverage** | **100%** in every file. Artist-grouped splitting (ML_STRATEGY §5.6) works as designed; no fallback grouping is needed. |
| Artists | 948 distinct names after case/whitespace normalisation; median 1 song per artist, at most 23 (top 5: Jason Shaw 23, Jahzzar 20, Jared C. Balogh 19, Kevin MacLeod 17, The Agrarians 17) |
| Near-duplicate artists | About 10 groups the normaliser misses: collaborations ("Assif Tsahar" vs "Assif Tsahar & Tatsuya Nakatani"), "&" vs "and" ("The Dove & The Wolf" / "and"), and broken accents ("Circus Marcus-Aux puces n°1/2/6"). **Recommendation:** group by lead artist (merge "X & Y", "X and the Z", "&amp;") before freezing the test split. |
| Label spread after rescaling to [−1, 1] | valence mean −0.024, std 0.294, range [−0.85, 0.85]; arousal mean −0.047, std 0.321, range [−0.85, 0.775] |
| Annotator disagreement | mean per-song annotator std: valence 0.376, arousal 0.366. This is **larger than the spread between songs**, so the labels are noisy. EXP-B2 (weighting by agreement) is well motivated, and CCC expectations must stay modest. |
| Quadrant balance | Q1 (+V+A) 647 (35.9%), Q2 (−V+A) 229 (12.7%), Q3 (−V−A) 686 (38.1%), Q4 (+V−A) 240 (13.3%). Tense and calm music is under-represented, which matters for "relax" and "wind down" goals. |
| Ambiguous items (\|v′\| or \|a′\| < 0.1) | 611 (33.9%), to be evaluated separately as planned |
| Loader fixes found by real data | `metadata_2014.csv` rows carry unquoted, variable-length last.fm tag lists, so rows are wider than the header. The loader now reads against the header width; a regression test covers it. |

**MTG-Jamendo** (all real; files from the repository's `master` branch)

| Question | Result |
|---|---|
| Tracks in `autotagging.tsv` (`raw_30s_cleantags_50artists.tsv`) | **55,609** tracks by 3,565 artists |
| Tags per category (full file) | genre **95**, instrument **41**, mood/theme **59**, 195 in total; this matches the README |
| The 87/40/56 discrepancy | **Resolved:** those counts (on 55,525 tracks) apply only to the official train/test splits, where a few tags are dropped. Use the full file's 95/41/59 for enrichment. |
| Category files | genre 55,215 tracks; instrument 25,135; mood/theme 18,486 (59 tags, 119–1,657 tracks per tag) |
| Most common mood/theme tags | happy, film, energetic, relaxing, emotional, melodic, dark, epic, dream, love |
| Overlap with the spike A catalogue sample | _pending spike A (needs the Jamendo client ID)_ |
| Download gotcha | Upstream `data/autotagging.tsv` is a symlink; a raw download is a 31-byte text file. The manifest points at the real file. |

## D. Terms re-verification, item 0.11

| Source | Checked on | Finding | Changes to DATA_SOURCES.md |
|---|---|---|---|
| Jamendo API terms (incl. temporary download for analysis) | _pending_ | | |
| DEAM manual (official PDF, dated 26 April 2018), §3 "Terms of Use" | 2026-12-21 | Confirmed: Creative Commons **BY-NC** "for non-profit work"; provided as is; cite the PLOS ONE paper. The manual's citation is the "under review" version; the published paper is Aljanaki, Yang & Soleymani (2017), PLOS ONE 12(3): e0173392. | Licence now verified from the official PDF, not a mirror |
| MTG-Jamendo README, "License" | 2026-12-21 | Confirmed: code Apache-2.0; metadata **CC BY-NC-SA 4.0**; audio per-track CC; "solely for non-commercial research and academic use"; other use needs written authorisation from Jamendo S.A. | Tag counts resolved (see C) |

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
