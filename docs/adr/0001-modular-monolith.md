# ADR-001: Modular monolith over microservices

- **Status:** Accepted (2026-12-21)
- **Context links:** [SYSTEM_ARCHITECTURE.md](../../SYSTEM_ARCHITECTURE.md) §1, §4, §11

## Context

A solo developer is building the MVP at about 15–20 hours a week. The domain has clear modules (identity, catalogue, playback, intelligence, wellbeing, activity, recommendations, insights), but none needs independent scaling, a separate team, or a different technology yet. Running several services would multiply deployment, observability, authentication and data-consistency work.

## Decision

Build one FastAPI application organised as modules. Each module owns one PostgreSQL schema and exposes a service interface. Other modules call that interface and never touch its tables directly. Offline ML runs as separate CLI pipelines (ADR-003), not as services.

## Consequences

- One deployable, one database, one log stream, and transactions that span modules where needed.
- Module boundaries are enforced by convention and code review, plus import rules (routers → services → repositories, and no cross-module repository imports). A module can be extracted later along its existing boundary.
- Scaling is vertical, plus more replicas behind a proxy, until the triggers in SYSTEM_ARCHITECTURE §11 are measured.

## Alternatives considered

- **Microservices:** rejected as premature. Their operational cost outweighs any benefit at this scale.
- **Serverless functions:** rejected. Cold starts and an in-memory catalogue matrix do not fit well, and local development is harder.
