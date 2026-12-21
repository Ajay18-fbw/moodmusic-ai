# ADR-003: Offline batch ML; the API serves precomputed features and predictions

- **Status:** Accepted (2026-12-21)
- **Context links:** [ML_STRATEGY.md](../../ML_STRATEGY.md) §2, [SYSTEM_ARCHITECTURE.md](../../SYSTEM_ARCHITECTURE.md) §5

## Context

Audio analysis takes seconds per track, and the libraries involved (librosa, scikit-learn, later PyTorch) are large. Track features and emotion predictions change only when the catalogue or the model changes, not per request.

## Decision

All feature extraction, model training and batch inference run as offline pipelines in the `ml/` package (Typer CLIs). They write versioned results to the `intel` schema. The API never imports `ml/` and never runs audio analysis. It reads precomputed rows and builds an in-memory scoring matrix.

## Consequences

- The API image stays small and fast to start. ML dependencies never reach production web traffic.
- A new model version is a pipeline run plus a registry promotion, not a deploy. Every prediction records the `model_version` that produced it.
- Tracks added between pipeline runs have no features until the next run. The recommender then uses a documented fallback with high uncertainty.

## Alternatives considered

- **Online inference in the API:** rejected. It adds latency, memory use and dependency weight, with no product benefit for static audio.
