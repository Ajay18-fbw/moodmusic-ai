# ADR-007: Self-reported mood only; no emotion inference about users

- **Status:** Accepted (2026-12-21)
- **Context links:** [PRD.md](../../PRD.md) §2, §12.4, [ML_STRATEGY.md](../../ML_STRATEGY.md) §1

## Context

The brief separates music-emotion prediction (what a track *expresses*) from human-emotion inference (what a *person* feels). Inferring a user's emotions from behaviour, voice, text or biometrics is unreliable, intrusive and ethically and legally sensitive.

## Decision

- A user's mood enters the system **only** as an explicit self-report: a Mood Field position, sliders, and optional labels and notes.
- Models predict only the *perceived* emotion of tracks (DEAM-style labels).
- Behaviour such as skips and likes is used as taste feedback, never interpreted as the user's emotional state.
- Any future inference study needs a separate, consent-based, ethics-reviewed research protocol (`research` consent). It is not part of MVP or V2 product scope.

## Consequences

- The UI language says "you reported", never "we detected".
- The data model has no column for inferred user emotion. Schema reviews reject one.
- Some "magic" features (auto-detect my mood) are deliberately out of scope.

## Alternatives considered

- **Infer mood from listening behaviour, text or sensors:** rejected (validity, privacy, consent, and regulatory risk).
