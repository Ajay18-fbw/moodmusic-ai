"""Key estimation with the Krumhansl-Kessler profiles (ML_STRATEGY.md section 4.4)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import numpy as np

PITCH_CLASSES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
# Krumhansl-Kessler key profiles, index 0 = tonic.
KK_MAJOR = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
KK_MINOR = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])


@dataclass(frozen=True, slots=True)
class KeyEstimate:
    tonic: str
    mode: Literal["major", "minor"]
    confidence: float

    @property
    def label(self) -> str:
        return f"{self.tonic} {self.mode}"


def estimate_key(chroma_mean: np.ndarray) -> KeyEstimate:
    """Correlate a 12-bin pitch-class profile with the 24 rotated Krumhansl-Kessler profiles.

    Confidence = (best - second best) / best, in [0, 1]; low values mean "ambiguous".
    """
    profile = np.asarray(chroma_mean, dtype=float)
    if profile.shape != (12,) or not np.all(np.isfinite(profile)):
        raise ValueError("chroma profile must be 12 finite values")
    if np.std(profile) == 0.0:
        raise ValueError("chroma profile is flat (silence or noise); key is undefined")

    scores: list[tuple[float, int, Literal["major", "minor"]]] = []
    for mode, template in (("major", KK_MAJOR), ("minor", KK_MINOR)):
        for tonic in range(12):
            r = float(np.corrcoef(profile, np.roll(template, tonic))[0, 1])
            scores.append((r, tonic, mode))  # type: ignore[arg-type]
    scores.sort(key=lambda item: item[0], reverse=True)
    (best, tonic, mode), (second, _, _) = scores[0], scores[1]
    confidence = (best - second) / best if best > 0 else 0.0
    return KeyEstimate(PITCH_CLASSES[tonic], mode, round(confidence, 4))
