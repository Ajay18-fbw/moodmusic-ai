# ADR-002: PostgreSQL + pgvector + pg_trgm instead of a separate vector DB or search engine

- **Status:** Accepted (2026-12-21)
- **Context links:** [DATABASE_SCHEMA.md](../../DATABASE_SCHEMA.md), [TECH_STACK.md](../../TECH_STACK.md) §4

## Context

We need relational data with strong constraints (users, consents, plays), text search over a catalogue of thousands of tracks (later tens of thousands), and nearest-neighbour search over 48-dimensional track vectors.

## Decision

Use PostgreSQL 17+ with these extensions:

- `vector` (pgvector, HNSW indexes) for similar-track search
- `pg_trgm` together with built-in full-text search for fuzzy and ranked search
- `citext` for case-insensitive emails
- `pgcrypto` for digests and UUID helpers

The baseline migration creates all four.

## Consequences

- One datastore to back up, secure and migrate. Joins between vectors and metadata are plain SQL.
- The managed Postgres provider must support pgvector, which narrows hosting choices slightly.
- Exact brute-force scoring in NumPy stays the MVP ranking path. HNSW serves "similar tracks" and is the scale path.

## Alternatives considered

- **Dedicated vector DB** (Qdrant, Milvus, etc.): an extra service and an extra sync problem, with no benefit under about 10M vectors.
- **Elasticsearch/OpenSearch:** heavier to operate. Reconsider only if PostgreSQL search relevance proves insufficient.
