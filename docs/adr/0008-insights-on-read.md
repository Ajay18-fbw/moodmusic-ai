# ADR-008: Insights computed on read; nothing stored

- **Status:** Accepted (2026-12-21)
- **Context links:** [ML_STRATEGY.md](../../ML_STRATEGY.md) §8, [SECURITY_AND_PRIVACY.md](../../SECURITY_AND_PRIVACY.md) §5

## Context

Wellbeing insights combine mood self-reports with listening data. Storing derived insights would create more sensitive data to protect, export and delete, and stale copies that survive consent withdrawal.

## Decision

Insights are computed when requested, from the user's current data, by pure functions in `moodmusic_core.insights`. Results are returned and not persisted. Caching, if ever needed, is per-request or short-lived in memory, never in the database.

## Consequences

- Withdrawing `wellbeing_insights` consent immediately stops all insight computation, with nothing left to clean up.
- Deletion and export stay simple: only the source data exists.
- Compute cost per request is small at personal-history scale (hundreds of rows). If it grows, precomputation would need a new ADR covering its privacy handling.

## Alternatives considered

- **Nightly precomputed insight tables:** rejected (more sensitive data at rest, and consent-sync complexity).
