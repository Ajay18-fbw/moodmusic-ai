# MoodMusic AI: Product Requirements Document

| | |
|---|---|
| **Version** | 0.2 (song reports added 2026-12-22, [ADR-011](docs/adr/0011-song-reports-musicbrainz-jamendo.md)) |
| **Date** | 2026-12-20 |
| **Status** | Awaiting product-owner approval. No implementation has started. |
| **Owner** | Product owner |
| **Author** | Technical lead / architect |
| **Related docs** | [SYSTEM_ARCHITECTURE](SYSTEM_ARCHITECTURE.md) · [DATABASE_SCHEMA](DATABASE_SCHEMA.md) · [API_SPECIFICATION](API_SPECIFICATION.md) · [ML_STRATEGY](ML_STRATEGY.md) · [RECOMMENDATION_ENGINE](RECOMMENDATION_ENGINE.md) · [DEVELOPMENT_ROADMAP](DEVELOPMENT_ROADMAP.md) · [TECH_STACK](TECH_STACK.md) · [SECURITY_AND_PRIVACY](SECURITY_AND_PRIVACY.md) · [DATA_SOURCES](DATA_SOURCES.md) |

---

## 1. Executive summary

MoodMusic AI is a web application where people search for a song they know, mainstream songs included, and get an honest **song report**: what the song is, how listeners say it feels, and how it fits their own mood history. It also helps them discover and listen to legally playable music, guided by how the listener feels and what they want from a listening session. A user checks in with a self-reported mood (valence and arousal on a 2-D "Mood Field", plus energy, stress and focus), chooses a goal (focus, relax, energise and so on) and gets recommendations that come with a plain-language reason. Every playable track shows "music intelligence": tempo, key, loudness, energy and predicted perceived emotion, all computed by our own analysis pipeline. Over time, users can see descriptive patterns between their listening and their self-reported mood, energy, focus and sleep. These are presented as patterns, never as health claims.

The brief is ambitious: 13 modules. Feasibility research (Section 3 and [DATA_SOURCES.md](DATA_SOURCES.md)) changes it in four material ways:

1. **Spotify cannot be the foundation.** Since November 2024, new apps no longer get audio features, audio analysis, recommendations or related artists. Since February 2026, Development Mode apps need a Premium owner and are capped at 5 users. Extended access is limited to established organisations. Spotify's Developer Policy also forbids training ML models on Spotify content.
2. **Free, legal playback effectively means Creative Commons catalogues**, chiefly Jamendo, and most of those terms are **non-commercial**. Metadata access never implies streaming rights.
3. **Collaborative filtering and learning-to-rank need interaction data that a new product does not have.** Building them for the MVP would mean fake results.
4. **Wellbeing insights carry ethical and regulatory risk.** Self-reported mood is probably "data concerning health" under GDPR-style laws, and naive before/after comparisons mislead because of regression to the mean.

**Recommendation:** build a polished, reliable MVP with song reports for any song (identified through MusicBrainz) and full playback from a CC-licensed catalogue (Jamendo), with:

- song search and song reports,
- our own audio analysis and a baseline music-emotion model,
- a content-based, mood-aware hybrid recommender that explains itself,
- feedback capture,
- descriptive insights,
- consent, export and deletion from day one.

Collaborative filtering, the AI companion, emotional journeys, statistical pattern insights and learning-to-rank move to V2 or the research track. The data the MVP collects is what unlocks them.

---

## 2. Product vision

### 2.1 Vision statement

> Help people find music that fits the moment they're in and the one they want to reach, and help them understand their own listening honestly.

### 2.2 Positioning

MoodMusic AI is a **mood companion for the songs people already love, and for finding new ones**. It is transparent about how it works and respectful of privacy.

It is **not** a replacement for Spotify or Apple Music: mainstream songs get a report and open in the user's own music app; they do not play inside MoodMusic. It is **not** a health or therapy product, and it is **not** a medical device.

### 2.3 Product principles

These are the tie-breakers when requirements conflict.

1. **Self-report over surveillance.** The user tells us how they feel. We never infer a person's emotion from behaviour, voice, camera or biometrics. The one exception would be a separately designed, validated, consent-based research study, and none is planned.
2. **Explain everything.** Every recommendation's reason comes from the actual scoring trace, never from an after-the-fact story.
3. **Honest intelligence.** Each value is labelled measured, predicted, heuristic or provider-supplied, and shows its confidence. We never fake analytics or claim a model is trained when it is not.
4. **Patterns, not prescriptions.** Insights describe what happened. They make no causal or medical claims.
5. **Rights-respecting by design.** Every playable track has a recorded licence, source and attribution.
6. **Privacy as a feature.** Consent is granular, sensitive features are off by default, and export and deletion are easy. We collect the minimum data.
7. **Learnable engineering.** Baselines come before complexity. Every model is documented, reproducible and compared against a simple alternative.

---

## 3. Reality check: where the brief needs to change

As technical lead I am challenging several assumptions in the brief. The evidence is in [DATA_SOURCES.md](DATA_SOURCES.md), verified on 2026-12-20.

| # | Brief assumption | What the research found | Decision |
|---|---|---|---|
| C1 | Spotify Web API can supply metadata, audio features and playback | Audio Features, Audio Analysis, Recommendations, Related Artists and Featured Playlists were deprecated for new apps (Nov 2024). Development Mode apps need the owner to have Premium and are capped at 5 users. Batch lookups, artist top tracks, new releases and categories were removed, popularity fields dropped, and search capped at 10 results (Feb 2026). Extended quota is for organisations only, reported as a registered business with about 250k MAU (May 2025). The Developer Policy forbids training ML on Spotify content and analysing it. The Web Playback SDK needs Premium and written approval for commercial use. | **Spotify is out of the MVP.** V2 may add an optional "link Spotify" adapter, within Dev-Mode limits, only to import a user's *own* library for matching and outbound links. Spotify data is never used for features, ML training or analytics. |
| C2 | BPM, energy, valence, danceability and acousticness are available as metadata | No free, current API supplies Spotify-style descriptors. AcousticBrainz data is frozen (2022) and MetaBrainz no longer stands behind its accuracy. | **We compute features ourselves** from audio we may analyse (CC-licensed tracks). Our descriptors are our own documented definitions and are **not** equivalent to Spotify's. |
| C3 | Music can be streamed through integrations | The Jamendo API is free for non-commercial use, with attribution, a link back to each item, and no caching designed for offline use. Commercial use needs a paid licence. | **MVP catalogue:** Jamendo tracks plus local demo files with a licence manifest. **The product is non-commercial** until licensing is negotiated. Providers stay behind adapters. |
| C4 | The recommender includes CF, matrix factorisation and learning-to-rank | There is no interaction data at launch. Public interaction datasets (ListenBrainz and others) cover mainstream music that is not in our playable catalogue. | **MVP:** content-based + mood-fit + feedback re-ranking. CF and matrix factorisation run as **offline experiments on public datasets** now, and go live in the product only once data thresholds are met (V2). LTR is research. |
| C5 | An ML emotion model can be trained on DEAM | Feasible and excellent for learning. But DEAM is licensed BY-NC, has only 1,802 mostly Western CC tracks, and valence is much harder to predict than arousal. Its labels describe the emotion **perceived in the music**, not how a listener feels. | Research starts in M0. The baseline model ships in the MVP labelled "predicted, experimental", with uncertainty. |
| C6 | Insights relate listening to mood, focus, energy and sleep | Small samples per person, self-selection, confounding and regression to the mean all apply. Mood data is probably special-category health data. | **MVP:** descriptive, consent-gated trends only. **V2:** statistical "pattern" insights with minimum-data thresholds, uncertainty and non-causal wording. Never a diagnosis. |
| C7 | Post-listening mood is a learning signal | Before/after differences are confounded: people check in when they feel unusually good or bad, so their next report drifts back toward average regardless of the music. | Collected as **optional** "did this fit?" feedback. **Never** presented as evidence that music improved anyone's mood. |
| C8 | AI companion | Useful, but it adds cost, hallucination risk and privacy exposure, and the core value does not depend on it. | **V2**, tool-grounded and consent-gated. MVP explanations are deterministic. |
| C9 | Emotional music journey | Inspired by the music-therapy "iso principle". There is no evidence that *our* implementation changes anyone's mood. | **V2 experimental "listening arc"**, with no therapeutic claims. |
| C10 | SHAP everywhere | Useful for tree models. It adds nothing for a linear scorer, whose per-component contributions are already exact. | Exact contributions for the hybrid scorer. SHAP for the emotion model and the LTR experiments. |
| C11 | PyTorch | DEAM is small (1.8k items), so deep models overfit without transfer learning. | PyTorch enters in research track R2, only after classical baselines. |

---

## 4. Goals and non-goals

### 4.1 Product goals (MVP)

- **G0:** A user finds a mainstream song they know and reads its report, which never shows invented data.
- **G1:** A new user plays a recommended track within 3 minutes of signing up.
- **G2:** Recommendations fit the user's stated goal noticeably better than random or popularity baselines, both on offline mood-fit metrics and on users' "did this fit?" ratings.
- **G3:** Every recommendation and every track feature is explainable in plain language.
- **G4:** Users can record their mood in 15 seconds or less and see their own trends.
- **G5:** Users fully control their sensitive data: consent, export and deletion.
- **G6:** Reliable everyday use. Playback works, failures are graceful, and the app is accessible (WCAG 2.2 AA).

### 4.2 Learning goals

The product owner wants to understand the algorithms, not just call them.

- **L1:** Implement cosine similarity, KNN, Ridge, SVR, tree ensembles, ALS and BPR **from first principles**, and compare each with a library implementation.
- **L2:** Run reproducible experiments: versioned datasets, tracked runs and model cards.
- **L3:** Evaluate properly: grouped cross-validation, ranking metrics and significance testing.
- **L4:** Understand the audio signal-processing behind features such as STFT, MFCC, chroma, onset detection and loudness.
- **L5:** Design a responsible LLM integration, grounded through tools and evaluated.

### 4.3 Non-goals (explicitly out of scope)

- **N1:** Diagnosing, treating or monitoring any medical or mental-health condition. No clinical questionnaires (PHQ-9, GAD-7 and similar).
- **N2:** Inferring a user's emotions from behaviour, biometrics, camera, microphone or text without explicit, validated research consent.
- **N3:** Playing or analysing the audio of mainstream, major-label songs. They get reports and outbound links only.
- **N4:** Social features: following, sharing feeds, public profiles.
- **N5:** Native mobile apps. The web app is responsive, and a PWA may come later.
- **N6:** An artist upload portal, offline downloads, or monetisation.
- **N7:** Lyrics. They are copyrighted and hard to license.
- **N8:** Scraping any service or getting around provider restrictions.

---

## 5. Target users

All personas are fictional composites.

### P1: The focus-seeker (primary)

Sam, 24, a graduate student who studies and codes for long blocks. They want music that helps them settle into deep work without vocals pulling their attention.

- **Pain points:** generic "focus" playlists, repetition, ads, no way to say "calmer than this".
- **Success:** a reliable focus session in two taps, and recommendations that learn what "focus" means for them.

### P2: The mood-curious listener (primary)

Alex, 31, keeps a light mood journal and has noticed that music affects their evenings.

- **Wants:** to check in quickly, get music that fits, and see their own patterns over weeks.
- **Pain points:** wellness apps that over-claim, opaque data use, fear of sensitive data leaking.
- **Success:** honest, private insights they control.

### P3: The music nerd / bedroom producer / DJ (secondary)

Jordan, 27, digs for independent music and cares about BPM, key and energy for sets and inspiration.

- **Pain points:** independent CC music is hard to search by musical character, and the tools are technical.
- **Success:** a track intelligence page, "similar sound" discovery, and filters by tempo, key and mood region.

### Secondary stakeholder: the builder and learner

The product owner and developer, who uses the project for portfolio and education. This adds requirements for documentation, reproducibility and clean architecture.

### Anti-personas (we will not optimise for)

- Someone seeking treatment for a mental-health condition. We point them to professional resources.
- Someone who mainly wants current chart hits. The catalogue does not serve them, and we say so honestly.

---

## 6. Problems and opportunities

| ID | Problem | Opportunity |
|---|---|---|
| PS1 | Recommendations ignore the listener's current state and intent: they suggest what you usually play, not what you need right now. | Context- and goal-aware recommendation driven by an explicit check-in. |
| PS2 | Recommendations are opaque, so users cannot trust or correct them. | Exact, plain-language explanations plus "not for me because…" feedback. |
| PS3 | Musical characteristics are hard to access for independent music. | Our own analysis pipeline with an approachable track intelligence page. |
| PS4 | Mood trackers rarely connect to listening, and when they do they over-claim. | Private, consent-gated, honest descriptive insights. |
| PS5 | High-quality CC music is hard to discover. | A curated CC catalogue explored through mood and sound. |

---

## 7. Use cases

| ID | Use case | Actor | Release |
|---|---|---|---|
| UC-01 | Sign up, consent, set initial taste (onboarding) | User | MVP |
| UC-02 | Quick mood check-in with desired state | User | MVP |
| UC-03 | Get recommendations for a goal | User | MVP |
| UC-04 | Play, queue and control playback | User | MVP |
| UC-05 | Give feedback (like, dislike, skip, save, "did this fit?") | User | MVP |
| UC-06 | See why a track was recommended | User | MVP |
| UC-07 | Explore a track's music intelligence and similar tracks | User | MVP |
| UC-08 | Search and browse (text, genre or tag, mood region) | User | MVP |
| UC-09 | Manage library and playlists | User | MVP |
| UC-10 | Review listening history | User | MVP |
| UC-11 | View mood and listening trends | User | MVP (descriptive) |
| UC-12 | Manage consents, export data, delete entries or account | User | MVP |
| UC-13 | Monitor catalogue health, model versions and recommendation metrics | Admin | MVP (basic) |
| UC-14 | Ask the AI companion about music or recommendations | User | V2 |
| UC-15 | Build a "listening arc" from the current to a target state | User | V2 |
| UC-16 | See statistical pattern insights | User | V2 |
| UC-17 | Link an external account to import own library | User | V2 (if feasible) |

---

## 8. User journeys

### J1: First run (target: under 3 minutes to first play)

1. **Landing:** the value proposition, a sample Mood Field you can play with, and an honest note: "independent, Creative Commons music".
2. **Sign up:** email, password, age confirmation (18+ during beta) and timezone (auto-detected).
3. **Consent screen:** plain-language, separate toggles, **all off by default**.
   - "Store my mood check-ins" (`mood_tracking`)
   - "Show me insights from my mood and listening" (`wellbeing_insights`)
   - "Product analytics" (`product_analytics`)

   Declining is fine. The app still works, and mood input is used only for the current request and not stored ("ephemeral mode").
4. **Taste picker:** choose up to 5 genres, then tap at least 3 tracks you like from a grid sampled to cover the Mood Field. Each tile has a short preview.
5. **Optional first check-in**, or skip.
6. **For You:** 20 recommendations, each with a "Why?" chip. Tap to play. A persistent player appears.

*Edge cases:* no consent (ephemeral mood only); fewer than 3 taste picks (popularity prior plus mood); the provider is down (show local demo catalogue and a banner).

### J2: Daily session

Open the app, then: Check in (drag on the Mood Field, set energy/stress/focus, pick "Focus") → For You is regenerated for that context → play → skip one track (a skip under 30 seconds lowers similar items in this session) → like one → after about 6 tracks or at the end of the session, a dismissible "Did this fit what you wanted?" prompt.

### J3: Curious about a track

From the player, open **Track Intelligence**:

- BPM 92 (confidence high), key A minor
- loudness −11 LUFS, energy 0.38 (heuristic)
- predicted valence −0.2 and arousal −0.4, "experimental, ±0.25"
- the track's position on the Mood Field next to the catalogue's distribution
- an explanation of each value
- "Similar sound" tracks, each with a "why similar" breakdown

### J4: Weekly reflection

**Insights** shows: mood trend lines with 7-day averages, listening minutes by time of day, where your plays sat on the Mood Field, and top tags and artists.

If there is too little data: "We need about 14 days of check-ins before showing patterns." Every pattern-like view carries the caveat: "These are patterns in your own data, not proof that one thing causes another."

### J5: Privacy control

Go to **Settings → Privacy & data**. From there the user can:

- toggle consents (withdrawing stops processing immediately),
- delete individual check-ins or *all* wellbeing data,
- export everything as JSON,
- delete the account. Deletion deactivates the account immediately, permanently deletes the data within 30 days, and sends a confirmation email.

### J6 (V2): Companion

The user asks: "Something like the last track but more upbeat for a run." The companion calls tools (current track features, then recommendations with arousal +0.4), returns 5 real catalogue tracks as playable cards with reasons, and offers to save them as a playlist (which needs the user's confirmation).

### J7 (V2): Listening arc

Choose "from tense to calm in 30 minutes". The system plots waypoints on the Mood Field and builds a smooth sequence (tempo, key and energy transitions), labelled "experimental".

---

## 9. Scope and prioritisation

### 9.1 Priority legend

- **P0:** must have for the MVP.
- **P1:** should have. In the MVP if capacity allows, otherwise v1.1.
- **P2:** V2.
- **R:** research or experimental, not user-facing until validated.

### 9.2 Release map by module

| # | Module | MVP (v1.0) | V2 | Research / experimental |
|---|---|---|---|---|
| 1 | Accounts, profiles, preferences, privacy | Email+password, profile, preferences, consents, export, delete (P0); password reset and email verification (P1) | OAuth sign-in, notification preferences | n/a |
| 2 | Song reports and music discovery | **Search any song through MusicBrainz, song report, one-tap mood rating (P0)**; Jamendo search, artist/album/track pages, genre/tag and mood-region browse, licence and attribution (P0); MusicBrainz enrichment (P1) | Last.fm tag enrichment, editorial collections | n/a |
| 3 | Playback | Jamendo stream + local demo adapters, persistent player, queue, play logging (P0); Media Session (P1) | Embed-based providers, crossfade | n/a |
| 4 | Mood intelligence (self-report) | Check-in, desired state, history, ephemeral mode (P0); daily sleep/energy/focus log (P1) | Opt-in reminders | Validated research instruments, only with ethics review |
| 5 | Music intelligence | librosa features, heuristic energy and danceability, predicted valence/arousal, track intelligence page, similar tracks (P0) | Voice/instrument classifiers, acousticness | Learned embeddings, genre classifier |
| 6 | Recommendation engine | Content + mood + context hybrid, filters, MMR diversity, cold start, logging, offline eval harness (P0); exploration slots, seeded radio (P1) | Item-item CF, ALS hybrid, A/B framework | LTR, contextual bandits |
| 7 | ML music-emotion model | DEAM baselines (Ridge, SVR, gradient boosting), model card, batch inference (P0); quadrant classifier (P1) | Promotion pipeline, cross-dataset validation | CNN on mel-spectrograms, pretrained embeddings, dynamic (per-second) emotion |
| 8 | Wellbeing insights | Mood trends, listening summary, sufficiency messaging (P0); listening/mood overlay (P1) | Statistical pattern insights with guardrails | Aggregate research with separate consent and ethics review |
| 9 | AI music companion | n/a | Tool-grounded chat, consent-gated personal context | Companion evaluation research |
| 10 | Explainable AI | "Why this?", contribution breakdown, feature explanations (P0); SHAP on track page, negative reasons (P1) | Counterfactual explanations ("would rank higher if…") | n/a |
| 11 | Analytics dashboard | Personal history and insights (P0); admin reco metrics and coverage (P1) | Experiment dashboards | n/a |
| 12 | Feedback learning | Like, dislike, save, skip, completion, session re-ranking (P0); "did this fit?" and post-session mood (P1) | Feedback-weight tuning from data | Off-policy evaluation |
| 13 | Emotional music journey | n/a | Listening arc (experimental) | Sequencing optimisation studies |

### 9.3 MVP definition of done

The MVP is done when all P0 requirements meet their acceptance criteria, the NFRs in Section 11 are met, the security review checklist ([SECURITY_AND_PRIVACY.md](SECURITY_AND_PRIVACY.md) §14) passes, and the app runs in a deployed private beta for 10 to 30 testers.

---

## 10. Functional requirements

Each module states its purpose, its user stories, its requirements and its acceptance criteria. The full API contract is in [API_SPECIFICATION.md](API_SPECIFICATION.md).

### 10.1 Accounts, profiles, preferences and privacy

**Purpose:** secure identity, personalisation inputs, and user control over sensitive data.

**User stories**

- As a new user, I want to create an account quickly, so that my preferences and history are saved.
- As a privacy-conscious user, I want to choose exactly what is stored, so that I'm comfortable sharing my mood.
- As a user leaving the service, I want to export and delete my data, so that I stay in control.

| ID | Requirement | Pri |
|---|---|---|
| FR-ACC-01 | Register with email and password. Password of at least 12 characters, checked against a local list of common passwords. Argon2id hashing. | P0 |
| FR-ACC-02 | Log in and out. A short-lived access token and a rotating refresh token, with reuse detection. | P0 |
| FR-ACC-03 | Password reset by single-use, time-limited email link. Local development uses a mail catcher. | P1 |
| FR-ACC-04 | Email verification. Unverified accounts can use the app, but data export is delivered only to a verified email. | P1 |
| FR-ACC-05 | Profile: display name and timezone. No avatar upload in the MVP; initials only. | P0 |
| FR-ACC-06 | Preferences: favourite and blocked genres, discovery level (0–100), default goal, and explicit-content filter where metadata exists. | P0 |
| FR-ACC-07 | Granular, versioned consents (`mood_tracking`, `wellbeing_insights`, `product_analytics`, V2: `companion_personal_context`, `research`). All default off. Withdrawal takes effect immediately. Each change is written to an append-only consent ledger. | P0 |
| FR-ACC-08 | Export all personal data as machine-readable JSON (profile, consents, check-ins, logs, plays, feedback, playlists, recommendation history). | P0 |
| FR-ACC-09 | Account deletion: re-authentication, immediate deactivation, hard delete of all personal rows within 30 days (scheduled purge), and confirmation. | P0 |
| FR-ACC-10 | Delete single check-ins or logs, or *all* wellbeing data, without deleting the account. Hard delete. | P0 |
| FR-ACC-11 | Age gate: 18+ during the beta. | P0 |
| FR-ACC-12 | OAuth sign-in (Google, GitHub). | P2 |

**Acceptance criteria**

- *Given* a new user, *when* they register with a 12+ character non-common password, *then* the account is created, the password is stored only as an Argon2id hash, and they land on the consent screen.
- *Given* the consent screen, *when* the user submits without changing anything, *then* every sensitive consent is recorded as `granted=false`, and mood check-ins submitted later are **not** persisted.
- *Given* a user with `mood_tracking` granted, *when* they withdraw it, *then* new check-ins are not stored, and existing check-ins and daily logs are scheduled for deletion in 30 days. The UI offers an export first and explains that re-granting consent cancels the deletion ([DATABASE_SCHEMA.md](DATABASE_SCHEMA.md) §9).
- *Given* a refresh token that has already been used, *when* it is presented again, *then* every session in that token family is revoked and the event is audited.
- *Given* an account deletion request, *when* it is confirmed, *then* login fails immediately, and within 30 days no row referencing the user's ID remains outside anonymised aggregates. An automated test verifies this.
- *Given* an export request, *then* the JSON contains every user-owned table listed in [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md) §9 and validates against the published export schema.

### 10.2 Music discovery and catalogue

**Purpose:** find music by name, genre, tag or musical character, with honest availability and licensing.

**User stories**

- As a listener, I want to search by artist, track or album, even with typos, so that I find what I'm thinking of.
- As a music nerd, I want to browse by mood region and tempo, so that I can find music with a particular character.

| ID | Requirement | Pri |
|---|---|---|
| FR-CAT-01 | Typo-tolerant full-text search over tracks, artists and albums (PostgreSQL FTS + `pg_trgm`), paginated. | P0 |
| FR-CAT-02 | Track, artist and album pages with metadata and playable status. | P0 |
| FR-CAT-03 | Browse by genre or tag, by mood region (named regions of the Mood Field, e.g. "calm & bright"), and filter by BPM range and key. | P0 |
| FR-CAT-04 | Each track shows a licence badge (e.g. CC BY-SA 4.0), the artist credit, the provider credit, and a link back to its source page. | P0 |
| FR-CAT-05 | Only tracks with a currently valid playable source appear as playable. Others are visibly unavailable and excluded from recommendations. | P0 |
| FR-CAT-06 | Ingestion pipeline behind a provider adapter: idempotent upserts, provenance (`provider`, `external_id`, `ingested_at`), licence normalisation, run report. | P0 |
| FR-CAT-07 | MusicBrainz enrichment (MBIDs, canonical artist names) where a match is confident, rate-limited to 1 request per second. | P1 |
| FR-CAT-08 | Last.fm tag enrichment (non-commercial terms). | P2 |
| FR-CAT-09 | Admin-curated collections. | P2 |

**Acceptance criteria**

- Searching "ambeint piano" returns tracks tagged *ambient* and *piano* in the top 10. p95 latency is under 300 ms server-side on the seeded catalogue.
- Every playable track in an API response includes `license.code`, `license.url` and `attribution`. A contract test fails if any is missing.
- Re-running ingestion over the same provider page creates no duplicates and updates only changed fields.
- A track whose source becomes invalid never appears in recommendations: there is a filter test, and the availability check runs every day.

### 10.2.1 Song reports (main feature)

**Purpose:** search for any song, mainstream included, and get an honest report on it. Decision: [ADR-011](docs/adr/0011-song-reports-musicbrainz-jamendo.md).

**User stories**

- As a listener, I want to search for a song I love, for example by Arijit Singh, and see what kind of mood it carries.
- As a listener, I want to rate a song's mood in one tap, so that reports get better for everyone.

| ID | Requirement | Pri |
|---|---|---|
| FR-REP-01 | Search songs by title and artist through MusicBrainz, with results cached and requests limited to about 1 per second for the whole app. | P0 |
| FR-REP-02 | Report page with title, artist, album and year, and the source of each fact. | P0 |
| FR-REP-03 | One-tap song mood rating (happy, sad, calm, energetic), with an optional precise point on the Mood Field. It describes the **song**, and is stored apart from the user's own mood check-ins. | P0 |
| FR-REP-04 | Listener mood summary with the number of ratings. Below 5 ratings it says "not enough data yet". | P0 |
| FR-REP-05 | "Open in" links to the user's music app. No audio is played, fetched or analysed for these songs. | P0 |
| FR-REP-06 | Jamendo tracks also show our own measured features and predicted mood, labelled as such, once analysis is permitted and a model exists. | P1 |
| FR-REP-07 | "You and this song": with `mood_tracking` consent, the user's own check-ins around this song, worded as a pattern and never as a cause. | P1 |
| FR-REP-08 | AcousticBrainz tempo, key and mood estimates where they exist, labelled "estimate, may be wrong". Only after the coverage test and an accuracy review. | P2 |

**Acceptance criteria**

- *Given* a song with no ratings and no features, *then* the report shows its facts and "not enough data yet", with no mood value.
- Every value in a report names its source (MusicBrainz, listeners, our model, AcousticBrainz, your check-ins).
- *Given* MusicBrainz is slow or unavailable, *then* cached songs still work and the search says what is wrong.
- Deleting an account removes that user's song ratings from the summaries.

### 10.3 Playback

**Purpose:** reliable, accessible playback from legally permitted sources.

**User stories**

- As a listener, I want playback that keeps going while I browse, so that my session isn't interrupted.
- As a keyboard or screen-reader user, I want fully operable controls, so that I can use the player independently.

| ID | Requirement | Pri |
|---|---|---|
| FR-PLY-01 | A persistent mini-player across routes, plus a full Now Playing view. Play, pause, seek, next, previous, volume, mute. | P0 |
| FR-PLY-02 | Queue: add, play next, reorder, remove, clear. "Play all" from lists. | P0 |
| FR-PLY-03 | The backend resolves a playable source through `PlaybackProvider` adapters (`jamendo_stream`, `local_file`). Expiring URLs are fetched just in time and never stored long-term. | P0 |
| FR-PLY-04 | Media Session API: OS media keys, lock-screen metadata and artwork. | P1 |
| FR-PLY-05 | Play logging: start, progress checkpoints, end reason (`completed`, `skipped`, `stopped`, `error`), milliseconds played, and the originating recommendation item if there is one. | P0 |
| FR-PLY-06 | Keyboard shortcuts (space, arrow keys, N/P), visible focus, ARIA labels, and announced track changes. | P0 |
| FR-PLY-07 | Graceful failure: if a source fails, show a message, advance automatically after 3 seconds, log the failure, and mark the source for re-check. | P0 |
| FR-PLY-08 | No offline caching or downloading of streamed content (Jamendo terms). | P0 (constraint) |
| FR-PLY-09 | Gapless playback and crossfade. | P2 |
| FR-PLY-10 | Embed-based providers that use the provider's own player, under its terms. | P2 |

**Acceptance criteria**

- Navigating between any two pages does not interrupt audio (E2E test).
- Playback starts within 1.5 seconds of clicking on a typical broadband connection (measured in the beta and reported).
- A forced source error advances to the next track and creates a `plays` row with `end_reason='error'`.
- All player controls pass automated accessibility checks (axe) and a manual screen-reader pass with NVDA on Windows and VoiceOver on macOS or iOS.

### 10.4 Mood intelligence (self-reported)

**Purpose:** capture how the user feels and what they want, quickly and respectfully.

**User stories**

- As a user, I want to tell the app how I feel in seconds, so that check-ins don't become a chore.
- As a user, I want to say what I want to feel or do, not just how I feel now, so that the music serves my goal.
- As a privacy-conscious user, I want to use mood-based recommendations without storing my mood.

| ID | Requirement | Pri |
|---|---|---|
| FR-MOOD-01 | Check-in UI. **Mood Field:** a 2-D pad, x = valence (unpleasant to pleasant), y = arousal (low to high energy), each stored in [−1, 1], with labelled quadrants. Optional label chips. Energy, stress and focus each on a 1–5 scale. Optional note of up to 500 characters, encrypted at rest. With defaults it can be completed in 15 seconds or less. | P0 |
| FR-MOOD-02 | Desired state: a goal (`focus`, `relax`, `energise`, `uplift`, `wind_down`, `match_mood`, `explore`) and an optional target point on the Mood Field. | P0 |
| FR-MOOD-03 | Daily wellbeing log: sleep quality (1–5), optional sleep hours, energy and focus for the day. One per local date, editable on the same day. | P1 |
| FR-MOOD-04 | History list with edit and delete for each entry. | P0 |
| FR-MOOD-05 | Without `mood_tracking` consent, the check-in is used only for that recommendation request (ephemeral) and never persisted, including in logs. | P0 |
| FR-MOOD-06 | A static, always-visible "Need support?" link to professional resources on the check-in and insights pages. No automated distress detection in the MVP. | P0 |
| FR-MOOD-07 | Opt-in reminders. | P2 |

**Acceptance criteria**

- The Mood Field is fully keyboard-operable (arrow keys move the point by 0.1, and the values are announced) and does not rely on colour alone.
- With `mood_tracking=false`, `POST /recommendations` with an inline mood succeeds, no `mood_checkins` row is created, and no mood values appear in application logs (log-scrubbing test).
- Median check-in completion time in usability testing is 15 seconds or less.
- Deleting a check-in removes the row: it is a hard delete, not a soft one.

### 10.5 Music intelligence

**Purpose:** describe each track's musical characteristics honestly, with provenance and confidence.

**User stories**

- As a music nerd, I want to see a track's tempo, key, loudness and energy, so that I can understand and use it.
- As any user, I want to understand what these numbers mean and how certain they are.

| ID | Requirement | Pri |
|---|---|---|
| FR-MI-01 | An offline analysis pipeline computes tempo (BPM and confidence), key and mode (and confidence), integrated loudness (LUFS), RMS statistics, spectral centroid, roll-off, flatness and contrast, onset rate, MFCC and chroma statistics. The feature set is versioned (`feature_set_version`). | P0 |
| FR-MI-02 | Derived descriptors v1 with documented formulas: `energy`, `danceability`, `brightness`. Labelled **heuristic**. | P0 |
| FR-MI-03 | Predicted perceived valence and arousal from the emotion model, with an uncertainty estimate and the model version. Labelled **predicted, experimental**. | P0 |
| FR-MI-04 | Track Intelligence page: feature panel, Mood Field position, catalogue percentiles, provenance (extractor and model versions), confidence, and a plain-language explainer for each feature. | P0 |
| FR-MI-05 | "Similar sound": the K nearest neighbours in content-feature space, each with a per-feature "why similar" breakdown. | P0 |
| FR-MI-06 | Voice, instrument and acousticness classifiers. | P2 |
| FR-MI-07 | Genre from provider tags (MVP). A learned genre classifier is research only. | P0 / R |
| FR-MI-08 | A per-run feature quality report: coverage, failures, distributions and tempo-octave sanity checks. | P0 |

**Acceptance criteria**

- At least 95% of playable catalogue tracks have a complete v1 feature set, and the rest are listed in the quality report with a reason.
- Every displayed feature carries a `source` (`measured`, `heuristic`, `predicted` or `provider`) and a version, visible in the UI.
- Tempo and key estimators are evaluated against an annotated public benchmark, and the results are recorded in [ML_STRATEGY.md](ML_STRATEGY.md) before the MVP release.
- No feature is described as equivalent to a Spotify feature anywhere in the UI or docs.

### 10.6 Recommendation engine

**Purpose:** rank playable tracks for a user, context and goal, with diversity and explanations. The full design is in [RECOMMENDATION_ENGINE.md](RECOMMENDATION_ENGINE.md).

**User stories**

- As a focus-seeker, I want recommendations that fit "focus" for me, so that I can start a session instantly.
- As a new user, I want decent recommendations immediately, before the system knows me.
- As a listener, I want variety, not ten tracks by the same artist.

| ID | Requirement | Pri |
|---|---|---|
| FR-REC-01 | `POST /recommendations` with a context (goal, current and/or desired mood, optional seed tracks, discovery level) returns N playable tracks (default 20, maximum 50). | P0 |
| FR-REC-02 | Hybrid scorer v1 over these components: mood-fit, taste, seed similarity, goal context, novelty, and penalties. Weights live in versioned configuration and are treated as tunable hypotheses. | P0 |
| FR-REC-03 | Hard filters: disliked tracks, blocked genres, disliked artists (after 2 or more dislikes), played in the last N hours, unavailable sources, explicit filter. | P0 |
| FR-REC-04 | Diversity re-ranking (MMR) and an artist cap of at most 2 per 20 results. | P0 |
| FR-REC-05 | Cold start: onboarding taste plus a catalogue-quality prior plus mood-fit, blended in proportion to how much interaction history the user has. | P0 |
| FR-REC-06 | Log every request and its served items with component scores, weights, algorithm version and position. | P0 |
| FR-REC-07 | An offline evaluation harness: precision@K, recall@K, NDCG@K, coverage, intra-list diversity, novelty and mood-fit error, compared with random and popularity baselines. | P0 |
| FR-REC-08 | Exploration slots (ε-greedy) with logged propensities. | P1 |
| FR-REC-09 | "More like this" seeded radio from any track. | P1 |
| FR-REC-10 | Save a recommendation set as a playlist. | P0 |
| FR-REC-11 | Item-item CF and ALS-based hybrid, enabled per user and catalogue when data thresholds are met. | P2 |
| FR-REC-12 | Learning-to-rank experiments (LightGBM LambdaRank). | R |

**Acceptance criteria**

- p95 server-side latency is under 600 ms for a catalogue of up to 50k tracks.
- In offline evaluation on held-out goal contexts, the hybrid's mood-fit error is lower than both the random and popularity baselines, with a 95% bootstrap CI that excludes zero difference.
- Intra-list diversity of the hybrid is at least 0.8 of the random baseline's, so diversity is not destroyed.
- After a user skips a track in under 30 seconds, the next request in the same session ranks that artist's tracks lower (unit and integration tests).
- Every served item can be explained from its logged trace alone (property test).

### 10.7 ML music-emotion model

**Purpose:** predict the emotion **perceived in the music** (not the listener's emotion), to support mood-fit and discovery. Details are in [ML_STRATEGY.md](ML_STRATEGY.md) §4.

**User story:** As the builder, I want reproducible, well-evaluated emotion models, so that predictions are trustworthy and I understand them.

| ID | Requirement | Pri |
|---|---|---|
| FR-ML-01 | A reproducible training pipeline on DEAM: dataset manifest with checksums, fixed seeds, tracked runs, environment lockfile. | P0 |
| FR-ML-02 | Baselines: mean predictor, Ridge, SVR (RBF) and gradient boosting, evaluated with artist-grouped cross-validation and a held-out test split. | P0 |
| FR-ML-03 | A model card covering data, metrics with confidence intervals, limitations, cultural bias and licence constraints (BY-NC). | P0 |
| FR-ML-04 | Batch inference over the catalogue using windowed prediction for full-length tracks, writing predictions with the model version and uncertainty. | P0 |
| FR-ML-05 | A promotion rule: a new model replaces the production model only if it improves held-out CCC on both dimensions with no significant regression. | P1 |
| FR-ML-06 | A quadrant classifier variant. | P1 |
| FR-ML-07 | Deep and pretrained-embedding comparisons. | R |

**Acceptance criteria**

- The production model beats the mean-predictor baseline on held-out RMSE and CCC for arousal, with a bootstrap CI that excludes zero difference. For valence it either does the same, or valence is shown with a **low-confidence** label.
- Running `make train-emotion` twice with the same seed and data produces identical metrics.
- The model card is published in the repository and linked from the Track Intelligence page.

### 10.8 Personal wellbeing insights

**Purpose:** help users reflect on their own self-reports and listening, honestly and privately.

**User stories**

- As a mood-curious listener, I want to see how my mood and energy changed over weeks.
- As a user, I want to know when there isn't enough data to say anything.

| ID | Requirement | Pri |
|---|---|---|
| FR-INS-01 | Mood trends (valence, arousal, energy, stress, focus) over 7, 30 and 90 days, with a rolling 7-day mean. Requires `wellbeing_insights`. | P0 |
| FR-INS-02 | Listening summary: minutes, sessions, top artists and tags, Mood Field distribution of plays, time-of-day heatmap. | P0 |
| FR-INS-03 | Overlay: check-ins plotted against listening on the same timeline (descriptive). | P1 |
| FR-INS-04 | Statistical pattern insights with minimum-data thresholds, bootstrap CIs, multiple-comparison control and non-causal copy. | P2 |
| FR-INS-05 | All insight text comes from a reviewed template library that follows the language guidelines (Section 12.4). No free-form generated health language. | P0 |
| FR-INS-06 | Data-sufficiency states with clear next steps. | P0 |
| FR-INS-07 | Insights are computed on read and not stored. Any cache expires within 24 hours and is purged on consent withdrawal or deletion. | P0 |

**Acceptance criteria**

- With `wellbeing_insights=false`, the insights API returns `403` with a consent problem type, and the UI explains how to enable it.
- With fewer than 5 check-ins in the period, the trend view shows the sufficiency state, not a chart.
- No insight string contains a banned term from the language guidelines (an automated lint over the templates).

### 10.9 AI music companion (V2)

**Purpose:** a conversational way to discover music and understand recommendations, grounded in real catalogue and user data.

| ID | Requirement | Pri |
|---|---|---|
| FR-AIC-01 | Streaming chat UI. Conversations listed, deletable, retained 30 days by default. | P2 |
| FR-AIC-02 | Tool-grounded answers: `search_catalog`, `get_track`, `get_track_features`, `recommend`, `explain_recommendation`, `get_listening_summary` (consent-gated). | P2 |
| FR-AIC-03 | Server-side grounding validation: any track ID in a response must exist and be playable, or it is removed. Feature values are rendered from the database, not from model text. | P2 |
| FR-AIC-04 | Safety: no medical advice, a crisis-language protocol with resources, refusal of out-of-scope requests. | P2 |
| FR-AIC-05 | Separate consent (`companion_personal_context`) before any personal data goes to the LLM provider. Without it, only catalogue tools are available. | P2 |
| FR-AIC-06 | Cost controls: a daily message cap per user, token budgets, prompt caching. | P2 |
| FR-AIC-07 | An evaluation suite: groundedness, hallucinated-track rate, safety and refusal tests, helpfulness rubric. | P2 |

**Acceptance criteria (V2):** the hallucinated-track rate in rendered output is 0 (guaranteed by validation). The measured rate before validation is tracked. The safety test suite passes 100%.

### 10.10 Explainable AI

**Purpose:** make every recommendation and feature understandable and correctable.

| ID | Requirement | Pri |
|---|---|---|
| FR-XAI-01 | A "Why this?" chip on every recommended track showing the top 2–3 reasons from the largest score contributions. | P0 |
| FR-XAI-02 | A detail view with a contribution breakdown (weight × component score), the inputs used (target mood point, the track's predicted mood, the liked tracks that drove taste similarity) and the algorithm version. | P0 |
| FR-XAI-03 | Explanations are generated **only** from the stored scoring trace. | P0 |
| FR-XAI-04 | A plain-language explainer for every music feature. | P0 |
| FR-XAI-05 | SHAP-based "why the model thinks this sounds calm" on the Track Intelligence page (tree model), with a caveat. | P1 |
| FR-XAI-06 | "Not for me because…" reasons (too energetic, too slow, artist, genre, wrong for goal) that adjust future scoring. | P1 |

**Acceptance criteria**

- For 100% of served items, the explanation's reasons correspond to the top contributions in the logged trace (property test).
- Reason strings never mention a signal that was not used for that item.

### 10.11 Analytics dashboard

| ID | Requirement | Pri |
|---|---|---|
| FR-ANA-01 | Personal analytics: history and insights (see 10.8 and 10.12). | P0 |
| FR-ANA-02 | Admin recommendation metrics by algorithm version: play-through rate, skip-under-30s rate, like rate, save rate, completion, average "did this fit?", each with sample size and CI. | P1 |
| FR-ANA-03 | Admin catalogue health: playable coverage, feature coverage, models in production, last ingestion runs. | P1 |
| FR-ANA-04 | Offline evaluation reports as versioned artefacts. A dashboard view comes in V2. | P0 / P2 |
| FR-ANA-05 | Admin views are aggregate-only, with a minimum cell size of 5 users. Admins can never see an individual's wellbeing data. | P0 |

### 10.12 Listening history

| ID | Requirement | Pri |
|---|---|---|
| FR-HIS-01 | A chronological, paginated play history with filters (date, completed or skipped) and replay. | P0 |
| FR-HIS-02 | Delete individual history items or all history. | P0 |

### 10.13 Playlists and library

| ID | Requirement | Pri |
|---|---|---|
| FR-PL-01 | Save and unsave tracks to the library. | P0 |
| FR-PL-02 | Create, rename, describe and delete private playlists. Add, remove and reorder tracks. | P0 |
| FR-PL-03 | Generated playlists (from recommendations or, in V2, arcs) store their generation parameters. | P0 |
| FR-PL-04 | Shareable unlisted links. | P2 |

### 10.14 Feedback learning

| ID | Requirement | Pri |
|---|---|---|
| FR-FB-01 | Explicit feedback: like, dislike, save, unsave (an append-only event log plus current state). | P0 |
| FR-FB-02 | Implicit feedback: skip (under 30 seconds), completion (80% or more), replay, derived from `plays`. | P0 |
| FR-FB-03 | A "Did this fit what you wanted?" 3-point rating after a session or every ~6 tracks, dismissible, at most once per 30 minutes. | P1 |
| FR-FB-04 | Optional post-session mood check-in (`mood_tracking` consent). Analysed only descriptively. | P1 |
| FR-FB-05 | Feedback affects the next request immediately (session re-ranking) and the taste profile (incremental update). | P0 |
| FR-FB-06 | Negative reasons (see FR-XAI-06). | P1 |

### 10.15 Emotional music journey (V2, experimental)

| ID | Requirement | Pri |
|---|---|---|
| FR-JRN-01 | Choose a start state (current check-in), a target (a goal or a point) and a duration (20–60 minutes). | P2 |
| FR-JRN-02 | Build the sequence with waypoint dynamic programming, optimising closeness to each waypoint plus smooth transitions (tempo ratio, key distance, energy change). | P2 |
| FR-JRN-03 | Show the planned and actual arc on the Mood Field. | P2 |
| FR-JRN-04 | Labelled "experimental listening arc" with no therapeutic claims. An optional rating is framed as "did the sequence feel smooth?". | P2 |

---

## 11. Non-functional requirements

| ID | Category | Requirement |
|---|---|---|
| NFR-PERF-01 | Performance | API p95 server time: reads under 200 ms, search under 300 ms, recommendations under 600 ms (catalogue up to 50k tracks), on a single small instance. |
| NFR-PERF-02 | Performance | Front end: LCP under 2.5 s on a mid-range phone over 4G. Initial JS under 250 KB gzipped. Route-level code splitting. |
| NFR-REL-01 | Reliability | 99.5% monthly availability target for the beta. Health and readiness endpoints. Graceful degradation when a provider is down. |
| NFR-REL-02 | Reliability | Daily automated backups, 35-day retention, restore tested once per milestone. |
| NFR-SEC-01 | Security | OWASP ASVS Level 2 targets for authentication, session and access control. OWASP Top 10 reviewed at each milestone. |
| NFR-SEC-02 | Security | No secrets in the repository (secret scanning in CI). TLS everywhere. Argon2id. Field-level encryption for free-text notes and companion messages. |
| NFR-PRIV-01 | Privacy | Principles aligned with GDPR and UK GDPR regardless of deployment region: lawful basis, explicit consent for wellbeing data, minimisation, retention limits, export and deletion. A DPIA before any public launch. |
| NFR-PRIV-02 | Privacy | No personal data or mood values in logs, analytics events or error reports (automated scrubbing tests). |
| NFR-A11Y-01 | Accessibility | WCAG 2.2 AA: keyboard operability, focus visibility, contrast of at least 4.5:1 for text, `prefers-reduced-motion`, screen-reader labels, and text alternatives (data tables) for charts. |
| NFR-UX-01 | Usability | Responsive from 360 px to 1920 px. Primary flows usable one-handed on mobile. |
| NFR-OBS-01 | Observability | Structured JSON logs with request IDs, latency and error metrics per endpoint, and recommendation-quality metrics per algorithm version. |
| NFR-MAINT-01 | Maintainability | Clean architecture (domain logic free of framework code). Coverage of at least 85% on domain and recommendation modules. Typed Python (mypy strict on domain) and TypeScript strict. |
| NFR-REPRO-01 | Reproducibility | ML runs reproducible from git SHA + dataset manifest + config + seed. Models versioned with lineage. |
| NFR-PORT-01 | Portability | `docker compose up` brings up the full stack locally on Windows (WSL2), macOS and Linux. |
| NFR-COST-01 | Cost | Beta hosting target of US$50 a month or less, excluding optional LLM usage (V2), which has its own budget cap. |
| NFR-LEGAL-01 | Licensing | 100% of playable tracks have licence, attribution and source link. Usage stays within provider terms. Non-commercial until licensed. |
| NFR-ETH-01 | Ethics | No health claims. No dark patterns in consent. Insight language guidelines enforced. Model limitations disclosed. |
| NFR-DATA-01 | Data integrity | Real, demo, mock and synthetic data are distinguishable at the row level (`data_origin`), and analytics exclude non-real data by default. |

---

## 12. UX and design direction

### 12.1 Visual identity: "Nocturne"

The goal is a premium, calm, distinctive dark interface that looks unlike Spotify (no black-and-green, no list-heavy clone layout) and unlike a generic admin dashboard.

- **Signature element: the Mood Field.** A soft, living 2-D colour field (valence × arousal) appears on Home, in the check-in, on Track Intelligence and, in V2, in arcs. Its colour hints at the region: warm amber for pleasant and energetic, rose-magenta for tense and energetic, indigo for low and heavy, sea-teal for calm and pleasant. Labels and position always carry the meaning, so **colour is never the only cue**.
- **Palette (initial tokens):**
  - backgrounds: ink-plum `#0E0B14`, surface `#17131F`, raised `#211B2C`
  - text: primary `#F3EEF8`, secondary `#B7AEC4`
  - accent: "Ember" coral `#FF8A5B` for primary actions, "Tide" teal `#5BD1C9` for secondary actions

  All pairs are checked for 4.5:1 contrast during M0.
- **Typography:** *Fraunces* (soft variable serif) for display headings, *Inter* for UI text, *JetBrains Mono* with tabular figures for numbers such as BPM and LUFS. All are open-licensed (OFL).
- **Motion:** slow, ambient gradients on the Mood Field and quick, precise micro-interactions on controls. Everything respects `prefers-reduced-motion`.
- **Track glyph:** each track tile has a tiny Mood Field dot showing its predicted position, a compact "sound fingerprint" of BPM, key and energy.
- **Tone of voice:** warm, plain, honest. "Here's why", not "Our AI knows you".

### 12.2 Information architecture and pages

| Page | Purpose | Release |
|---|---|---|
| Home ("Today") | A greeting, a quick check-in entry, For You preview, continue listening, Mood Field hero | MVP |
| Discover | Search, genres and tags, mood regions, tempo and key filters | MVP |
| Now Playing | Full player with track fingerprint, queue and "Why this?" | MVP |
| Check-in | Mood Field, sliders, goal and target, optional note | MVP |
| For You (Recommendations) | Context bar (goal and mood), ranked list, explanations, regenerate, save as playlist | MVP |
| Track Intelligence | Features, provenance, confidence, explainers, similar sound | MVP |
| Insights | Mood trends, listening summary, overlay (P1), sufficiency states | MVP |
| History | Play history with filters and delete | MVP |
| Library & Playlists | Saved tracks, playlists, generated playlists | MVP |
| Settings | Account, preferences, **Privacy & data** (consents, export, delete), about the models | MVP |
| Admin | Catalogue health, model versions, recommendation metrics | MVP (basic) |
| Companion | Chat with grounded tool use | V2 |
| Arcs | Listening arc builder | V2 |

**Navigation:** a left rail on desktop, a bottom bar on mobile (Home, Discover, Check-in, For You, Library), and a persistent player above the bottom bar.

### 12.3 Accessibility commitments

- Keyboard-operable Mood Field and player.
- Every chart has a data-table alternative and a summary sentence.
- Minimum touch targets of 44 × 44 px.
- Focus rings use the accent colour with a 3:1 contrast against adjacent colours.
- Captions and text explainers instead of icon-only meaning.

### 12.4 Insight and wellbeing language guidelines (binding)

- **Use:** "pattern", "tended to", "on days when…", "in your check-ins", "might be worth noticing".
- **Never use:** "causes", "improves your mental health", "treats", "therapy", "diagnose", "depression", "anxiety disorder", "clinically", "proven", "your brain".
- Every pattern view includes the caveat: *"These are patterns in your own data, not proof that one thing causes another."*
- Never rank a user's mood as "good" or "bad". Describe values neutrally ("lower valence").
- The "Need support?" link is always present on wellbeing pages. Its copy is non-alarmist and region-configurable.

---

## 13. Data and content strategy

### 13.1 Catalogue

- **MVP seed:** about 2,000 to 5,000 Jamendo tracks chosen for genre and mood coverage, linked to MTG-Jamendo IDs where possible to reuse tags, plus about 50 bundled demo tracks (CC0 or CC BY) for offline development, each with a licence manifest. The final size depends on the M0 data spike.
- **Licence policy:** store the licence for each track. Prefer tracks whose licence permits our use. NC licences are acceptable while the product is non-commercial. A `commercial_use_allowed` flag supports any future commercial filter.

### 13.2 Data classes (binding)

| Class | Definition | Where it may live | Labelling |
|---|---|---|---|
| **Real user data** | Data produced by real people using the app | Production DB only | `data_origin='real'` |
| **Demo data** | Seeded demo accounts and histories for showcasing | Dev, staging, and production *demo accounts* | `data_origin='demo'`, excluded from analytics and model training |
| **Mock data** | Fixtures for automated tests | Test databases only, never production | Factories in `tests/` |
| **Synthetic data** | Generated data for offline experiments, e.g. simulated users | ML experiment storage only | `synthetic` in dataset name and manifest; never presented as real results |

### 13.3 Two kinds of songs

| | Report songs (mainstream) | Playable tracks (Jamendo, demo) |
|---|---|---|
| Identity | MusicBrainz | Provider |
| Plays inside the app | No, opens elsewhere | Yes |
| Mood information | Listener ratings | Listener ratings and our model |
| Used to train the model | No | Through the MTG-Jamendo research dataset, next to DEAM |
| Recommended | V2, once enough ratings exist | MVP |

---

## 14. Success metrics

At private-beta scale (10–30 testers), online metrics are **directional**: report them with sample sizes and confidence intervals, and do not over-interpret them. Offline metrics carry the decisions until there is more data.

| Area | Metric | MVP target (initial hypothesis, recalibrated after M5) |
|---|---|---|
| **North star** | **Weekly satisfied sessions:** sessions started from recommendations in which 50% or more of started tracks weren't skipped within 30 seconds, and with no "didn't fit" rating | Growing week over week during the beta |
| Activation | Time from sign-up to first play | Median under 3 minutes |
| Engagement | Check-ins per active user per week (users with consent) | 3 or more |
| Recommendation (online) | Skip-under-30s rate on recommended tracks vs. Discover/browse plays | Lower than browse |
| Recommendation (online) | "Did this fit?" share of positive answers | 60% or more |
| Recommendation (offline) | Mood-fit error, NDCG@10, coverage, diversity vs. random and popularity | Hybrid beats both on mood-fit and NDCG with CI excluding 0; diversity at least 0.8 × random |
| ML | Emotion model vs. mean baseline (CCC, RMSE), artist-grouped CV | Beats baseline on arousal with CI excluding 0 |
| ML | Tempo accuracy (octave-tolerant) on an annotated benchmark | Reported. Target set after the first measurement |
| Trust | Share of users who open "Why this?" at least once a week | Tracked, no target yet |
| Privacy | Export and delete requests completed within SLA | 100% |
| Engineering | p95 latencies (NFR-PERF-01), error rate under 1%, coverage targets | Met |
| Learning | Each ML module has a written experiment report with a baseline comparison | 100% of MVP modules |

---

## 15. Risks and mitigations

| ID | Risk | Likelihood | Impact | Mitigation | Owner |
|---|---|---|---|---|---|
| R1 | **Music licensing:** no free path to commercial streaming, and many sources are NC-only | High | High | Non-commercial positioning, per-track licence data, provider adapters, legal review before any monetisation, commercial providers evaluated only if the product goes commercial | PO |
| R2 | **Provider policy changes**, e.g. Spotify's 2024–2026 restrictions, or Jamendo terms that may change | High | Medium | No hard dependency on any one provider, adapters, daily availability checks, local demo catalogue fallback | Tech lead |
| R3 | **Catalogue appeal:** CC music lacks familiar artists, which could hurt retention | Medium–High | High | Curate for quality, position as independent discovery, V2 optional library linking for familiar anchors (outbound links only) | PO |
| R4 | **Cold start / no data** for CF and LTR | Certain | Medium | Content + mood first, public-dataset experiments, data thresholds before CF goes live | Tech lead |
| R5 | **Model validity:** weak valence prediction, subjective labels, Western-centric training data | High | Medium | Show uncertainty, label "experimental", grouped CV, model card discloses bias, keep mood-fit weight tunable | ML |
| R6 | **Wellbeing harm or over-claiming:** misread correlations, vulnerable users | Medium | High | Descriptive-only MVP, binding language guidelines, support link, no diagnosis, DPIA, expert review before V2 pattern insights | PO |
| R7 | **Sensitive data breach:** mood data is special-category data | Low–Medium | High | Minimisation, encryption, strict access, no admin access to individual wellbeing data, logging scrub, security review per milestone | Tech lead |
| R8 | **Scope creep for a small team** | High | High | Strict MVP cut, milestone exit criteria, V2/R backlog discipline, roadmap re-plan at each milestone | PO |
| R9 | **LLM risks** (V2): hallucination, cost, data leakage | Medium | Medium | Tool grounding, server-side validation, consent gating, budgets, eval suite | Tech lead |
| R10 | **Audio-analysis errors:** tempo octave errors, key ambiguity | High | Low–Medium | Confidence values, octave-sanity heuristics, benchmark evaluation, show uncertainty | ML |
| R11 | **Rate limits and availability** (MusicBrainz 1 req/s, Jamendo unspecified) | Medium | Low | Offline ingestion with throttling and caching within terms, back-off, a descriptive User-Agent | Tech lead |
| R12 | **Dataset licence constraints:** DEAM BY-NC, MTG-Jamendo NC research only, Essentia models NC | High | Medium | Record licences in dataset manifests and model cards, NC models only while non-commercial, retrain on licensed data if commercialising | ML |
| R13 | **Feedback loops / filter bubbles** | Medium | Medium | MMR diversity, exploration slots, novelty component, coverage monitoring | Tech lead |
| R14 | **Windows development friction** (Essentia has no Windows Python bindings; audio codecs) | High | Low | WSL2 + Docker dev containers, librosa as primary extractor, ffmpeg documented | Tech lead |
| R15 | **Thin reports:** most songs have no ratings at first, and no trustworthy mood estimate exists for mainstream songs (measured in [SPIKE-M1A](docs/experiments/SPIKE-M1A.md)) | High | High | One-tap rating, start testers on a shared song list, honest empty states | Product owner |

---

## 16. Assumptions, constraints and dependencies

**Assumptions** (please confirm; see Section 17)

- A1: The product is **non-commercial** (portfolio, learning, private beta) for the foreseeable future.
- A2: The team is a solo developer, or 1–2 people, working part-time (~15–20 hours a week).
- A3: The private beta has 10–30 invited adult testers, and English-language UI only in the MVP.
- A4: Deployment is to a low-cost cloud region chosen by the product owner. GDPR-aligned practice applies regardless of region.
- A5: The AI companion (V2) uses a hosted LLM API behind an adapter. The default recommendation is in [TECH_STACK.md](TECH_STACK.md).

**Constraints:** provider terms (Jamendo non-commercial, attribution, no offline caching), dataset licences (BY-NC and NC research), and the product owner's preferred stack (React, FastAPI, PostgreSQL, Python ML).

**Dependencies:** Jamendo API availability and a client ID; DEAM and MTG-Jamendo downloads; an optional MusicBrainz service; an email provider for password reset (P1); an LLM provider (V2).

---

## 17. Open questions (decisions needed from the product owner)

| # | Question | Default if unanswered |
|---|---|---|
| Q1 | Is there any **commercial intent** within 12 months? This changes the licensing strategy completely. | Non-commercial |
| Q2 | Team size and weekly time budget? | Solo, ~15–20 h/week (roadmap estimates are based on this) |
| Q3 | Target users' **region(s)**? This affects privacy law, hosting region and support resources. | GDPR-aligned practice; hosting in the EU or the product owner's region |
| Q4 | Minimum age: 18+ (recommended for wellbeing data) or 16+? | 18+ |
| Q5 | Should the private beta include password reset and email verification (needs an email provider), or are invite-only accounts fine at first? | Include as P1 |
| Q6 | LLM provider and monthly budget for the V2 companion? | Decide at V2 kick-off |
| Q7 | Is the product owner willing to apply for a Jamendo API client ID and accept its terms? (Needed in M0.) | Yes |

---

## 18. Release plan summary

See [DEVELOPMENT_ROADMAP.md](DEVELOPMENT_ROADMAP.md).

- **MVP (M0–M7):** foundations and data spike, then catalogue and playback, accounts and privacy, music intelligence, mood and feedback, recommender v1, insights, and finally hardening and beta.
- **V2 (M8–M12):** CF and hybrid, companion, listening arcs, pattern insights, provider expansion.
- **Research tracks (R1–R5)** run alongside.

---

## 19. Glossary

| Term | Meaning |
|---|---|
| **Valence** | How pleasant or unpleasant. For a track, the *perceived* positivity of the music. For a user, their self-reported pleasantness. |
| **Arousal** | Activation or energy level: calm versus excited. |
| **Mood Field** | The 2-D valence × arousal pad used across the UI (circumplex model of affect). |
| **Perceived vs. induced emotion** | Perceived: what emotion the music *expresses*. Induced: what the listener *feels*. DEAM labels perceived emotion, and we never claim induced effects. |
| **MER** | Music Emotion Recognition. |
| **CCC** | Concordance correlation coefficient: agreement between predictions and labels that accounts for both correlation and bias. |
| **Cold start** | Recommending for a user or item with little or no interaction history. |
| **MMR** | Maximal Marginal Relevance: re-ranking that trades relevance against redundancy. |
| **NDCG@K** | Normalised Discounted Cumulative Gain: a ranking quality metric that rewards relevant items near the top. |
| **CC / NC / SA / ND** | Creative Commons licence; NonCommercial; ShareAlike; NoDerivatives. |
| **DPIA** | Data Protection Impact Assessment. |
| **Ephemeral mode** | Mood input used for one request and never stored. |
