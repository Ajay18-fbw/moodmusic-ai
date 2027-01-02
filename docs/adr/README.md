# Architecture decision records

Each ADR records one significant decision: its context, the decision, the consequences and the alternatives considered. ADRs are immutable once accepted. A later decision **supersedes** an earlier ADR with a new file, and the old one is marked "Superseded by ADR-xxx".

| ADR | Title | Status |
|---|---|---|
| [ADR-001](0001-modular-monolith.md) | Modular monolith over microservices | Accepted |
| [ADR-002](0002-postgres-pgvector-pgtrgm.md) | PostgreSQL + pgvector + pg_trgm instead of a separate vector DB or search engine | Accepted |
| [ADR-003](0003-offline-batch-ml.md) | Offline batch ML; the API serves precomputed features and predictions | Accepted |
| [ADR-004](0004-shared-core-package.md) | Shared pure `moodmusic_core` package for scoring and evaluation parity | Accepted |
| [ADR-005](0005-provider-adapters-no-spotify-mvp.md) | Provider adapters; Spotify excluded from the MVP | Accepted |
| [ADR-006](0006-same-origin-auth-tokens.md) | Same-origin SPA + API; refresh token in an httpOnly cookie; access token in memory | Accepted |
| [ADR-007](0007-self-reported-mood-only.md) | Self-reported mood only; no emotion inference about users | Accepted |
| [ADR-008](0008-insights-on-read.md) | Insights computed on read; nothing stored | Accepted |
| [ADR-009](0009-mlflow-and-manifests.md) | MLflow (local) for experiment tracking and registry; dataset manifests with checksums | Accepted |
| [ADR-010](0010-no-broker-in-mvp.md) | No message broker in the MVP; scheduler + idempotent jobs | Accepted |
| [ADR-011](0011-song-reports-musicbrainz-jamendo.md) | Song reports for mainstream music; MusicBrainz for search, Jamendo for training | Accepted; playback changed by ADR-012 |
| [ADR-012](0012-youtube-player-for-songs.md) | Famous songs play in YouTube's own player | Accepted; extended by ADR-013 |
| [ADR-013](0013-playlists-with-youtube-songs.md) | Playlists play YouTube songs one after another | Accepted |

Template for new ADRs: copy any file, renumber it, and set the status to "Proposed" until it is reviewed.
