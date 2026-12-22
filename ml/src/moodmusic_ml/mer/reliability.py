"""How reliable are DEAM's labels? A noise ceiling from the per-rater scores (section 5.7).

Each song's label is the mean of a few raters. If other people had rated the same songs, the means
would differ, and no model can be expected to agree with the labels better than that noise allows.

``ICC(1,k)`` (one-way random effects) estimates R, the share of the variance of the mean ratings
that belongs to the songs rather than to the raters. A perfect model, one that knows every song's
true mean, correlates with the observed labels at sqrt(R). CCC never exceeds Pearson r, so sqrt(R)
is the ceiling for both. The split-half estimate checks the same quantity without the ANOVA
assumptions.
"""

from __future__ import annotations

import math
import random
import statistics
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

import pandas as pd

from moodmusic_core.metrics import pearson
from moodmusic_core.mood import from_nine_point_scale
from moodmusic_ml.mer.deam import read_deam_csv

RATINGS_GLOB = "static_annotations_songs_*.csv"
_VALUE_COLUMNS = {
    "valence": ("valence", "valence_average"),
    "arousal": ("arousal", "arousal_average"),
}


def load_ratings(paths: Iterable[Path]) -> pd.DataFrame:
    """One row per (song, rater): song_id, valence, arousal, rescaled to [-1, 1].

    Rater identifiers are pseudonymous worker IDs. They are not needed here, so they are dropped.
    """
    frames = []
    for path in paths:
        frame = read_deam_csv(path)
        columns = {
            target: next((c for c in names if c in frame.columns), None)
            for target, names in {"song_id": ("songid", "song_id"), **_VALUE_COLUMNS}.items()
        }
        if missing := sorted(target for target, column in columns.items() if column is None):
            raise ValueError(f"{path.name}: missing columns {missing}")
        frames.append(pd.DataFrame({target: frame[column] for target, column in columns.items()}))
    if not frames:
        raise ValueError("no rating files given")
    ratings = pd.concat(frames, ignore_index=True).dropna()
    ratings["song_id"] = ratings["song_id"].astype(int)
    for dimension in _VALUE_COLUMNS:
        ratings[dimension] = ratings[dimension].astype(float).map(from_nine_point_scale)
    return ratings


def icc_of_mean(groups: Sequence[Sequence[float]]) -> float:
    """ICC(1,k): reliability of the per-song mean, allowing a different number of raters per song.

    Songs with one rater carry no information about disagreement and are ignored. The estimate is
    negative when songs differ less than chance would make them; it is returned as it is.
    """
    usable = [group for group in groups if len(group) >= 2]
    if len(usable) < 2:
        raise ValueError("need at least two songs with two or more ratings")
    total = sum(len(group) for group in usable)
    grand_mean = math.fsum(value for group in usable for value in group) / total
    means = [statistics.fmean(group) for group in usable]
    between = math.fsum(
        len(group) * (mean - grand_mean) ** 2 for group, mean in zip(usable, means, strict=True)
    ) / (len(usable) - 1)
    within = math.fsum(
        (value - mean) ** 2 for group, mean in zip(usable, means, strict=True) for value in group
    ) / (total - len(usable))
    return math.nan if between == 0.0 else 1.0 - within / between


def split_half(groups: Sequence[Sequence[float]], *, repeats: int, seed: int) -> float:
    """Mean split-half correlation, stepped up to the full rater count (Spearman-Brown)."""
    usable = [list(group) for group in groups if len(group) >= 2]
    rng = random.Random(seed)  # noqa: S311 - resampling, not security
    estimates = []
    for _ in range(repeats):
        first, second = [], []
        for group in usable:
            rng.shuffle(group)
            half = len(group) // 2
            first.append(statistics.fmean(group[:half]))
            second.append(statistics.fmean(group[half:]))
        r = pearson(first, second)
        estimates.append(2.0 * r / (1.0 + r))
    return statistics.fmean(estimates)


def reliability_report(
    ratings: pd.DataFrame, song_ids: Sequence[int], *, seed: int, repeats: int = 50
) -> dict[str, Any]:
    selected = ratings[ratings["song_id"].isin(set(song_ids))]
    raters = selected.groupby("song_id").size()
    report: dict[str, Any] = {
        "songs": int(raters.size),
        "ratings": len(selected),
        "raters_per_song": {
            "min": int(raters.min()),
            "median": float(raters.median()),
            "max": int(raters.max()),
        },
    }
    for dimension in _VALUE_COLUMNS:
        groups = [group.tolist() for _, group in selected.groupby("song_id")[dimension]]
        icc = icc_of_mean(groups)
        report[dimension] = {
            "icc_of_mean": icc,
            "split_half_spearman_brown": split_half(groups, repeats=repeats, seed=seed),
            "ceiling": math.sqrt(icc) if icc > 0 else 0.0,
        }
    return report
