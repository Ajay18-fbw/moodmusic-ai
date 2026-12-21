# ADR-005: Provider adapters; Spotify excluded from the MVP

- **Status:** Accepted (2026-12-21)
- **Context links:** [DATA_SOURCES.md](../../DATA_SOURCES.md), [PRD.md](../../PRD.md) §3

## Context

Metadata access does not grant streaming rights. Spotify's audio-features and recommendations endpoints are closed to new apps, Development Mode is capped at 5 users and requires Premium, and its Developer Policy forbids training ML on Spotify content. Jamendo offers Creative Commons music with streaming under non-commercial API terms. Provider terms change often.

## Decision

Access every external source through Python Protocol adapters:

- `CatalogProvider`
- `PlaybackProvider`, which returns a `PlayableSource`: stream, embed or unavailable
- `EnrichmentProvider`
- `AudioFetcher`
- `LLMProvider` (V2)

The MVP implements Jamendo and local licensed demo files. Spotify is not integrated in the MVP. A possible V2 adapter would only import a user's own library for matching and outbound links, within its terms.

## Consequences

- Licence, attribution and source-page fields are first-class data. Tracks without them are rejected at ingestion.
- Changing or adding a provider is a new adapter, not a rewrite. The local demo catalogue keeps development and tests independent of any API.
- The catalogue lacks mainstream artists (a product risk, PRD R3), which is accepted for legality.

## Alternatives considered

- **Spotify-first:** not legally or technically viable for our use (above).
- **Scraping or unofficial APIs:** rejected outright (terms and ethics).
