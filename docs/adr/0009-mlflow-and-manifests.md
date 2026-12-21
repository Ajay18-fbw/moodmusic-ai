# ADR-009: MLflow (local) for experiment tracking and registry; dataset manifests with checksums

- **Status:** Accepted (2026-12-21)
- **Context links:** [ML_STRATEGY.md](../../ML_STRATEGY.md) §3

## Context

The brief requires reproducible ML experiments and versioned models, and the product must never present an untrained or unvalidated model as real. A solo developer needs this without running infrastructure.

## Decision

- **Datasets:** every dataset has a committed YAML manifest in `data/manifests/` (source, licence, citation, files with SHA-256). Raw files are immutable and verified with `mm-ml manifest verify`. Derived data goes to content-hashed folders.
- **Experiments:** MLflow runs locally (SQLite + a local artefact folder). It logs params, metrics, artefacts, the git SHA, manifest hashes and the lockfile hash. It is introduced with the first real training run (EXP-B2). The M0 mean baseline writes plain JSON results.
- **Registry:** models move through staging → production → archived. The production entry is mirrored to `intel.model_versions`, so every prediction is traceable.

## Consequences

- Any result can be traced to its data, code and configuration.
- No server is needed. MLflow can move to a hosted backend later without changing the code.
- DVC is optional and adopted only if datasets need to be shared across machines.

## Alternatives considered

- **Weights & Biases:** a hosted service with account and data-sharing implications.
- **Plain CSV logs:** too weak for a model registry and promotion rules.
