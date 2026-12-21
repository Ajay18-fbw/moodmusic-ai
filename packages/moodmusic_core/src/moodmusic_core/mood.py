"""The Mood Field coordinate system: valence (pleasantness) x arousal (energy), each in [-1, 1].

One coordinate system is used everywhere: self-reported user mood, goal targets,
and the *perceived* emotion predicted for tracks. Keeping the type here means the
API, the recommender and the ML pipelines can never disagree about ranges.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

MOOD_MIN = -1.0
MOOD_MAX = 1.0


@dataclass(frozen=True, slots=True)
class MoodPoint:
    """A point on the Mood Field. Both axes are in [-1, 1]."""

    valence: float
    arousal: float

    def __post_init__(self) -> None:
        for name, value in (("valence", self.valence), ("arousal", self.arousal)):
            if not math.isfinite(value) or not MOOD_MIN <= value <= MOOD_MAX:
                raise ValueError(f"{name} must be a finite number in [-1, 1], got {value!r}")

    def distance_to(self, other: MoodPoint) -> float:
        """Euclidean distance on the Mood Field (0 to 2*sqrt(2))."""
        return math.hypot(self.valence - other.valence, self.arousal - other.arousal)


def from_nine_point_scale(value: float) -> float:
    """Map a 1-9 rating (as used by DEAM's static annotations) onto [-1, 1].

    y' = (y - 5) / 4, so 1 -> -1, 5 -> 0 and 9 -> 1 (ML_STRATEGY.md section 5.3).
    """
    if not math.isfinite(value) or not 1.0 <= value <= 9.0:
        raise ValueError(f"expected a rating in [1, 9], got {value!r}")
    return (value - 5.0) / 4.0
