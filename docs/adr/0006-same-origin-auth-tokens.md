# ADR-006: Same-origin SPA + API; refresh token in an httpOnly cookie; access token in memory

- **Status:** Accepted (2026-12-21)
- **Context links:** [API_SPECIFICATION.md](../../API_SPECIFICATION.md) §2, [SECURITY_AND_PRIVACY.md](../../SECURITY_AND_PRIVACY.md) §3

## Context

The app handles special-category (health-like) data, so session theft must be hard. Tokens in web storage can be read by any injected script. Cross-origin APIs need CORS and looser cookie policies.

## Decision

- Serve the SPA and the API from one origin (`/api/v1` behind the same host). In development, Vite proxies `/api` to FastAPI. No CORS is configured anywhere.
- Access token: a short-lived JWT (15 minutes) held **in memory only**.
- Refresh token: an opaque 256-bit value, stored only as a hash, rotated on every use with family reuse detection. It lives in an `HttpOnly; Secure; SameSite=Strict; Path=/api/v1/auth` cookie.
- CSRF defence on the two cookie endpoints: SameSite=Strict, an Origin check, and `X-Requested-With: moodmusic`.

## Consequences

- XSS cannot read the refresh token, and a stolen access token expires quickly. A strict CSP and a lint ban on `localStorage` and `dangerouslySetInnerHTML` back this up (already enforced in the web ESLint config).
- A page reload performs a silent refresh call before the first authenticated request.
- Hosting must route `/api` and the static files under one host (a reverse proxy or a platform routing rule).

## Alternatives considered

- **Tokens in localStorage:** rejected (XSS exposure).
- **Server-side sessions only:** viable, but the JWT access token keeps the API stateless per request, and the refresh family gives revocation.
- **A hosted auth SaaS:** rejected for the MVP. It adds a third party holding identities.
