# MoodMusic AI: Security and Privacy

Version 0.1 (draft for approval) · 2026-12-20 · Engineering policy, **not legal advice**. A legal review and a DPIA are required before any public launch.

---

## 1. Scope and principles

MoodMusic AI processes **self-reported mood, stress, focus, energy and sleep data**. Under GDPR-style laws this is very likely to count as *data concerning health*, a special category that needs explicit consent and heightened protection. We therefore design to that standard **regardless of the deployment region**.

**Principles**

1. **Minimise.** Collect only what a feature needs, and make sensitive features opt-in.
2. **Consent is granular, informed, revocable and logged.** Declining never breaks the core product (ephemeral mode).
3. **Protect by default:** encryption in transit and at rest, field-level encryption for free text, least-privilege access, and no admin access to individual wellbeing data.
4. **Users control their data:** export, deletion of specific items, deletion of all wellbeing data, and account deletion.
5. **No surprises:** no third-party trackers or ads, and plain-language notices.
6. **Security is continuous:** automated scanning in CI, a review at every milestone, and tested incident response.

---

## 2. Data classification and threat model

### 2.1 Classification

| Class | Examples | Handling |
|---|---|---|
| **Public** | Catalogue metadata, licences, aggregate model metrics | Cacheable. No restrictions beyond provider terms. |
| **Internal** | Job runs, feature flags, algorithm configuration | Authenticated admin access only |
| **Personal** | Email, display name, timezone, preferences, plays, feedback, playlists, recommendation history | Owner-only access. Encrypted at rest. Exportable and deletable. |
| **Sensitive: wellbeing** | Mood check-ins, notes, daily sleep/energy/focus logs, post-session ratings tied to mood, insights output | Opt-in consent. Restricted schema and role. Notes field-encrypted. Never in logs. Never visible to admins. Deleted on withdrawal (+30 days). |
| **Secrets** | Password hashes, refresh-token hashes, signing keys, encryption keys, API keys | Never logged or exported. Keys live in the secret store and are rotated. |

### 2.2 Threat model (STRIDE)

| Threat | Example | Mitigations |
|---|---|---|
| **Spoofing** | Credential stuffing, stolen refresh token | Argon2id; login rate limits per IP+account; generic login errors; refresh rotation with reuse detection (family revoke); optional breached-password check (P2); TOTP MFA (V2) |
| **Tampering** | Forged JWT, mass assignment, manipulated IDs | Signed JWTs with `kid`; `extra="forbid"` on all request models; server-side ownership checks; enum and range validation |
| **Repudiation** | "I didn't withdraw consent" | Append-only consent ledger; `ops.audit_events` for security-relevant actions |
| **Information disclosure** | IDOR on check-ins, mood values leaking into logs, database breach, admin snooping, LLM data leakage | Automated IDOR test suite; log scrubbing with tests; field-level encryption of notes; minimisation; aggregate-only admin views (k ≥ 5); consent-gated, minimised LLM context (V2) |
| **Denial of service** | Request floods, giant payloads, provider outages | Rate limits; payload caps; timeouts and circuit breakers; CDN for static assets |
| **Elevation of privilege** | A user reaching admin routes | A separate admin router with a role dependency; deny by default; role changes only by migration or CLI; audit on admin access |
| **Supply chain** | A malicious or vulnerable dependency | Lockfiles; Renovate; pip-audit, pnpm audit, Trivy; minimal images; no unpinned `latest` tags |
| **Prompt injection (V2)** | Instructions hidden in a track title, tag or bio, reaching the LLM | Treat catalogue text as data with delimiters; tools have no destructive powers; side effects need user confirmation; output validated server-side |

---

## 3. Authentication

| Control | Specification |
|---|---|
| Password storage | **Argon2id** via `argon2-cffi`. At least the RFC 9106 low-memory profile (t = 3, m = 64 MiB, p = 4), tuned to ~250–500 ms on the production instance. Parameters live in the encoded hash; rehash on login if they change. |
| Password policy | At least 12 characters, a maximum of 128, and every printable character allowed. Rejected if it is on a bundled common-password list (permissively licensed) with or without a few digits and symbols around it, or contains the email's local part (3 characters or longer). No composition rules or forced rotation (NIST SP 800-63B guidance). |
| Breached-password check | **Optional (P2).** The k-anonymity range API sends only a 5-character SHA-1 prefix. It must be disclosed in the privacy notice if enabled. |
| Login errors | One generic message for an unknown email and a wrong password. A constant-time comparison path (a dummy hash verify when the email is unknown). |
| Brute force | Rate limits (API_SPECIFICATION §6) plus progressive back-off per account. No hard lockout, which would let attackers lock users out. |
| Account enumeration | Login and reset are non-enumerating. **Registration in the MVP returns `409 email-unavailable`** (accepted low-severity risk, rate-limited). It becomes non-enumerating once email verification ships (P1). |
| Access token | JWT HS256, 15-minute expiry, claims `sub`, `sid`, `role`, `iss`, `aud`, `iat`, `exp`. The signing key comes from the secret store, with a `kid` for rotation (two active keys during a rotation). |
| Local development | Without `MM_NOTES_KEY` a local copy offers no notes on check-ins, because a random key would make them unreadable after a restart. Without `MM_JWT_SECRET` and `MM_PSEUDONYM_KEY` the API makes random keys at each start. Over plain http the cookie is not `Secure`. Staging and production refuse to start without all three keys and an https `MM_APP_ORIGIN`. |
| Refresh token | 256-bit random value, stored as SHA-256, 30-day expiry, **rotated on each use**. Reuse of a rotated token revokes the family and writes an audit record. The cookie is `HttpOnly; Secure; SameSite=Strict; Path=/api/v1/auth`. Absolute session lifetime is 90 days. |
| CSRF | Cookie-based endpoints (`/auth/refresh`, `/auth/logout`) require SameSite=Strict, an Origin check and `X-Requested-With`. Everything else uses bearer tokens. |
| Session invalidation | Password change or reset revokes all sessions. Account deletion revokes all sessions immediately. |
| Password reset (P1) | Single-use token (256-bit, hashed), 1-hour expiry. The response never reveals whether the account exists. |
| MFA | TOTP (V2), with recovery codes stored hashed. |
| OAuth sign-in | V2, via a well-maintained OIDC library, with state and PKCE. |

---

## 4. Authorisation

- **Roles:** `user` and `admin`. Deny by default.
- **Object-level checks** live in application services: every repository method for user-owned data takes `owner_id` and filters on it. A missing or foreign resource returns **404**, so existence is never revealed.
- **Automated IDOR tests:** for every resource endpoint, a generated test creates the resource as user A and accesses it as user B, expecting 404. CI fails if a new endpoint has no such test (enforced by a route registry check).
- **Admins:**
  - Admin endpoints return **aggregates only**, with a minimum cell size of k = 5 users.
  - There is no endpoint that returns another user's check-ins, notes, logs or insights.
  - The `analytics_ro` database role has **no grant on the `wellbeing` schema**. Aggregates that need wellbeing data (V2 research only) would go through reviewed `SECURITY DEFINER` functions that enforce k-anonymity.
  - Admin access is audited (`admin_metrics_viewed`).
- **Defence in depth (V2):** PostgreSQL Row-Level Security on user-owned tables, with the API setting `app.current_user_id` per transaction.

---

## 5. Consent model

### 5.1 Purposes

| Purpose (`identity.consents.purpose`) | Covers | Default | Basis (GDPR terms) | Effect of withdrawal |
|---|---|---|---|---|
| *(service operation, no toggle)* | Account, playback, plays, likes, playlists, history, recommendations for the user, security logs | n/a | Contract / legitimate interest | n/a (stop by deleting data or the account) |
| `mood_tracking` | **Storing** check-ins and daily logs | **Off** | Explicit consent (special category) | Collection stops immediately. Stored check-ins and logs are deleted after 30 days (export offered; re-grant cancels). |
| `wellbeing_insights` | **Computing** insights that combine mood and listening | **Off** | Explicit consent | Insights are no longer computed. Nothing is stored. |
| `product_analytics` | Using the user's usage logs (in de-identified or aggregate form) for product analytics and offline evaluation **beyond operating their own service** | **Off** | Consent | The user's data is excluded from future analytics and evaluation datasets, and their recommendation logs are deleted at 180 days instead of being de-identified. |
| `companion_personal_context` (V2) | Sending listening summaries and mood aggregates to the LLM provider | **Off** | Explicit consent | Personal tools are disabled. Catalogue-only companion. |
| `research` (R) | Inclusion in de-identified research datasets under an approved protocol | **Off** | Explicit consent + ethics approval | Excluded from future extracts |

> The **reco log retention** in [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md) §10 follows this table: de-identified retention for 24 months applies **only** to users with `product_analytics` granted. Other users' recommendation logs are deleted at 180 days.

### 5.2 UX rules (no dark patterns)

- Separate toggles, each with one or two plain sentences on what is stored, why, and how to undo it.
- **Accept and decline have equal visual weight.** Nothing is pre-ticked.
- Declining has no penalty. Ephemeral mode still gives mood-aware recommendations.
- A declined consent is re-asked **at most once every 90 days**, and only in context (e.g. when opening Insights).
- Each grant records the `policy_version`. A material policy change triggers re-consent for the affected purposes.

---

## 6. Encryption and key management

| Layer | Control |
|---|---|
| In transit | TLS 1.2+ (prefer 1.3) at the proxy; HSTS (`max-age=31536000; includeSubDomains`); TLS to the managed database where supported |
| At rest | Managed Postgres storage encryption, encrypted backups, server-side encryption on the object-storage bucket |
| Field level | **AES-256-GCM** (`cryptography`) for `mood_checkins.note_ciphertext` and `companion.messages.content_ciphertext`. A 96-bit random nonce. **Associated data = `table:column:row_id:user_id`**, which binds each ciphertext to its row and owner so it cannot be swapped. |
| Why not numeric mood values? | Field-encrypting numbers would make trend queries impossible inside the database. They are protected by access control (restricted schema/role), storage encryption, minimisation and the no-admin-access rule. This trade-off is recorded in the DPIA. |
| Keys | A key ring with `key_id` → key, loaded from the secret store (or a KMS if the platform offers one). For notes: `MM_NOTES_KEY`, and `MM_NOTES_PREVIOUS_KEY` to read older ones; the AES key is derived from it with HKDF-SHA-256. **Losing the key makes the notes unreadable**, so it needs its own backup, apart from the database backups. There is a separate **HMAC key** for pseudonymous references (`actor_ref`, `subject_ref`, `user_ref` in logs). |
| Rotation | New writes use the newest key. A background job re-encrypts old rows (not built yet, so the previous key must stay configured). Old keys are retired once nothing references them. JWT signing keys rotate with an overlap window. |
| Secrets in the repository | Forbidden. Enforced by gitleaks in CI and a pre-commit hook. `.env.example` contains variable names only. |

---

## 7. Data minimisation

**We collect:**

- email, password hash, display name, timezone, age confirmation (a timestamp, **no date of birth**)
- preferences and consents
- self-reports (opt-in)
- plays and feedback
- a coarse user-agent summary per session ("Firefox on Windows")

**We do not collect:**

- real name, date of birth, gender, location or GPS, contacts, device or advertising IDs
- biometrics, microphone or camera data
- health conditions or medication
- precise IP addresses beyond transient rate limiting (hashed or truncated in security logs)

**No third-party analytics, ads or social pixels.** Product analytics are first-party, aggregate and consent-gated.

---

## 8. Retention and deletion

The retention schedule is in [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md) §10, and the export and deletion map is in §9. Key guarantees:

- **Account deletion:** immediate deactivation and session revocation. Needs the password again. A 7-day grace period (the user can cancel with email and password). Hard purge of all personal rows **within 30 days** of the request. De-identification of retained recommendation logs (if `product_analytics` was granted), otherwise deletion. Confirmation by email once email exists (P1).
- **Granular deletion:** single check-ins, single history items, all history, all wellbeing data. Each is a **hard delete** and immediate.
- **Backups** roll over within 35 days, which is disclosed as the maximum time deleted data may persist in backups. A restored backup is followed by re-applying the deletion log (`ops.data_requests`) before going live.
- **Verification:** an automated deletion-completeness test in CI scans every table for the deleted user's ID.

---

## 9. Data export (portability)

- `POST /me/export` produces a JSON file (schema `export-v1.json`, published) containing every user-owned table, with notes decrypted for the owner. Password and session hashes are left out.
- It is sent straight to the signed-in user, so **no copy is stored** on the server.
- Rate-limited to 3 exports a day.

---

## 10. Logging, monitoring and audit

- **Application logs** (structlog JSON): request ID, route template (not the raw path with IDs), status, latency, `user_ref` (HMAC), and error class.
- **Never logged:** passwords, tokens, cookies, email addresses, mood values, notes, companion message content, or full request bodies of sensitive endpoints.
- A **scrubbing processor** redacts known sensitive keys and patterns. Database errors are logged without their parameters. A test sends sensitive payloads through every wellbeing endpoint and asserts that the captured logs contain none of the values.
- **Audit events** (`ops.audit_events`): login success and failure, refresh-token reuse, password change, consent change, export, deletion lifecycle, and admin metrics access. Retained for 12 months under a pseudonymous `actor_ref`.
- **Alerting (beta):** a spike in login failures, refresh-reuse detections, 5xx rate above 2%, provider circuit breaker open, or job failures.

---

## 11. Application security controls (OWASP Top 10 mapping)

| Risk | Controls |
|---|---|
| Broken access control | §4: ownership checks, IDOR test suite, admin isolation |
| Cryptographic failures | §6: TLS, Argon2id, AES-GCM, managed keys |
| Injection | SQLAlchemy parameter binding only (raw SQL needs review and bound parameters); Pydantic validation; no shell calls with user input |
| Insecure design | This threat model; consent and ephemeral mode; least privilege; design reviews per milestone |
| Security misconfiguration | Hardened container images (non-root, read-only filesystem where possible); debug off in production; security headers (below) |
| Vulnerable components | Lockfiles, Renovate, pip-audit, pnpm audit, Trivy, 7-day patch SLA for high or critical issues |
| Identification and authentication failures | §3 |
| Software and data integrity failures | CI-built images only; pinned actions by SHA; migrations reviewed; model artefacts checksummed and registered |
| Logging and monitoring failures | §10 |
| SSRF | Provider adapters call **allow-listed hosts only**. No user-supplied URLs are fetched server-side. Stream URLs from the provider are passed to the browser, not fetched by the API. |

**Security headers** (set at the proxy and the API):

- `Content-Security-Policy`: `default-src 'self'`; `media-src 'self' https://<allow-listed stream hosts>`; `img-src 'self' https://<allow-listed image hosts> data:`; `script-src 'self'`; `object-src 'none'`; `frame-ancestors 'none'`; `base-uri 'none'`
- `Referrer-Policy: strict-origin-when-cross-origin`
- `X-Content-Type-Options: nosniff`
- `Permissions-Policy` (camera, microphone and geolocation disabled)
- `Cross-Origin-Opener-Policy: same-origin`

---

## 12. Third parties and data flows

| Party | Data shared | Purpose | Notes |
|---|---|---|---|
| **Jamendo** (stream and image hosts) | The user's **IP address and the requested audio file or cover image**, because the browser loads both directly from the provider. Covers load as soon as a list of tracks is shown, before anything is played. No referrer is sent for images | Playback, cover images | **Disclosed in the privacy notice.** The CSP restricts media and image hosts (`*.jamendo.com` for both). Proxying streams through our servers was considered; it adds bandwidth cost and possible terms issues and is not planned. |
| **YouTube** (player on song and playlist pages) | After the user presses Play: IP address, browser, our address and the video. From our server: title and artist, without anything about the user | Playing famous songs | Nothing is loaded before the press. The page says so and links both policies. Uses `youtube-nocookie.com`; the CSP needs it in `frame-src`. Playlists with songs also run YouTube's script in our page (ADR-013), which needs `https://www.youtube.com` in `script-src` |
| **"Open in" services** (YouTube, YouTube Music, Apple Music, JioSaavn) | The song title and artist in the link, and what any visit reveals (IP address, browser) | Opening a song in the user's own app | Only when the user clicks. No referrer is sent and nothing is loaded from them beforehand |
| Hosting, database and object-storage providers | All stored data (encrypted at rest) | Infrastructure | Data processing agreements; region chosen per PRD Q3 |
| Email provider (P1) | Email address, message content (reset links) | Transactional email | DPA; no marketing use |
| Error tracking (optional) | Scrubbed error events | Reliability | PII scrubbing enabled; IP collection disabled |
| LLM provider (V2) | Conversation text; tool results; personal aggregates only with `companion_personal_context` | Companion | Review retention and training terms; minimise; disclose in the privacy notice |
| MusicBrainz (song search and facts), Last.fm (enrichment) | **Search text only**, sent from our server without a user ID or IP address. Not logged; stored only as a hash. Last.fm: no user data | Metadata | Descriptive User-Agent with project contact from configuration |

---

## 13. Wellbeing safety and ethics

- **Positioning:** a general music and wellness-adjacent product, **not a medical device**. Regulators generally classify software by its intended purpose and the claims made for it, so all copy avoids diagnostic, treatment or disease claims (PRD §12.4). Legal review before public launch.
- **No diagnosis or clinical instruments.** No PHQ-9, GAD-7 or similar. No risk scoring of users.
- **Support link:** a static, always-visible "Need support?" link on wellbeing pages, pointing to a region-configurable resources page with reviewed content. The page exists (`apps/web/src/features/support/resources.ts`); its numbers were checked against official pages on 2026-12-31, but **no professional has reviewed it yet**, which must happen before the beta. **No automated distress detection in the MVP.** That would be quasi-clinical behaviour and would need expert design.
- **Language guidelines** are binding and linted (PRD §12.4).
- **Age:** 18+ during the beta (PRD Q4).
- **Companion (V2):** a crisis-language protocol, combining provider safety behaviour with a reviewed keyword and intent check, responds with supportive, non-clinical text and resources, and stops music advice for that turn. The companion never claims to be a therapist or to treat anything. These conversations are not used for analytics.
- **Research:** any study of mood and music outcomes needs an ethics review (REC/IRB), a separate protocol, `research` consent, and pre-registration. Nothing of this kind is in MVP or V2 product scope.
- **Fairness:** the model card discloses known biases (Western-centric datasets). Mood-fit uncertainty prevents over-confident ranking from weak predictions.

---

## 14. Security review checklist (gate for each milestone and for the MVP release)

- [ ] Threat model updated for new features. New data flows added to §12.
- [ ] Every new endpoint has: auth dependency, ownership check, IDOR test, validation with `extra="forbid"`, a rate-limit class, and problem-details errors.
- [ ] Consent gates covered by tests (granted, not granted, withdrawn).
- [ ] Log-scrubbing test passes for new sensitive fields.
- [ ] Deletion-completeness and export-completeness tests updated for new tables.
- [ ] No secrets in the diff (gitleaks). `.env.example` updated.
- [ ] Dependency, SAST and image scans clean, or exceptions documented with an expiry.
- [ ] Security headers verified (automated check against staging).
- [ ] For the MVP release: an OWASP ZAP baseline scan, a manual auth/session review against ASVS L2 items, a restore-from-backup drill, a privacy notice draft, a DPIA draft, and incident-response contacts set.

---

## 15. Incident response

1. **Detect:** alerts, user reports (a security contact address on the "About" page) or scan findings.
2. **Triage** within 24 hours. Severity: **S1** sensitive-data exposure, **S2** auth bypass without known exposure, **S3** lesser.
3. **Contain:** revoke sessions or keys, disable the affected feature with a feature flag, block the abuse source.
4. **Assess** the scope from audit events and logs. Record the incident in the breach register.
5. **Notify** as the law requires. For example, under GDPR the supervisory authority within 72 hours of becoming aware of a reportable breach, and affected users without undue delay if the risk is high. The jurisdiction depends on PRD Q3.
6. **Recover and learn:** fix, verify, write a blameless post-mortem, and add a regression test.

---

## 16. Compliance mapping (GDPR-aligned baseline)

| Requirement | Implementation |
|---|---|
| Lawfulness and transparency (Art. 5, 6, 13) | Purpose table (§5.1); plain-language privacy notice (draft in M7) |
| Special category data: explicit consent (Art. 9(2)(a)) | `mood_tracking`, `wellbeing_insights` and `companion_personal_context` are opt-in, logged and versioned |
| Data minimisation and storage limitation (Art. 5(1)(c), (e)) | §7; retention schedule; automated purge jobs |
| Rights of access, portability, erasure, withdrawal (Art. 7(3), 15, 17, 20) | Export, granular and full deletion, consent withdrawal with effects |
| Security of processing (Art. 32) | §3–§11 |
| DPIA (Art. 35) | **Required before any public launch.** Recommended before the beta given special category data. |
| Processors (Art. 28) | DPAs with hosting, email and LLM providers |
| Breach notification (Art. 33–34) | §15 |
| Other regimes | Evaluate once PRD Q3 (target regions) is answered, e.g. UK GDPR, US state privacy laws, India's DPDP Act. The design above is intended to satisfy the common core of these regimes, subject to legal review. |
