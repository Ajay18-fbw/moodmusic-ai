# ADR-010: No message broker in the MVP; scheduler + idempotent jobs

- **Status:** Accepted (2026-12-21)
- **Context links:** [SYSTEM_ARCHITECTURE.md](../../SYSTEM_ARCHITECTURE.md) §9, §11

## Context

Background work in the MVP is periodic and tolerant of delay: catalogue availability checks, taste-profile decay, retention purges, export generation and deletion purges. None of it needs sub-second dispatch.

## Decision

A scheduler container (supercronic) runs Typer CLI commands on a schedule, starting in M1. Every job:

- is idempotent
- takes a PostgreSQL advisory lock, so only one instance runs at a time
- records itself in `ops.job_runs` (status, stats, error)

User-triggered work that takes seconds, such as exports, is queued as a row (`ops.data_requests`) and picked up by the next scheduled run.

## Consequences

- No Redis or Celery to operate, secure or monitor. Failures are visible in `ops.job_runs`.
- Exports and purges complete within minutes, not instantly. The UI says so.
- Introduce a task queue only when a measured trigger in SYSTEM_ARCHITECTURE §11 is met.

## Alternatives considered

- **Celery + Redis, or arq:** premature for the MVP's workload.
- **In-process background tasks in the API:** lost on restart and harder to lock across replicas.

## Update (2026-12-27)

The scheduler container does not exist yet, but accounts must be deleted on time. Until it does, the API process runs the account purge at start and every hour. It is idempotent and takes row locks, so moving it to the scheduler later only needs a CLI command. Exports are small enough to build within the request, so they are not queued.

The same loop deletes the check-ins of users who withdrew the consent to keep them 30 days earlier (2026-12-31).
