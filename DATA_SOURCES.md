# MoodMusic AI: Music Data Sources, APIs and Licensing Assessment

Version 0.1 · **Last verified: 2026-12-20** · Companion to [PRD.md](PRD.md) §3 and [TECH_STACK.md](TECH_STACK.md)

> **Important:** provider terms change, sometimes several times a year (Spotify changed developer access in Nov 2024, Apr 2025, Feb 2026 and Jul 2026). This is an engineering assessment from public documentation, **not legal advice**. Re-verify every source in M0 and before any public launch, and get legal review before any commercial use. Where sources disagreed or I could not confirm a detail, this document says so.

This document is additional to the ten requested. Licensing is the project's highest-impact risk (PRD R1), and many documents depend on these findings, so they are kept in one place where they can be updated.

---

## 1. Summary

| Source | What it gives us | Licence / terms (summary) | Playback rights? | Commercial use | Rate limits | Role in MoodMusic |
|---|---|---|---|---|---|---|
| **Jamendo API** | CC-licensed catalogue metadata, stream URLs, per-track licence info | Free for **non-commercial** use. Commercial use needs a quote from Jamendo. Attribution + link back required. No caching designed for offline access. | Yes, streaming via the API within its terms | Paid licence required | Not published; Jamendo may impose limits | **MVP primary catalogue and playback** |
| **Local demo files** | ~50 CC0/CC-BY tracks with a manifest | Per-track CC | Yes (CC permits copying with attribution) | Per licence | n/a | **MVP** offline and dev fallback |
| **MTG-Jamendo dataset** | 55k+ full tracks (audio) + genre, instrument and mood/theme tags | Metadata CC BY-NC-SA 4.0. Audio per-track CC. **Non-commercial research and academic use only.** | No (research dataset) | Needs written authorisation from Jamendo S.A. | n/a (download) | **MVP** tag enrichment by Jamendo ID; **research** experiments |
| **DEAM** | 1,802 songs/excerpts with valence/arousal ratings | Dataset **CC BY-NC** (per manual). Audio per-track CC. Citation required. | No | Not permitted under BY-NC | n/a | **MVP/Research** emotion-model training |
| **MusicBrainz API** | Canonical artist, recording and release metadata, MBIDs | Core data **CC0**. Supplementary data (annotations, genres, ratings, tags) **CC BY-NC-SA**. | No | Core data yes; supplementary no | **~1 request/second per IP**; descriptive User-Agent required | **MVP (P0)** song search and identity for song reports; P1 enrichment |
| **Last.fm API** | Tags, similar artists and tracks, scrobbles | Non-commercial by default; commercial agreement required | No | Agreement required | No published number; "several calls per second" continuously risks suspension | **V2** optional tag enrichment |
| **Spotify Web API** | Metadata, a user's own library and playlists (within limits) | Developer Terms + Policy. **ML training on Spotify content prohibited.** Analysis of Spotify content restricted. | Only via the Web Playback SDK (Premium, written approval for commercial use) or official embeds | Restricted | Dev Mode: owner needs Premium, **5 users per app**; extended quota for organisations only | **Not in MVP.** V2 optional "link your library" import at most |
| **AcousticBrainz dumps** | Pre-computed audio features for ~29.5M submissions (to 2022) | **CC0** | No | Yes (CC0) | n/a (frozen dumps) | **Research only**: MetaBrainz no longer stands behind its accuracy |
| **ListenBrainz dumps** | Public listening histories | **CC0** | No | Yes (CC0) | n/a (dumps) | **Research** offline CF/MF experiments |
| **FMA dataset** | 106,574 tracks, metadata, audio | Metadata CC BY 4.0. Audio per-artist licence. Intended for research. | No | Per track | n/a | Optional research / feature benchmarking |
| **PMEmo** | 794 chorus excerpts with V/A + EDA | **No licence found** | No | Unknown | n/a | **Do not use** until terms are confirmed |
| **Essentia models** | Pretrained audio classifiers and embeddings | CC BY-NC-SA 4.0 on the models page (another page says BY-NC-ND, which conflicts). Commercial licence on request. | n/a | No (without a licence) | n/a | **Research comparison only** |

---

## 2. Spotify Web API: detailed findings

### 2.1 Timeline of restrictions

| Date | Change | Source |
|---|---|---|
| 2024-11-27 | For new apps and those without extended access: **Audio Features, Audio Analysis, Recommendations, Related Artists and Featured Playlists deprecated**. Existing extended-mode apps were unaffected. | Spotify developer blog, "Introducing some changes to our Web API" |
| 2025-04-15 (effective 2025-05-15) | Extended access is reserved for "established, scalable and impactful" use cases. Community posts and Spotify staff replies say **only organisations (not individuals)** can apply. Previously quoted criteria included a registered business, a launched service and **≥ 250,000 MAU**. | Spotify blog "Updating the Criteria for Web API Extended Access" + community forum |
| 2026-02-06 (new apps 2026-02-11; existing apps 2026-03-09) | Development Mode **requires the app owner to have Spotify Premium**, with **up to 5 authorised users per Client ID**. Endpoints removed include batch "Get Several" lookups, artist top tracks, available markets, new releases and browse categories. Search max `limit` drops from 50 to 10. Popularity, followers and available-markets fields removed. Playlist `tracks` renamed `items`. | Spotify blog "Update on Developer Access and Platform Security"; Feb 2026 migration guide/changelog; TechCrunch |
| 2026-07-23 | Client ID limit raised from **1 to 25 per developer account**. Quota counted per developer account across all its Development Mode apps. A 429 with `"reason": "QUOTA_EXCEEDED"` distinguishes quota from rate limiting. | Spotify blog "Web API quota updates for Development Mode" |

### 2.2 Policy constraints relevant to us

- **Developer Policy** (version effective 15 May 2025): do not use the Spotify Platform or Spotify Content to *train* an ML or AI model or *ingest* it into one. Do not *analyse* Spotify Content for any purpose such as benchmarking or building user profiles. A later version (listed as effective 7 January 2027) keeps the ban and adds anti-scraping language. **Check which version is current at the time of any integration.**
- **Web Playback SDK:** needs Spotify Premium (mobile-only tiers excluded), and "must not be used in commercial projects without Spotify's prior written approval".
- **Embeds / iFrame API:** governed by the Developer Terms. The pages I read state no Premium requirement for embeds, but this was not fully verified.

### 2.3 Decision

Spotify is **excluded from the MVP**. A possible V2 adapter would let a user link their own account to import *their own* saved tracks and playlists, to match against our catalogue and offer outbound links. It would:

- stay within Development Mode limits (5 users) unless the product becomes an eligible organisation,
- never store Spotify data beyond what the feature needs,
- never feed Spotify data into ML training, analytics or feature computation.

---

## 3. Jamendo

- **API terms** (page "last modified on September 17, 2013", still the live page):
  - "The API may be used freely for non-commercial uses." Other uses, including commercial, require a quote from Jamendo's licensing team.
  - **Attribution (§4.1):** credit the artist as creator and Jamendo as provider, and **link each item back to its Jamendo page**.
  - **Caching:** apps "must not be specifically designed to cache the content nor offering an offline access to the content". Caching is allowed only "to the extent reasonably necessary for the operation of the Application".
  - One account per person or entity, and one client ID per application. The ID is personal and must not be shared. Jamendo reserves the right to impose request limits. Luxembourg law governs.
  - **No look-alike (§3.3):** the app must not replicate Jamendo's overall experience, or look confusingly similar to it. Our mood-first design differs; keep it that way when building Discover (M1).
  - **Freshness (§3.3):** changes to content must appear as soon as reasonably possible. The daily availability job (M1) covers this.
  - **Privacy (§3.1) and branding (§4.2):** a transparent privacy policy is required, and "Jamendo" must not appear in our name or logo or suggest endorsement.
  - **Termination (§7):** Jamendo may end access at its discretion, and all its content must then be removed. The catalogue command `remove --provider jamendo --yes` does this (M1b).
- **Per-track licences:** every track carries its own Creative Commons licence, returned by the API. Some permit commercial use and some do not.
- **Licences found (2026-12-22):** in a check of 500 popular tracks, 66 used Creative Commons versions we had not seeded. Versions 1.0, 2.0 and 2.5 are now accepted. The same check rejected 9 tracks under the **Free Art License**, which stays rejected until the product owner decides.
- **First real import (2026-12-23, product owner's client ID, metadata only):** of the 500 most popular tracks, 491 were stored and 9 rejected, all under the Free Art License. That gave 213 artists and 270 albums. 152 tracks allow commercial use and 339 do not.
- **Response time:** Jamendo can take over a minute to answer a page of the import. Looking up one track took 0.5 to 1.3 seconds (5 calls, 2026-12-23). The app therefore reads metadata from its own database, and only the import job calls Jamendo for it. Playback asks Jamendo for one stream address when a track is about to play.
- **Rate limits:** the v3.0 docs ask apps that exceed, or expect to exceed, **500,000 hits** to contact Jamendo; they give no time period. A request returns at most 200 results. (A third-party claim of 35,000 requests a month has no official source.) Design for low request volume: batch ingestion, cache metadata as the operation reasonably needs, and fetch stream URLs just in time.
- **Implications for our design:**
  - an attribution component on every track view and in the player (FR-CAT-04)
  - `source_page_url` stored and displayed
  - no offline or download features (FR-PLY-08)
  - audio fetched for analysis is temporary and deleted after feature extraction ([SYSTEM_ARCHITECTURE.md](SYSTEM_ARCHITECTURE.md) §5)
  - **Open item (checked 2026-12-22):** the API terms do not mention audio analysis, so this is not settled. Rule until Jamendo answers: **no Jamendo audio is analysed**. If they agree, analyse only tracks whose `audiodownload_allowed` is true (artists can opt out of downloads since 2021). The question to send is in [SPIKE-M0](docs/experiments/SPIKE-M0.md) section D. Fallback: MTG-Jamendo research audio, whose tracks map to Jamendo IDs, under its research terms.

---

## 4. Research datasets

### 4.1 DEAM (MediaEval Database for Emotional Analysis in Music)

- 1,802 items: 58 full-length songs and 1,744 excerpts of 45 seconds, from Free Music Archive, Jamendo and MedleyDB.
- Valence and arousal annotations, both continuous (per second / 2 Hz) and static per song. Provided openSMILE features.
- **Licence:** the DEAM manual states the dataset is published under a **Non-Commercial Creative Commons (BY-NC)** licence. Audio is Creative Commons per track. Publications must cite Aljanaki, Yang & Soleymani (2017), *PLOS ONE*. The manual adds that it comes "as is", with no guarantee of correctness. *Verified from the official manual PDF (dated 26 April 2018, §3 "Terms of Use") on 2026-12-21.*
- **Implication:** models trained on DEAM are for **non-commercial use** (recorded in the model card and in `intel.model_versions.license_constraints`).

### 4.2 MTG-Jamendo

- Over 55,000 full audio tracks. *Measured in M0 (2026-12-21):* the full `autotagging.tsv` has **55,609 tracks with 95 genre, 41 instrument and 59 mood/theme tags** (195 in total); the mood/theme file has 18,486 tracks. The often-quoted 55,525 tracks with 87/40/56 tags apply only to the official train/test splits, which drop a few tags. Upstream `autotagging.tsv` is a symlink to `raw_30s_cleantags_50artists.tsv`.
- **Licence:** code Apache 2.0, **metadata CC BY-NC-SA 4.0**, audio under per-track CC licences. Made available "solely for non-commercial research and academic use". Other use requires written authorisation from Jamendo S.A.
- **Value:** its track IDs map to Jamendo, so its mood/theme and instrument tags can enrich our catalogue and support tag-based context rules (e.g. "instrumental"). It is also a much larger corpus for audio experiments.

### 4.3 ListenBrainz and AcousticBrainz (MetaBrainz)

- **ListenBrainz listens dumps: CC0.** Full dumps are produced twice a month, with frequent incrementals (sources disagree on daily vs twice-weekly). Listens are mapped to MusicBrainz IDs by the project's mapper. The Labs API endpoints for MBID mapping were removed, so use the dumps.
  - **Song search ranking:** the [popularity API](https://listenbrainz.readthedocs.io/en/latest/users/api/popularity.html) gives total listens per recording (1,000 IDs per request, 30 requests per 10 seconds, no token). There is no ready-made download of these counts, so `mm-ml spike song-listens` asks only for songs of artists with at least 3,000 listens and estimates the rest. Checked 2026-12-23.
- **AcousticBrainz: CC0** JSON dumps of low- and high-level features, dated 2022-07-06, covering about 29.5M submissions. The project stopped collecting data and planned to shut down in 2023, because MetaBrainz no longer wanted to present its data as an accurate representation of the music.
  - **Use only for research** (e.g. joining ListenBrainz listens to content features for offline CF vs content experiments, R4), with that caveat stated.

### 4.4 Other candidates

- **FMA:** metadata CC BY 4.0; audio under the artist-chosen licence; "meant for research purposes". Potential tempo, genre and feature benchmarking.
- **PMEmo:** 794 chorus excerpts with V/A and EDA. **No licence found.** It would be a useful cross-dataset test (EXP-B6), but **do not use it** until the terms are confirmed with the authors.
- **Tempo and key benchmarks** (GiantSteps, Ballroom, ACM Mirum): annotation licences and audio availability vary. They are verified in M3 ([ML_STRATEGY.md](ML_STRATEGY.md) §4.7).

---

## 5. Enrichment APIs

### 5.1 MusicBrainz

- **Rate limit:** about **1 request per second per source IP**. Some sources also mention per-user-agent and global caps. Excess requests get HTTP 503.
- **User-Agent:** must be meaningful (app name, version, contact). Badly behaved clients can be throttled by User-Agent.
- **Data licence:** core data **CC0**. Supplementary data (annotations, genres, ratings, tags) **CC BY-NC-SA**. Store the source of each field, so NC-licensed tags can be excluded if the product becomes commercial.
- **Song search (P0, [ADR-011](docs/adr/0011-song-reports-musicbrainz-jamendo.md)):** on 2026-12-22 the live API answered only 49 of 114 search attempts ([SPIKE-M1A](docs/experiments/SPIKE-M1A.md)), so search should run on a local copy of the [canonical metadata](https://musicbrainz.org/doc/Canonical_MusicBrainz_data) (CC0, 2 GB, twice a month; title, artist and album, but no year). API lookups go through our server, which caches results and shares one limiter across all users.
- **Design:** an offline enrichment job with a token-bucket limiter (≤ 1 req/s), a response cache, and the User-Agent `MoodMusicAI/<version> ( <project contact URL or address> )`. Contact details come from configuration, never hard-coded.
- **Cover Art Archive:** images are generally copyrighted by their owners. Prefer the provider's own artwork (Jamendo) for Jamendo tracks. **Not verified further.**

### 5.2 Last.fm (V2, optional)

- API Terms: commercial use requires an agreement, and using the data commercially without one is a material breach.
- No published numeric rate limit. Making several calls per second continuously can lead to suspension, and error 29 / HTTP 429 means too many requests.
- **Decision:** V2 at most, for tags only, non-commercial, with conservative throttling.

### 5.3 "Open in" links on song reports (checked 2026-12-22)

A report links to a **search** on each service, opened only when the user clicks. We call none of their APIs, fetch nothing, embed nothing and use no logos. The page says the links are searches and that we have no connection with the services.

| Service | What its public terms say about this | Decision |
|---|---|---|
| YouTube, YouTube Music | The Terms of Service restrict automated access, copying and similar uses of content. We found no rule against linking. | Link |
| Apple Music | The identity guidelines allow linking mentions of Apple Music to its pages. Write the name in full and do not imply endorsement. | Link |
| JioSaavn | The Terms (updated 2026-10-07) grant no right to its trademarks. We found no rule against linking. The API policy bans automated access, which we do not do. | Link, name in plain text only |
| Spotify | The User Guidelines list "linking to" among the uses of the service or its content that are not allowed unless expressly permitted. | **No link** until Spotify's position is clear or the product owner decides otherwise |

The terms were read through a summarising tool, not line by line, and the search addresses are not documented by the services. Re-check both before launch.

### 5.4 YouTube player and Data API (checked 2026-12-23)

Plays famous songs on their report page ([ADR-012](docs/adr/0012-youtube-player-for-songs.md)) and in playlists ([ADR-013](docs/adr/0013-playlists-with-youtube-songs.md)). What the rules ask, and what we do:

| Rule | What we do |
|---|---|
| Player at least 200 by 200 pixels, nothing in front of it | At least 200 pixels high, placed in the middle of the screen when it opens |
| No background play, no separate audio | The player lives on the song page or playlist page and closes when the page is left |
| Autoplay only when more than half the player is visible, one at a time | It opens only on a press, and scrolls into view first. In a playlist the next video also waits until the tab can be seen |
| The embedding site must be visible to YouTube | The frame sends our address (`strict-origin-when-cross-origin`) |
| API data kept for 30 days at most | Deleted after 28 days |
| YouTube results not mixed with others | Listed on their own, named as YouTube's |
| No sharing of API keys in open source | Each operator uses their own key, in `.env` |
| No new metrics from API data | We use it only to choose a video. Mood never comes from it |
| Privacy policy, Google's policy named, users agree | The page links YouTube's terms and Google's policy. **Our own privacy policy is still to do before launch** |
| Look up "made for kids" for each video | **Not done yet.** We use the `youtube-nocookie.com` player for every video. To settle before launch |

- **Limits:** 100 searches a day, and 10,000 units a day for other requests. [Source](https://developers.google.com/youtube/v3/determine_quota_cost), updated 2026-12-03.
- **Sources:** [required functionality](https://developers.google.com/youtube/terms/required-minimum-functionality) · [developer policies](https://developers.google.com/youtube/terms/developer-policies). Read through a summarising tool, not line by line. Re-check before launch.

---

## 6. Pretrained models and tooling

- **Essentia:**
  - Models page: MTG models are **CC BY-NC-SA 4.0**, and also available under a proprietary licence on request. The licensing page says CC BY-NC-ND 4.0. *Conflicting; check the LICENSE file shipped with each model.*
  - `essentia-tensorflow` Python packages are Linux and macOS only. On Windows the Python bindings are not supported, so WSL is suggested.
  - **Decision:** research comparisons only, run in Docker or WSL2.
- **Other pretrained audio embeddings** (R3): verify each model's licence individually before use. Several popular music models are non-commercial.

---

## 7. If the product becomes commercial (PRD Q1)

None of the following has been verified yet. This is a research list.

1. **Jamendo Licensing:** a commercial quote for API and streaming use, including whether "apps" are covered.
2. **Filter to commercially licensed tracks** (`commercial_use_allowed = true`) and re-check each track's CC terms (no NC).
3. **Retrain the emotion model** on commercially licensed data, or license DEAM-derived use. Replace NC-licensed tags (MTG-Jamendo, MusicBrainz supplementary).
4. Evaluate B2B licensed-music providers for apps (wellness and focus music services exist), under their contracts.
5. Legal review of everything above, plus a DPIA.

---

## 8. Attribution implementation checklist

- [x] Track lists, track page, player and queue show: title, artist credit, licence linking to the licence URL, and "via Jamendo" linking to the source page (M1b).
- [ ] Playlist rows show the same (M4).
- [ ] An "About the music" page explains Creative Commons, our sources and how to report an issue.
- [ ] Export and share features (V2) carry attribution.
- [x] The ingestion job rejects tracks with missing licence, attribution or source-page data (counted by reason in `ingestion_runs.stats.rejections`).

---

## 9. Re-verification checklist (M0 and before launch)

- [x] Jamendo API terms page and developer docs (2026-12-22: terms unchanged since 2013; 500,000-hit contact threshold; caching only as operation needs)
- [ ] Jamendo's written answer on temporary downloads for audio analysis
- [x] MTG-Jamendo README licence and tag counts (2026-12-21: licence unchanged; counts resolved, see §4.2)
- [x] DEAM manual licence section (2026-12-21: official PDF read; BY-NC for non-profit work confirmed)
- [ ] MusicBrainz rate-limiting page and data licence page
- [ ] Spotify Developer Policy version and Development Mode limits (only if V2 linking is pursued)
- [ ] The "Open in" services' terms and search addresses (§5.3)
- [ ] Each pretrained model's LICENSE file before any use

---

## 10. Sources consulted (2026-12-20)

**Spotify**

- [Introducing some changes to our Web API (2024-11-27)](https://developer.spotify.com/blog/2024-11-27-changes-to-the-web-api)
- [Updating the Criteria for Web API Extended Access (2025-04-15)](https://developer.spotify.com/blog/2025-04-15-updating-the-criteria-for-web-api-extended-access)
- [Update on Developer Access and Platform Security (2026-02-06)](https://developer.spotify.com/blog/2026-02-06-update-on-developer-access-and-platform-security)
- [February 2026 Web API Dev Mode Changes: Migration Guide](https://developer.spotify.com/documentation/web-api/tutorials/february-2026-migration-guide)
- [Web API quota updates for Development Mode (2026-07-23)](https://developer.spotify.com/blog/2026-07-23-web-api-quota-updates)
- [Quota modes](https://developer.spotify.com/documentation/web-api/concepts/quota-modes)
- [Spotify Developer Policy](https://developer.spotify.com/policy) · [Spotify Developer Terms](https://developer.spotify.com/terms)
- [Web Playback SDK](https://developer.spotify.com/documentation/web-playback-sdk) · [Embeds](https://developer.spotify.com/documentation/embeds)
- [TechCrunch: Spotify changes developer mode API to require Premium accounts, limits test users](https://techcrunch.com/2026/02/06/spotify-changes-developer-mode-api-to-require-premium-accounts-limits-test-users/)

**Jamendo**

- [Jamendo API Terms of Use](https://devportal.jamendo.com/api_terms_of_use) · [Jamendo API docs](https://developer.jamendo.com/v3.0/docs)
- [MTG-Jamendo dataset (GitHub)](https://github.com/MTG/mtg-jamendo-dataset)

**DEAM**

- [DEAM dataset page](https://cvml.unige.ch/databases/DEAM/) · [DEAM manual (PDF)](https://cvml.unige.ch/databases/DEAM/manual.pdf)
- [Aljanaki, Yang & Soleymani (2017), *Developing a benchmark for emotional analysis of music*, PLOS ONE](https://pmc.ncbi.nlm.nih.gov/articles/PMC5345802)

**"Open in" links (2026-12-22)**

- [YouTube Terms of Service](https://www.youtube.com/static?gl=GB&template=terms) · [Apple Music identity guidelines](https://marketing.services.apple/apple-music-identity-guidelines)
- [JioSaavn Terms](https://www.jiosaavn.com/corporate/terms/) · [JioSaavn API policy](https://www.jiosaavn.com/corporate/api-policy) · [Spotify User Guidelines](https://www.spotify.com/legal/user-guidelines)

**MetaBrainz and Last.fm**

- [MusicBrainz API rate limiting](https://musicbrainz.org/doc/MusicBrainz_API/Rate_Limiting) · [MusicBrainz API](https://musicbrainz.org/doc/MusicBrainz_API)
- [Last.fm API Terms of Service](https://www.last.fm/api/tos)
- [AcousticBrainz downloads](https://acousticbrainz.org/download) · [AcousticBrainz: Making a hard decision to end the project](https://community.metabrainz.org/t/acousticbrainz-making-a-hard-decision-to-end-the-project/572828)
- [ListenBrainz data dumps](https://listenbrainz.readthedocs.io/en/latest/users/listenbrainz-dumps.html) · [MBID mapping](https://listenbrainz.readthedocs.io/en/latest/developers/mapping.html)

**Other datasets and tools**

- [FMA dataset (GitHub)](https://github.com/mdeff/fma)
- [PMEmo (GitHub)](https://github.com/guanghaoyin/PMEmo)
- [Essentia models](https://essentia.upf.edu/models.html) · [Essentia licensing](https://essentia.upf.edu/licensing_information.html) · [Installing Essentia](https://essentia.upf.edu/installing.html)
