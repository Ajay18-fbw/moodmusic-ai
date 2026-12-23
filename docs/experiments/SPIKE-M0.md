# SPIKE-M0: Data feasibility report

- **Status:** Done (2026-12-22), apart from two open points: the by-ear checks in B, and Jamendo's answer on audio analysis (asked on 2026-12-22). Results come only from real runs.
- **Owner:** product owner + developer
- **Roadmap items:** [DEVELOPMENT_ROADMAP.md](../../DEVELOPMENT_ROADMAP.md) M0 items 0.8–0.12
- **Decision needed:** go / no-go / adjust on (1) Jamendo as the primary source, (2) catalogue seed size, (3) analysis throughput.

> **Data labels.** Every number in this report must say where it came from: **real** (Jamendo API, DEAM, MTG-Jamendo), or **synthetic** (unit-test fixtures).

## Prerequisites (product-owner actions)

| Item | Who | Status |
|---|---|---|
| Jamendo developer account and client ID; accept the API terms | Product owner (account creation and terms are yours to accept) | ☐ |
| Put the client ID in `.env` as `MM_JAMENDO_CLIENT_ID=...` (never commit `.env`) | Product owner | ☐ |
| Approve downloading DEAM annotations + metadata + audio from the official page | Product owner | ☑ annotations, metadata, manual (2026-12-21); audio (2026-12-22) |
| Approve downloading the MTG-Jamendo metadata TSVs from the official GitHub repository | Product owner | ☑ (2026-12-21) |
| Choose ~50 tracks we may analyse (CC-licensed demo files, or research audio under its terms) | Product owner + developer | ☑ 50 of DEAM's 58 full-length songs |

## A. Catalogue (Jamendo), item 0.8

**Run:**

```powershell
py -m uv run --env-file .env mm-ml spike catalogue --total 500
```

This writes `data/spikes/jamendo/` (git-ignored): `tracks.json` (raw metadata, delete after the spike), `summary.json` and `playback_check.html`. It sends 3 requests of up to 200 tracks, one per second. To re-assess offline: `mm-ml spike assess`.

| Question | Result | Source |
|---|---|---|
| Share of tracks passing ingestion rules (licence + attribution + source page + stream URL) | **491 of 500 (98.2%)**. All 9 rejected tracks use the Free Art License, a real open licence that our parser does not know yet. | real |
| Licence distribution; licences not yet seeded (e.g. 2.0/2.5 versions) | BY-NC-ND 189, BY-NC-SA 133, BY-SA 86, BY 45, BY-ND 21, BY-NC 17. **66 tracks use version 2.0 or 2.5 licences (10 codes) that migration 0001 does not seed.** | real |
| Share allowing commercial use (no NC) | 30.4% of all 500 | real |
| Genre-tag coverage; vocal/instrumental field coverage | Genre tags 88.2%. Vocal 412, instrumental 86, unknown 2. | real |
| API latency; any errors or limits hit | 3 requests, all successful, but slow: median 1.5 s, and **the slowest took over a minute**. Too few requests for percentiles. | real |
| Tracks stream in `playback_check.html` (manual) | Yes: the product owner played 3 tracks without problems | manual |

**Done 2026-12-22** on Jamendo's 500 most popular tracks, run twice with the same result. Popular tracks are not a random sample of the catalogue.

**For M1b:** seed the 2.0 and 2.5 licence versions, and decide whether to add the Free Art License.

## B. Analysis throughput, item 0.9

**Done 2026-12-22** on 50 full-length DEAM songs (IDs 2001–2050, about 4 minutes each), because the catalogue will hold full tracks, not 45-second excerpts. Laptop CPU with 18 threads.

```powershell
py -m uv run mm-ml spike analyse <data-root>\interim\spike-b-full-songs --limit 50 --catalogue-size 5000
py -m uv run mm-ml r1 features <data-root>\interim\deam\MEMD_audio --workers 8
```

| Question | Result | Source |
|---|---|---|
| Seconds per track (mean / median / p95), single process: tempo, key and loudness | **3.4 / 3.3 / 6.2** | real |
| Projected hours for 5,000 tracks, single process | **4.7** (the ML_STRATEGY estimate was 1–3) | real |
| The full 136-feature set, 8 processes | All 1,802 DEAM files (about 26 hours of audio) in 6.3 minutes | real |
| Projected hours for 5,000 tracks, full feature set, 8 processes | **about 1.4** (the row above, scaled by audio length) | projection |
| Decode failures | **0 of 1,802** MP3 files | real |
| Tempo range | 86–172 BPM. Whether any are octave errors has not been checked. | real |
| Tempo and key sanity by ear, 10 tracks | _pending: needs a listener_ | |

The projections cover analysis only. Fetching the audio takes extra time, which depends on the provider.

Verified on **synthetic** audio (unit tests): click tracks at 90 and 120 BPM are measured within 4%, major and minor triads are told apart, halving the amplitude lowers loudness by 6.02 dB, and all 24 rotated Krumhansl–Kessler profiles are recognised.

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
| Artists | 948 distinct credits, which form **904 artist groups** once collaborations and spelling variants are linked; median 1 song per group, at most 23 (top 5: Jason Shaw 23, Jahzzar 20, Kevin MacLeod 19, Jared C. Balogh 19, The Agrarians 17) |
| Near-duplicate artists | Collaborations, "&" vs "and", and titles glued onto the artist name ("Kevin MacLeod-Night On The Docks"). **Resolved 2026-12-22:** credits that share a contributor form one group ([EXP-B1](EXP-B1.md) §1). |
| Label spread after rescaling to [−1, 1] | valence mean −0.024, std 0.294, range [−0.85, 0.85]; arousal mean −0.047, std 0.321, range [−0.85, 0.775] |
| Annotator disagreement | Mean per-song annotator std: valence 0.376, arousal 0.366, larger than the spread between songs. **Corrected 2026-12-22:** this describes single raters. The labels average about 10 raters and are fairly reliable (0.80 valence, 0.84 arousal), so label noise caps CCC at about 0.89 / 0.92, not at a modest level ([EXP-B1](EXP-B1.md) §4). |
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
| Overlap with the spike A catalogue sample | **191 of 500 (38.2%)** of Jamendo's most popular tracks are in MTG-Jamendo |
| Download gotcha | Upstream `data/autotagging.tsv` is a symlink; a raw download is a 31-byte text file. The manifest points at the real file. |

## D. Terms re-verification, item 0.11

| Source | Checked on | Finding | Changes to DATA_SOURCES.md |
|---|---|---|---|
| Jamendo API terms (last modified 17 September 2013) and v3.0 developer docs | 2026-12-22 | Unchanged: free for non-commercial use, with attribution and a link back per track. Clauses our docs had missed: the app must not replicate Jamendo's overall experience or look; changes to content must show up promptly; one client ID per application, not shared; on termination, all Jamendo content is removed. Docs: contact Jamendo above 500,000 hits (no period given); 200 results per request; since 2021 each track has an `audiodownload_allowed` flag. **The terms do not mention audio analysis.** | §3 and §9 updated |
| DEAM manual (official PDF, dated 26 April 2018), §3 "Terms of Use" | 2026-12-21 | Confirmed: Creative Commons **BY-NC** "for non-profit work"; provided as is; cite the PLOS ONE paper. The manual's citation is the "under review" version; the published paper is Aljanaki, Yang & Soleymani (2017), PLOS ONE 12(3): e0173392. | Licence now verified from the official PDF, not a mirror |
| MTG-Jamendo README, "License" | 2026-12-21 | Confirmed: code Apache-2.0; metadata **CC BY-NC-SA 4.0**; audio per-track CC; "solely for non-commercial research and academic use"; other use needs written authorisation from Jamendo S.A. | Tag counts resolved (see C) |

**Open question for Jamendo (sent by the product owner on 2026-12-22, to api@jamendo.com; no answer yet):**

> We are building a non-commercial music-discovery app on the Jamendo API. For tracks where `audiodownload_allowed` is true, may we download the audio temporarily, compute descriptors such as tempo and loudness, delete the audio straight away, and store only the descriptors?

**Until they answer:** no Jamendo audio is analysed. Spike B and R1 can use DEAM audio, whose licence covers non-commercial use.

## E. R1 kick-off, item 0.12

**Done 2026-12-22.** Full report: [EXP-B1](EXP-B1.md).

| Result (real) | Valence | Arousal |
|---|---|---|
| Mean baseline RMSE (grouped 5-fold × 3 on the dev set) | 0.291 | 0.321 |
| Mean baseline MAE | 0.240 | 0.270 |
| Noise ceiling for CCC | 0.89 | 0.92 |
| CCC from recognising the artist only, random folds | 0.41 | 0.46 |

The test split (258 of 1,802 songs, 129 artist groups) is frozen in `data/splits/deam/`.

## Decision

| Question | Go / No-go / Adjust | Rationale |
|---|---|---|
| Jamendo as the primary catalogue and playback source | **Go** | 98% of popular tracks are usable and playback works. Two limits: the API is slow, so users must never wait on it (serve from our own database), and none of the 500 tracks lists Hindi or Punjabi as its language. |
| Catalogue seed size | **2,000 to 5,000** (PRD range) | 5,000 tracks need 25 API requests and about 1.4 hours of analysis, once Jamendo allows analysis |
| Analysis throughput acceptable (hours for the seed) | **Go** | About 1.4 hours for 5,000 tracks on 8 processes; run it as an offline batch |
| DEAM grouping strategy | **Go** | Group by linked artist credits: 904 groups, 100% coverage, no artist on both sides |
