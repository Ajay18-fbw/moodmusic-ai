# ADR-004: Shared pure `moodmusic_core` package for scoring and evaluation parity

- **Status:** Accepted (2026-12-21)
- **Context links:** [RECOMMENDATION_ENGINE.md](../../RECOMMENDATION_ENGINE.md) §11, §13

## Context

Offline evaluation is only meaningful if it measures the exact ranking code that production runs. Reimplementing the scorer in notebooks or in the ML package would let the two drift apart.

## Decision

Put the pure domain logic in `packages/moodmusic_core`, which has no I/O, no frameworks and no database access:

- Mood Field types
- the scoring components, MMR re-ranking and explanation traces
- insight statistics
- ranking metrics

Both the API and the `ml/` evaluation harness import it.

## Consequences

- One implementation, tested once with property-based tests, and offline/online parity by construction.
- The package must stay dependency-light (at most NumPy), so both environments can install it.
- Code that needs data access stays in the API's repositories or the ML pipelines, which pass plain data into core functions.

## Alternatives considered

- **Duplicated logic** in the API and the ML code: rejected because of drift risk.
- **API-only logic, with evaluation calling the HTTP API:** too slow for large offline experiments, and it couples evaluation to a running server.
