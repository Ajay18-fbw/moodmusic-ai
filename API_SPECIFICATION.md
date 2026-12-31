# MoodMusic AI: API Specification

Version 0.1 (draft for approval) · 2026-12-20 · REST/JSON · Base path `/api/v1`

Once implementation starts, the **source of truth is the generated OpenAPI 3.1 document** (`/api/v1/openapi.json`, produced by FastAPI from Pydantic schemas). This document is the design contract it must match. Contract tests in CI compare the two, and any divergence must update this file.

---

## 1. Conventions

| Topic | Convention |
|---|---|
| Transport | HTTPS only. Same-origin with the SPA (`https://app.<domain>/api/v1`), so no CORS is enabled in production. |
| Format | `application/json; charset=utf-8`. Errors use `application/problem+json` (RFC 9457). |
| Naming | `snake_case` JSON fields. Plural resource nouns. |
| IDs | UUID strings for entities. Integer IDs for plays, recommendation items and feedback events. |
| Time | ISO 8601 with offset, always UTC in responses (`2026-12-20T18:04:11Z`). Daily logs use `local_date` (`YYYY-MM-DD`). |
| Versioning | URI major version (`/api/v1`). Additive changes are non-breaking. Breaking changes require `/api/v2` and a deprecation window. |
| Pagination | Cursor-based. `?limit=` (default 20, max 100) and `&cursor=`. Responses have the shape `{"items": [...], "next_cursor": "opaque" \| null}`. |
| Filtering | Explicit query parameters (`from`, `to`, `genre`, `bpm_min` and so on). No generic query language. |
| Auth | `Authorization: Bearer <access_token>` on all endpoints except those marked **public**. |
| Request IDs | Every response includes `X-Request-ID`. A client-supplied value is echoed back if it is a valid UUID. |
| Idempotency (P1) | `Idempotency-Key` header on `POST /plays`, `POST /mood-checkins` and `POST /feedback`. Responses are replayed for 24 hours. This needs an `ops.idempotency_keys` table, added with the implementation. |
| Caching | Public catalogue `GET`s send `ETag` and `Cache-Control: public, max-age=300`. Personal data sends `Cache-Control: no-store`. |

---

## 2. Authentication

### 2.1 Token model

| Token | Form | Lifetime | Storage (client) |
|---|---|---|---|
| Access token | JWT (HS256, `kid` header for key rotation). Claims: `sub` (user id), `sid` (session id), `role`, `iat`, `exp`, `iss`, `aud`. | 15 minutes | **Memory only**, never localStorage |
| Refresh token | Opaque 256-bit random value. Only a SHA-256 hash is stored server-side. | 30 days, rotated on every use | Cookie `mm_refresh`: `HttpOnly; Secure; SameSite=Strict; Path=/api/v1/auth` |

- **Rotation and reuse detection:** each `POST /auth/refresh` invalidates the presented token and issues a new one in the same *family*. If a rotated token is presented again, the whole family is revoked (it may have been stolen), and an `ops.audit_events` row is written with `action='refresh_reuse_detected'`.
- **CSRF:** only the `/auth/refresh` and `/auth/logout` endpoints use the cookie. They require `SameSite=Strict`, an `Origin` header matching the app origin, and the header `X-Requested-With: moodmusic`. All other endpoints use bearer tokens, so CSRF does not apply to them.

### 2.2 Endpoints

#### `POST /auth/register` (public)

```json
// request
{ "email": "sam@example.com", "password": "correct horse battery staple",
  "display_name": "Sam", "timezone": "Europe/London", "age_confirmed": true }
// 201 Created  (+ Set-Cookie: mm_refresh=…)
{ "user": { "id": "0193f1d2-…", "email": "sam@example.com", "display_name": "Sam",
            "timezone": "Europe/London", "onboarding_completed": false },
  "access_token": "eyJ…", "token_type": "Bearer", "expires_in": 900 }
```

Validation: the password must be at least 12 characters, not on the common-password list, and not contain the email's local part. `age_confirmed` must be `true` (18+ during the beta).

> **Enumeration note:** in the MVP an already-registered email returns `409 email-unavailable`, which is rate-limited. When email verification (P1) ships, registration switches to a non-enumerating `202` "check your inbox" flow. See [SECURITY_AND_PRIVACY.md](SECURITY_AND_PRIVACY.md) §3.

#### `POST /auth/login` (public)

`{ "email": "…", "password": "…" }`

- **200:** same shape as register, and sets the cookie.
- **401** `invalid-credentials`: a single generic message for both an unknown email and a wrong password.
- **409** `account-pending-deletion`: the password is right, but the account is in its deletion grace period. The body has `cancel_url` (`POST /auth/deletion/cancel`) and `grace_period_ends`.

#### `POST /auth/refresh` (cookie)

- **200:** same shape as register (so a page load needs one call to know the user), and sets a new cookie.
- **401** `unauthenticated` if the token is missing, expired, revoked or already used.
- **403** `forbidden` if the CSRF checks fail. The same applies to logout.
- A session ends 90 days after sign-in, however often it is renewed.
- A token works once, so browser tabs must take turns. The web app does this with the Web Locks API.

#### `POST /auth/logout` (cookie)

Revokes the session family and clears the cookie. Returns **204**.

#### `POST /auth/deletion/cancel` (public)

`{ "email": "…", "password": "…" }` cancels a pending deletion during the grace period. Returns **200** with tokens and the cookie, like login, and shares its limits. For an account that is not being deleted, it is a plain sign-in.

#### Password reset and email verification (P1)

`POST /auth/password/forgot` `{email}` always returns **202**, whether or not the email exists.

`POST /auth/password/reset` `{token, new_password}` returns **204**. It revokes all sessions.

`POST /auth/email/verify` `{token}` returns **204**.

---

## 3. Errors

All errors use RFC 9457 problem details:

```json
{
  "type": "https://moodmusic.app/problems/consent-required",
  "title": "Consent required",
  "status": 403,
  "detail": "Insights require the 'wellbeing_insights' consent.",
  "instance": "/api/v1/insights/summary",
  "request_id": "0193f1d9-7c1e-7a55-9d1c-4e5d0f6a1b22",
  "purpose": "wellbeing_insights"
}
```

| `type` suffix | Status | When | Extra fields |
|---|---|---|---|
| `validation-error` | 422 | The body or query fails schema or business validation | `errors: [{loc, msg, code}]` |
| `unauthenticated` | 401 | Missing, invalid or expired token | n/a |
| `invalid-credentials` | 401 | Login failed (generic) | n/a |
| `forbidden` | 403 | Authenticated but not allowed (e.g. not the owner, not an admin) | n/a |
| `consent-required` | 403 | The operation needs a consent the user hasn't granted | `purpose` |
| `not-found` | 404 | The resource doesn't exist **or isn't visible to the caller** (no existence leak) | n/a |
| `email-unavailable` | 409 | Registration with an existing email (MVP only) | n/a |
| `account-pending-deletion` | 409 | Login during the deletion grace period | `cancel_url`, `grace_period_ends` |
| `conflict` | 409 | State conflict (e.g. a concurrent playlist edit) | n/a |
| `payload-too-large` | 413 | Body over its limit (default 64 KB) | n/a |
| `rate-limited` | 429 | Rate limit hit | `Retry-After` header |
| `provider-unavailable` | 503 | An upstream provider failed and there is no fallback | `provider`, `reason`, `Retry-After` header |
| `service-unavailable` | 503 | The service is not ready (e.g. database unreachable or migrations pending); returned by `/readyz` | `checks` |
| `internal` | 500 | Unhandled error. The detail is generic, and `request_id` is for support. | n/a |

Internal exception text, stack traces and SQL are **never** included in responses.

---

## 4. Endpoint catalogue

**Auth column:** P = public, U = user, A = admin, C(purpose) = user plus that consent.
**Rel column:** MVP, P1 or V2.

### 4.1 Identity, preferences, consents and privacy

| Method | Path | Auth | Rel | Purpose |
|---|---|---|---|---|
| GET | `/me` | U | MVP | Profile + onboarding state |
| PATCH | `/me` | U | MVP | Update display name, timezone |
| PUT | `/me/password` | U | MVP | Change password (needs the current password; revokes other sessions) |
| GET / PUT | `/me/preferences` | U | MVP | Discovery level, default goal, explicit filter, favourite and blocked genres |
| GET | `/me/consents` | U | MVP | Current state of every consent purpose + policy version |
| PUT | `/me/consents/{purpose}` | U | MVP | Grant or withdraw (`{"granted": bool}`) |
| POST | `/me/onboarding` | U | MVP | Save the privacy choices of the welcome screen; marks onboarding complete |
| GET | `/onboarding/taste-grid` | U | MVP | ~24 playable tracks sampled across the Mood Field and genres |
| POST | `/me/onboarding/taste` | U | MVP | Submit genres + liked track IDs (needs mood data on tracks, so it comes later) |
| POST | `/me/export` | U | MVP | Everything stored about the user, as a JSON file |
| GET | `/schemas/export-v1.json` | P | MVP | JSON Schema of that file |
| DELETE | `/me/wellbeing` | U | MVP | Delete all check-ins and daily logs (hard delete) |
| DELETE | `/me` | U | MVP | Request account deletion (`{"password": "…"}`) → `202` |

### 4.2 Catalogue and discovery

| Method | Path | Auth | Rel | Purpose |
|---|---|---|---|---|
| GET | `/search?q=&limit=&cursor=` | U | MVP | Typo-tolerant track search over title, artist, album, genres and tags. Later: `types=artist,album` |
| GET | `/tracks/{id}` | U | MVP | Track metadata, artists, album, licence, attribution, `playable` |
| GET | `/tracks/{id}/intelligence` | U | MVP | Features, emotion prediction, provenance, percentiles, explainers |
| GET | `/tracks/{id}/similar?limit=10` | U | MVP | Content-KNN neighbours with per-feature similarity breakdown |
| GET | `/artists/{id}` · `/artists/{id}/tracks` | U | MVP | Artist page data |
| GET | `/albums/{id}` · `/albums/{id}/tracks` | U | MVP | Album page data |
| GET | `/browse/genres` · `/browse/tags?category=` | U | MVP | Genres and tags with their number of playable tracks |
| GET | `/browse/mood-regions` | U | MVP | Named Mood Field regions with bounds |
| GET | `/browse/tracks?genre=&tag=&mood_region=&bpm_min=&bpm_max=&key=&mode=&cursor=` | U | MVP | Filtered browse. Built so far: `genre` and `tag` |

> **Built in M1b:** everything above except `intelligence`, `similar` and `mood-regions`. Lists hold playable tracks only (`limit` 1 to 100).

#### Song reports (M1a)

Mainstream songs identified through MusicBrainz ([ADR-011](docs/adr/0011-song-reports-musicbrainz-jamendo.md)), separate from the playable catalogue above.

| Method | Path | Auth | Rel | Purpose |
|---|---|---|---|---|
| GET | `/songs/search?q=&limit=` | U | MVP | Search any song by title and/or artist |
| GET | `/songs/suggestions?q=&limit=` | U | MVP | Songs to offer while somebody types |
| GET | `/songs/{mbid}/report` | U | MVP | Facts with their sources, the listener mood summary, and your own rating |
| PUT / DELETE | `/songs/{mbid}/mood-rating` | U | MVP | Rate the song's mood in one tap, or take the rating back |
| GET | `/songs/{mbid}/videos` | U | MVP | YouTube videos that may play the song. Ask only when somebody presses Play |

> On a local copy, `MM_DEV_OPEN_CATALOGUE=true` opens these, the catalogue (4.2) and playback (4.3) without sign-in. It is refused in staging and production, and rating always needs an account.

### 4.3 Playback and plays

| Method | Path | Auth | Rel | Purpose |
|---|---|---|---|---|
| GET | `/tracks/{id}/playback?refresh=` | U | MVP | Resolve a playable source (stream or unavailable; embed in V2) |
| POST | `/plays` | U | MVP | Log a play start |
| PATCH | `/plays/{id}` | U | MVP | Progress or end (`ms_played`, `end_reason`) |

### 4.4 Mood (self-report)

| Method | Path | Auth | Rel | Purpose |
|---|---|---|---|---|
| POST | `/mood-checkins` | C(mood_tracking) | MVP | Store a check-in |
| GET | `/mood-checkins?from=&to=&cursor=` | U | MVP | List own check-ins |
| GET / DELETE | `/mood-checkins/{id}` | U | MVP | Read or hard-delete one check-in |
| PATCH | `/mood-checkins/{id}` | C(mood_tracking) | MVP | Correct a check-in |
| GET | `/mood-checkins/options` | U | MVP | Whether this server can save notes |
| PUT | `/daily-logs/{local_date}` | C(mood_tracking) | P1 | Upsert the daily sleep, energy and focus log |
| GET | `/daily-logs?from=&to=` | U | P1 | List |
| DELETE | `/daily-logs/{local_date}` | U | P1 | Hard delete |

### 4.5 Recommendations and explanations

| Method | Path | Auth | Rel | Purpose |
|---|---|---|---|---|
| POST | `/recommendations` | U | MVP | Generate a ranked list for a context |
| GET | `/recommendations/{request_id}` | U | MVP | Re-fetch a previous result (owner only) |
| GET | `/recommendation-items/{item_id}/explanation` | U | MVP | Detailed explanation from the stored trace |
| POST | `/recommendations/{request_id}/playlist` | U | MVP | Save as a generated playlist |

### 4.6 Feedback, library, playlists and history

| Method | Path | Auth | Rel | Purpose |
|---|---|---|---|---|
| GET | `/me/marks` | U | MVP | The IDs of everything liked, disliked and saved, so that each track and song in the app can show its state |
| GET | `/me/ratings?rating=like\|dislike&cursor=` | U | MVP | Liked or disliked tracks and songs |
| PUT / DELETE | `/me/ratings/{kind}/{id}` | U | MVP | Like, dislike (`{"rating": "like"}`) or take either back |
| GET | `/me/library?cursor=` | U | MVP | Saved tracks and songs |
| PUT / DELETE | `/me/library/{kind}/{id}` | U | MVP | Save or unsave |
| GET / POST | `/playlists` | U | MVP | List own playlists / create, with first `items` if wanted |
| GET / PATCH / DELETE | `/playlists/{id}` | U | MVP | Read with its items, rename/describe, delete |
| POST | `/playlists/{id}/items` | U | MVP | Add at the end (`{"items": [{"kind": "track", "id": "…"}]}`) |
| PUT | `/playlists/{id}/items/order` | U | MVP | Replace the order (`{"items": [...]}`) |
| DELETE | `/playlists/{id}/items/{kind}/{id}` | U | MVP | Remove one |
| POST | `/feedback` | U | M5 | Planned with recommendations: not_for_me with a reason, fit_rating (P1) |
| GET | `/me/history?from=&to=&filter=completed\|skipped&cursor=` | U | MVP | Play history |
| DELETE | `/me/history/{play_id}` · `/me/history` | U | MVP | Delete one entry / all history |

- `kind` is `track` (a catalogue track, by our ID) or `song` (a song whose report was opened, by its MusicBrainz ID). Lists answer `{"track": {…}, "song": null}` or `{"track": null, "song": {"mbid", "title", "artist"}}`. If MusicBrainz merges two songs, both IDs mean the same one.
- Likes and saves are `PUT`/`DELETE`, so repeating one changes nothing. Every real change also adds a row to the feedback log.
- A track or song is in a playlist at most once. Adding it again answers `{"added": 0}`, and items are removed by ID, because a position can shift under a second tab.
- The new order must name exactly the items that `GET /playlists/{id}` shows. Otherwise the playlist has changed and the answer is 409.
- Tracks that have left the catalogue are not listed. A playlist counts them in `missing_count`.
- A user has at most 200 playlists of at most 500 items, added at most 100 at a time (409 beyond that). Another user's playlist is a 404.

### 4.7 Insights

| Method | Path | Auth | Rel | Purpose |
|---|---|---|---|---|
| GET | `/insights/summary?period=7d\|30d\|90d` | C(wellbeing_insights) | MVP | Headline cards + sufficiency state |
| GET | `/insights/mood-trends?period=&metrics=valence,arousal,energy,stress,focus` | C(wellbeing_insights) | MVP | Daily series + rolling 7-day mean |
| GET | `/insights/listening?period=` | U | MVP | Listening summary (minutes, top artists/tags, Mood Field distribution, time-of-day) |
| GET | `/insights/overlay?period=` | C(wellbeing_insights) | P1 | Check-ins and listening on one timeline |
| GET | `/insights/patterns?period=` | C(wellbeing_insights) | V2 | Statistical pattern insights with CIs |

> `/insights/listening` uses only listening data, so it needs no wellbeing consent.

### 4.8 Admin (aggregate-only, k ≥ 5)

| Method | Path | Auth | Rel | Purpose |
|---|---|---|---|---|
| GET | `/admin/catalog/health` | A | P1 | Playable coverage, feature coverage, source status counts, last ingestion runs |
| GET | `/admin/models` | A | P1 | Model versions, stages, metrics, licence constraints |
| GET | `/admin/recommendations/metrics?algorithm_version=&from=&to=` | A | P1 | Online metrics with sample sizes + 95% CIs |
| GET | `/admin/jobs?job_name=&limit=` | A | P1 | Recent job runs |

### 4.9 V2

| Method | Path | Auth | Purpose |
|---|---|---|---|
| POST / GET | `/companion/conversations` | U | Create / list |
| GET / DELETE | `/companion/conversations/{id}` | U | Read / delete |
| POST | `/companion/conversations/{id}/messages` | U (+C(companion_personal_context) for personal tools) | Send a message. The response is an SSE stream (`text/event-stream`) of `delta`, `tool_status`, `track_cards` and `done` events. |
| POST | `/journeys` | U | Build a listening arc (`start`, `target`, `duration_min`) |

### 4.10 Operational (public)

| Method | Path | Purpose |
|---|---|---|
| GET | `/healthz` | Liveness: the process is up |
| GET | `/readyz` | Readiness: DB reachable and migrations at head (since M0); catalogue matrix loaded (once the recommender ships) |
| GET | `/version` | API version, git SHA and API major version (since M0); algorithm and production model versions are added when they exist (no secrets) |

---

## 5. Key request and response examples

### 5.1 Search

`GET /api/v1/search?q=slow%20harbor&limit=1` (`q` 1 to 120 characters)

```json
{
  "items": [
    {
      "id": "0193a0c4-5b7e-7c1d-8e1f-2a3b4c5d6e7f",
      "title": "Slow Harbour",
      "artists": [{ "id": "0193a0c4-…", "name": "Lumen Fields" }],
      "album": { "id": "0193a0c4-…", "title": "Tides" },
      "image_url": "https://usercontent.jamendo.com?type=album&id=…&width=300",
      "duration_ms": 214000,
      "release_date": "2020-05-01",
      "playable": true,
      "attribution": {
        "text": "\"Slow Harbour\" by Lumen Fields, licensed CC BY-SA 4.0, via Jamendo",
        "provider": "Jamendo",
        "source_page_url": "https://www.jamendo.com/track/…",
        "license": { "code": "CC-BY-SA-4.0", "label": "CC BY-SA 4.0", "url": "https://creativecommons.org/licenses/by-sa/4.0/" }
      }
    }
  ],
  "next_cursor": "bzE="
}
```

Every track in every response has this shape, so a track never appears without its credit and licence. Browse, artist and album lists use the same page shape. `mood_glyph` is added with the intelligence pipeline (M3).

### 5.2 Track intelligence

`GET /api/v1/tracks/{id}/intelligence`

```json
{
  "track_id": "0193a0c4-5b7e-7c1d-8e1f-2a3b4c5d6e7f",
  "features": {
    "tempo_bpm":    { "value": 92.3, "confidence": 0.81, "source": "measured",  "percentile": 34 },
    "key":          { "value": "A minor", "confidence": 0.64, "source": "measured" },
    "loudness_lufs":{ "value": -11.2, "source": "measured", "percentile": 41 },
    "energy":       { "value": 0.38, "source": "heuristic", "percentile": 29 },
    "danceability": { "value": 0.44, "source": "heuristic", "percentile": 47 },
    "brightness":   { "value": 0.35, "source": "heuristic", "percentile": 38 }
  },
  "emotion": {
    "valence": { "value": -0.18, "std": 0.27 },
    "arousal": { "value": -0.41, "std": 0.19 },
    "quadrant": "low_arousal_negative_valence",
    "label": "predicted perceived emotion (experimental)",
    "confidence_label": "low",
    "model": { "name": "emotion_va", "version": "1.0.0", "model_card_url": "/docs/model-cards/emotion_va-1.0.0" }
  },
  "provenance": {
    "feature_set_version": "v1", "extractor": "librosa", "extractor_version": "0.11.x",
    "analysed_seconds": 180.0, "computed_at": "2026-12-28T10:00:00Z"
  },
  "explainers": {
    "tempo_bpm": "Beats per minute: how fast the pulse feels. Estimators sometimes pick half or double the felt tempo.",
    "energy": "Our heuristic combining loudness, onset density and spectral flux. Not equivalent to any other service's 'energy'."
  }
}
```

### 5.3 Playback source

`GET /api/v1/tracks/{id}/playback`

```json
{
  "kind": "stream",
  "url": "https://…provider-stream-url…",
  "mime": "audio/mpeg",
  "attribution": { "text": "…", "provider": "Jamendo", "source_page_url": "…", "license": { "code": "…", "label": "…", "url": "…" } }
}
```

The other shape is `{"kind": "unavailable", "reason": "source_removed" | "provider_down" | "not_configured"}`. All of these are `200`; an unknown track is `404`. V2 adds `{"kind": "embed", …}`.

- **No expiry time:** Jamendo does not say how long an address works. The API reuses one for up to 10 minutes. If the browser cannot play it, the client asks once more with `?refresh=true`, which skips the reused address.
- **`source_removed`:** the provider no longer offers the track. The API also marks the source `unavailable`, so the track leaves search and browse. The client moves on to the next track after 3 seconds.
- **`provider_down` and `not_configured`** would hit the next track as well, so the client stops and says why.

### 5.4 Play logging and history

```json
// POST /api/v1/plays   body: { "track_id": "0193a0c4-…" }  or  { "song_mbid": "…" }   → 201
{ "id": 551203, "started_at": "2026-12-20T18:10:02Z" }

// PATCH /api/v1/plays/551203   → 204
{ "ms_played": 12000, "end_reason": "skipped" }

// GET /api/v1/me/history?from=2026-12-20T00:00:00Z&to=…&filter=completed&cursor=…&limit=50
{ "items": [{ "id": 551203, "started_at": "…", "ms_played": 12000, "end_reason": "skipped",
              "completed": false, "track": { …Track… }, "song": null }],
  "next_cursor": "551150" }
```

- **The server** looks up the provider and the length. The client cannot set them.
- **`ms_played`** is what was heard, without the parts jumped over. It never goes down, so late or repeated reports do no harm. The web app reports every 30 seconds, at the end, and when the page closes.
- **`end_reason`:** `completed` (reached the end), `skipped` (another track was started), `stopped` (page closed), `error`. Null while playing, or if the end was never reported.
- **`completed`** means that at least 80% was heard, however it ended. `filter=skipped` leaves those out.
- **Songs on YouTube** have a start time only, because we do not measure anything in YouTube's player.
- **`track` is null** if it has left the catalogue.
- `from` and `to` need a time zone; `to` is not included. The recommendation a play came from is added with recommendations (M5).

### 5.5 Mood check-in

```json
// POST /api/v1/mood-checkins
{
  "valence": -0.2, "arousal": 0.5,
  "energy": 3, "stress": 4, "focus": 2,
  "labels": ["tense", "restless"],
  "note": "Deadline tomorrow",
  "desired": { "goal": "focus", "valence": 0.2, "arousal": -0.1 },
  "activity": "studying"
}
// 201
{ "id": "0193f2b0-…", "created_at": "2026-12-20T18:09:40Z", "is_note_unreadable": false, …all fields above }
```

- Only `valence` and `arousal` are required. `desired` holds a goal, a point (both values), or both.
- `PATCH` changes only the fields that are sent. Null clears a field, except for `valence` and `arousal`; `desired` is replaced as a whole. It stores something new, so it needs the consent as well. Reading and deleting do not.
- `GET /mood-checkins` answers with `items` in this shape, newest first, and `next_cursor`. `from` and `to` need a time zone; `to` is not included.
- Notes are encrypted with `MM_NOTES_KEY`. Without it, `options` answers `{"can_save_notes": false}` and a check-in with a note gets **503**. If the key of an old note is gone, `note` is null and `is_note_unreadable` is true.

Without `mood_tracking` consent this returns **403** `consent-required` (`purpose: "mood_tracking"`). The client should then send the mood **inline** in `POST /recommendations` (ephemeral mode, below).

### 5.6 Recommendations

```json
// POST /api/v1/recommendations
{
  "goal": "focus",
  "mood": {                                   // exactly one of: checkin_id | inline | omitted
    "checkin_id": "0193f2b0-…"
    // or "inline": { "valence": -0.2, "arousal": 0.5, "desired_valence": 0.2, "desired_arousal": -0.1 }
  },
  "seed_track_ids": [],
  "discovery_level": 40,                      // optional override of preference
  "limit": 20
}
```

```json
// 200
{
  "request_id": "0193f2b1-…",
  "algorithm_version": "hybrid-1.0.0",
  "context": { "goal": "focus", "target": { "valence": 0.2, "arousal": -0.1 }, "mood_source": "stored_checkin" },
  "items": [
    {
      "item_id": 88123,
      "rank": 1,
      "track": { "id": "0193a0c4-…", "title": "Slow Harbour", "artists": [{"name": "Lumen Fields"}],
                 "duration_ms": 214000, "playable": true,
                 "mood_glyph": { "valence": 0.12, "arousal": -0.15, "source": "predicted" } },
      "score": 0.819,
      "why": [
        { "code": "mood_fit_high", "text": "Close to the calm, slightly positive state you asked for" },
        { "code": "goal_focus_instrumental", "text": "Steady tempo (88 BPM) and few vocals suit focus" },
        { "code": "similar_to_liked", "text": "Sounds like \"Night Tram\", which you liked" }
      ],
      "is_exploration": false
    }
  ],
  "notices": []
}
```

- With `mood.inline` (ephemeral mode), the inline values are used for this request only. They are **not** stored in `reco.recommendation_requests` (`mood_source: "ephemeral"`, targets NULL), and they are never logged.
- `notices` can include `{"code": "cold_start", "text": "Recommendations will get more personal as you like or skip tracks."}` or `{"code": "limited_catalogue", …}`.

### 5.7 Explanation detail

`GET /api/v1/recommendation-items/88123/explanation`

```json
{
  "item_id": 88123,
  "algorithm_version": "hybrid-1.0.0",
  "score": 0.819,
  "components": [
    { "name": "mood_fit",   "score": 0.91, "base_weight": 0.35, "weight": 0.422, "contribution": 0.384,
      "detail": { "target": [0.2, -0.1], "track": [0.12, -0.15], "track_std": [0.10, 0.08],
                  "distance": 0.094, "uncertainty_factor": 0.94 } },
    { "name": "taste",      "score": 0.71, "base_weight": 0.25, "weight": 0.301, "contribution": 0.214,
      "detail": { "cold_start_alpha": 0.75,
                  "top_positive_neighbours": [{ "track_id": "0193…", "title": "Night Tram", "similarity": 0.88 }] } },
    { "name": "context",    "score": 0.80, "base_weight": 0.15, "weight": 0.181, "contribution": 0.145,
      "detail": { "rules": { "tempo_in_focus_band": 0.9, "instrumental_tag": 1.0, "low_dynamics": 0.6, "energy_band": 0.7 } } },
    { "name": "novelty",    "score": 0.80, "base_weight": 0.10, "weight": 0.096, "contribution": 0.077,
      "detail": { "artist_new_to_user": true, "discovery_level": 40 } },
    { "name": "similarity", "score": null, "base_weight": 0.15, "weight": 0.0, "contribution": 0.0,
      "detail": { "reason": "no seed tracks; weight redistributed to other components" } },
    { "name": "penalty",    "score": 0.00, "base_weight": 0.30, "weight": -0.30, "contribution": 0.0, "detail": {} }
  ],
  "note": "Scores are combined with tunable weights. These weights are hypotheses we test, not established facts."
}
```

`weight` is the **effective** weight after discovery scaling, removal of unavailable components and renormalisation. `contribution = weight × score`, and the contributions sum to `score`. This is the worked example in [RECOMMENDATION_ENGINE.md](RECOMMENDATION_ENGINE.md) §5.7. The values come straight from `reco.recommendation_items.components` and `contributions`. Nothing is recomputed or invented ([RECOMMENDATION_ENGINE.md](RECOMMENDATION_ENGINE.md) §8).

### 5.8 Feedback (planned, M5)

```json
// POST /api/v1/feedback
{ "track_id": "0193a0c4-…", "type": "not_for_me", "reason": "too_energetic",
  "recommendation_item_id": 88124, "play_id": 551204 }
// 201
{ "id": 99001, "applied": { "rating_state": "dislike", "session_penalty": true, "taste_profile_updated": true } }
```

### 5.9 Insights summary

`GET /api/v1/insights/summary?period=30d`

```json
{
  "period": { "from": "2026-11-20", "to": "2026-12-20", "timezone": "Europe/London" },
  "sufficiency": { "checkins": 18, "days_with_checkins": 14, "minimum_for_trends": 5, "trends_available": true,
                   "minimum_for_patterns": 14, "patterns_available": false },
  "cards": [
    { "code": "avg_mood", "title": "Your check-ins this month",
      "text": "Your average valence was slightly positive (0.18) and arousal moderate (0.05).",
      "values": { "valence_mean": 0.18, "arousal_mean": 0.05, "n": 18 } },
    { "code": "listening_minutes", "title": "Listening", "text": "You listened for 23.4 hours across 41 sessions.",
      "values": { "minutes": 1404, "sessions": 41 } }
  ],
  "caveat": "These are patterns in your own data, not proof that one thing causes another.",
  "support_link": { "text": "Need support?", "url": "/support" }
}
```

With too little data: `"trends_available": false`, and a card with `"code": "need_more_data"`, `"text": "Check in on a few more days to see trends (5 needed)."`

### 5.10 Consents

```json
// GET /api/v1/me/consents
{ "policy_version": "privacy-2026-12",
  "consents": [{ "purpose": "mood_tracking", "granted": false, "decided_at": null, "delete_after": null }, …] }
// PUT /api/v1/me/consents/mood_tracking   body: { "granted": true }   → 200
{ "purpose": "mood_tracking", "granted": true, "decided_at": "2026-12-30T08:00:00Z", "delete_after": null }
// POST /api/v1/me/onboarding   → 200, the user with "onboarding_completed": true
{ "consents": { "mood_tracking": false, "wellbeing_insights": false, "product_analytics": false } }
```

- `decided_at: null` means that the user was never asked, which counts as no.
- The welcome screen must send all three answers, so that each no is recorded. V2 and research purposes are refused with 422 until users are asked about them.
- Withdrawing `mood_tracking` stops the storing at once, and `delete_after` says when the stored check-ins will be deleted (30 days later). Granting it again before then keeps them. For the other purposes `delete_after` is always null.

### 5.11 Export and deletion

```json
// POST /api/v1/me/export         → 200, Content-Disposition: attachment
{ "schema_version": 1, "exported_at": "2026-12-27T18:30:00Z",
  "profile": { "id": "0193f1d2-…", "email": "sam@example.com", "display_name": "Sam", … },
  "consents": [{ "purpose": "mood_tracking", "granted": false, "policy_version": "…", "decided_at": "…" }],
  "sign_ins": [{ "device": "Firefox on Windows", "signed_in_at": "…", "last_renewed_at": "…",
                 "expires_at": "…", "ended_at": null, "end_reason": null }],
  "song_mood_ratings": [{ "song_mbid": "…", "title": "…", "artist": "…", "mood": "calm",
                          "rated_at": "…", "changed_at": "…" }],
  "track_ratings": [{ "kind": "track", "title": "…", "artist": "…", "at": "…", "rating": "like" }],
  "track_feedback": [{ "kind": "track", "title": "…", "artist": "…", "at": "…", "type": "unlike" }],
  "saved_tracks": [{ "kind": "track", "title": "…", "artist": "…", "at": "…" }],
  "playlists": [{ "name": "…", "description": null, …, "tracks": [{ "kind": "song", "title": "…", "artist": "…", "at": "…" }] }],
  "plays": [{ "title": "…", "artist": "…", "source": "jamendo", "started_at": "…", "ms_played": 12000, … }],
  "mood_checkins": [{ …as in §5.5, with readable notes }],
  "privacy_requests": [], "security_events": [{ "action": "login_success", "happened_at": "…" }] }

// DELETE /api/v1/me   body: { "password": "…" }   → 202, clears the cookie
{ "status": "pending_deletion", "grace_period_ends": "2027-01-03T18:31:00Z" }
```

- The export is built while the caller waits, because it is small. If it ever takes seconds, it moves to a background job with a download link. Its JSON Schema is public at `GET /schemas/export-v1.json`.
- A wrong password on `DELETE /me` is a **422** on `password` with code `wrong_password`. A 401 would mean that the session has ended.
- After `DELETE /me`, every session is over and sign-in answers 409. The hourly purge deletes the account once the grace period is over. Until that has happened, `POST /auth/deletion/cancel` still works.

---

### 5.12 Song search and report

`GET /api/v1/songs/search?q=tum%20hi%20ho%20arijit&limit=10` (`q` 1 to 120 characters, `limit` 1 to 25, no paging)

```json
{
  "items": [
    {
      "mbid": "3f1c…", "title": "Tum Hi Ho", "artist": "Arijit Singh",
      "artists": [{ "mbid": "ed3f…", "name": "Arijit Singh" }],
      "version": null, "album": "Aashiqui 2", "first_release_year": 2013,
      "source": { "name": "musicbrainz", "label": "MusicBrainz",
                  "url": "https://musicbrainz.org/recording/3f1c…",
                  "retrieved_at": "2026-12-22T12:00:00Z" }
    }
  ],
  "freshness": "live", "retrieved_at": "2026-12-22T12:00:00Z", "notice": null
}
```

`GET /api/v1/songs/suggestions?q=tum%20h&limit=6` (`limit` 1 to 10)

```json
{ "items": [{ "mbid": "3f1c…", "title": "Tum Hi Ho", "artist": "Arijit Singh" }] }
```

Suggestions never wait for MusicBrainz. They come from the local search file; without one, only songs that were found before are offered. The last word may be unfinished.

`GET /api/v1/songs/{mbid}/report`

```json
{
  "mbid": "3f1c…", "artists": [{ "mbid": "ed3f…", "name": "Arijit Singh" }], "version": null,
  "facts": {
    "title": { "status": "known", "value": "Tum Hi Ho", "message": null,
               "source": { "name": "musicbrainz", "label": "MusicBrainz", "url": "…", "retrieved_at": "…" } },
    "artist": { "…": "same shape" },
    "album": { "status": "not_enough_data", "value": null, "message": "not enough data yet", "source": null },
    "first_release_year": { "…": "same shape, integer value" },
    "duration_ms": { "…": "same shape, integer value" }
  },
  "listener_mood": { "status": "not_enough_data", "message": "not enough data yet",
                     "rating_count": 2, "min_ratings": 5, "moods": [] },
  "your_mood_rating": "calm",
  "freshness": "cached", "notice": null
}
```

- **No invented values.** A missing fact is `not_enough_data`. No AcousticBrainz estimate is returned.
- **`listener_mood`** becomes `known` at `min_ratings` ratings. `moods` then lists all four moods: `[{"mood": "calm", "count": 3}, …]`. Below that only the number of ratings is given. Demo accounts are not counted.
- **`your_mood_rating`** is `happy`, `sad`, `calm`, `energetic` or `null`. It is `null` without sign-in.
- **`album`** is the earliest official album or EP. Compilations and DJ mixes do not count. A song released only as a single has no album.
- **`mbid`** can differ from the requested one when MusicBrainz merged two recordings.
- **`freshness`** is `live`, `cached` (searches 7 days, songs 30 days) or `stale`.
- **Local search file:** when the server has one (`MM_SONG_INDEX`), searches use it instead of MusicBrainz. Results are ranked by popularity and forgive misspellings. `retrieved_at` is then the date of the file's data, and `album`, `first_release_year` and `artists` are empty in search results; the report fills them in.
- **When MusicBrainz is down:** stored data is returned as `stale` with a `notice` (`code: "provider_unavailable"`). With nothing stored, the answer is `503 provider-unavailable` with `provider: "musicbrainz"`, `reason` (`busy`, `unavailable` or `not_configured`) and usually `Retry-After`.

`PUT /api/v1/songs/{mbid}/mood-rating` with `{ "mood": "calm" }`, or `DELETE` on the same path

```json
{ "your_mood_rating": "calm", "listener_mood": { "…": "same shape as in the report" } }
```

- One rating per user and song; a new one replaces it. It describes the song, never the user's own mood ([ADR-007](docs/adr/0007-self-reported-mood-only.md)).
- **404** if nobody has searched for the song or opened its report yet.
- Ratings of recordings that MusicBrainz merged count together, once per listener.

### 5.13 Videos for a song

`GET /api/v1/songs/{mbid}/videos` ([ADR-012](docs/adr/0012-youtube-player-for-songs.md))

```json
{
  "kind": "videos",
  "items": [
    { "video_id": "…", "title": "Example Singer - Example Song | Official", "channel": "Example Label", "duration_ms": 261000 }
  ]
}
```

At most 5 videos, all open to embedding. A matching title and length come first, otherwise it is YouTube's order. The other shape is `{"kind": "unavailable", "reason": "not_found" | "quota_used_up" | "provider_down" | "not_configured"}`. Both are `200`; an unknown song is `404`.

---

## 6. Rate limits

These are in-process for the MVP's single instance and become Redis-backed when scaled. A 429 carries `Retry-After`; `RateLimit-*` headers (IETF draft) are not sent yet. **Built so far:** login, register, refresh, song mood ratings, plays, check-ins, export, consent changes and the password check of `DELETE /me`. Behind a reverse proxy, run uvicorn with `--proxy-headers` and `--forwarded-allow-ips`, or all users share one IP.

| Scope | Limit |
|---|---|
| `POST /auth/login` | 5/min per IP+email, 30/hour per IP. After 5 failures in a row on one account, growing waits up to 60 seconds, from any IP |
| `POST /auth/register` | 5/hour per IP |
| `POST /auth/refresh` | 30/min per session |
| `POST /auth/password/forgot` (P1) | 3/hour per email, 10/hour per IP |
| `POST /recommendations` | 30/min per user |
| `GET /search` | 60/min per user |
| Likes and saves (together), playlist changes, song mood ratings, `POST /plays`, `PATCH /plays/*` | 240/min per user |
| `POST /mood-checkins`, `PATCH /mood-checkins/*` | 60/min per user |
| `POST /me/export` | 3/day per user |
| `PUT /me/consents/*`, `POST /me/onboarding` | 30/min per user |
| `DELETE /me` | 5/min per user, and the growing waits of login |
| Companion messages (V2) | Configurable daily cap per user (default 50) + token budget |
| Default (others) | 300/min per user |

**MusicBrainz:** all requests of the app share one queue with at least 1.1 seconds between them. A request that would wait more than 8 seconds gets `503` with `reason: "busy"`. After 5 failed calls in 60 seconds, calls stop for 30 seconds.

**YouTube:** Google allows 100 searches a day for the whole app. One song costs one search, then none for 28 days.

---

## 7. Payload limits and validation highlights

- Request body: 64 KB maximum by default, and 4 KB for check-ins.
- `note` is at most 500 characters. Playlist `name` is 1–100 characters and `description` at most 500.
- `limit` maximum: 100 for lists, 50 for recommendations.
- Valence and arousal must be in [−1, 1]. Likert scales must be in [1, 5]. Goals and labels must be enum members.
- `seed_track_ids` may hold at most 5 entries, and each must be a playable track.
- Unknown fields are **rejected** (`extra="forbid"`) on all request models.

---

## 8. Client generation and contract testing

- The front end generates TypeScript types from OpenAPI (`openapi-typescript`) and uses a thin typed fetch wrapper plus TanStack Query hooks.
- CI runs:
  1. schema snapshot diff, which fails on unreviewed breaking changes,
  2. schemathesis-style property tests on the OpenAPI document against a seeded test database,
  3. contract tests asserting licence and attribution fields on every playable track response, and the problem-details shape on errors.
