"""Exploratory analysis of DEAM for R1 (roadmap item 0.12), on the development set only.

The test songs are never read here: choices suggested by looking at them would make the final
test result optimistic.
"""

from __future__ import annotations

import statistics
from collections import Counter
from collections.abc import Sequence
from typing import Any

import numpy as np
import pandas as pd
from sklearn.model_selection import KFold

from moodmusic_core.metrics import ccc, pearson
from moodmusic_ml.mer.baselines import DIMENSIONS
from moodmusic_ml.mer.deam import AMBIGUITY_MARGIN
from moodmusic_ml.mer.reliability import reliability_report
from moodmusic_ml.mer.splits import dev_folds


def _label_summary(data: pd.DataFrame) -> dict[str, Any]:
    summary: dict[str, Any] = {
        "songs": len(data),
        "quadrants": dict(sorted(Counter(data["quadrant"]).items())),
        "ambiguous": int(data["ambiguous"].sum()),
        "clear_quadrants": dict(sorted(Counter(data.loc[~data["ambiguous"], "quadrant"]).items())),
        "valence_arousal_pearson": pearson(data["valence"].tolist(), data["arousal"].tolist()),
    }
    for dimension in DIMENSIONS:
        summary[dimension] = {
            "mean": float(data[dimension].mean()),
            "std": float(data[dimension].std()),
        }
        if f"{dimension}_std_rescaled" in data.columns:
            summary[dimension]["mean_rater_std"] = float(data[f"{dimension}_std_rescaled"].mean())
    return summary


def artist_leakage(data: pd.DataFrame, *, n_splits: int, repeats: int, seed: int) -> dict[str, Any]:
    """What a model could score by recognising the artist and nothing else.

    The predictor returns the artist's mean label in the training fold, or the overall training
    mean for an unseen artist. Under random folds its CCC is pure leakage; under artist-grouped
    folds every artist is unseen, so it collapses to the mean baseline.
    """
    ids = data["song_id"].tolist()
    by_id = data.set_index("song_id")

    def score(folds: Sequence[tuple[list[int], list[int]]], dimension: str) -> list[float]:
        scores = []
        for train_ids, validation_ids in folds:
            train, validation = by_id.loc[train_ids], by_id.loc[validation_ids]
            artist_means = train.groupby("group")[dimension].mean()
            predicted = validation["group"].map(artist_means).fillna(train[dimension].mean())
            scores.append(ccc(validation[dimension].tolist(), predicted.tolist()))
        return scores

    result: dict[str, Any] = {}
    for dimension in DIMENSIONS:
        by_random, by_artist = [], []
        for repeat in range(repeats):
            shuffled = KFold(n_splits=n_splits, shuffle=True, random_state=seed + repeat)
            id_array = np.asarray(ids)
            random_folds = [
                (id_array[train].tolist(), id_array[validation].tolist())
                for train, validation in shuffled.split(id_array)
            ]
            by_random += score(random_folds, dimension)
            by_artist += score(
                dev_folds(ids, data["group"].tolist(), n_splits=n_splits, seed=seed + repeat),
                dimension,
            )
        result[dimension] = {
            "random_folds_ccc": statistics.fmean(by_random),
            "artist_grouped_folds_ccc": statistics.fmean(by_artist),
        }
    return result


def explore(
    data: pd.DataFrame,
    ratings: pd.DataFrame,
    dev_ids: Sequence[int],
    *,
    n_splits: int,
    repeats: int,
    seed: int,
) -> dict[str, Any]:
    dev = data[data["song_id"].isin(set(dev_ids))].reset_index(drop=True)
    if len(dev) != len(dev_ids):
        raise ValueError(f"split lists {len(dev_ids)} dev songs but the data has {len(dev)}")
    per_artist = Counter(dev["group"])
    return {
        "scope": "development set only",
        "labels": _label_summary(dev),
        "by_subset": {
            str(subset): _label_summary(group) for subset, group in dev.groupby("subset")
        },
        "artists": {
            "groups": len(per_artist),
            "single_song_groups": sum(1 for count in per_artist.values() if count == 1),
            "songs_in_multi_song_groups": sum(c for c in per_artist.values() if c > 1),
        },
        "reliability": reliability_report(ratings, dev_ids, seed=seed),
        "artist_leakage": artist_leakage(dev, n_splits=n_splits, repeats=repeats, seed=seed),
    }


def labels_svg(data: pd.DataFrame, dev_ids: Sequence[int]) -> str:
    """Valence-arousal scatter of the development songs, with marginal histograms, as SVG.

    Written by hand instead of with a plotting library: one figure does not justify the extra
    dependencies in the lockfile and the security audit.
    """
    ink, muted, grid, mark, band = "#191919", "#666666", "#e4e4e4", "#257de0", "#f3f3f3"
    left, top, side, bar_area, gap = 64, 128, 560, 80, 10
    dev = data[data["song_id"].isin(set(dev_ids))]

    def x_of(value: float) -> float:
        return left + (value + 1) / 2 * side

    def y_of(value: float) -> float:
        return top + (1 - value) / 2 * side

    def text(x: float, y: float, content: str, *, anchor: str, size: int, fill: str) -> str:
        return (
            f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}" font-size="{size}" '
            f'fill="{fill}">{content}</text>'
        )

    margin = AMBIGUITY_MARGIN * side
    parts = [
        f'<rect x="{x_of(-AMBIGUITY_MARGIN):.1f}" y="{top}" width="{margin:.1f}" '
        f'height="{side}" fill="{band}"/>',
        f'<rect x="{left}" y="{y_of(AMBIGUITY_MARGIN):.1f}" width="{side}" '
        f'height="{margin:.1f}" fill="{band}"/>',
    ]
    for tick in (-1.0, -0.5, 0.0, 0.5, 1.0):
        stroke = muted if tick == 0 else grid
        x, y = x_of(tick), y_of(tick)
        parts.append(
            f'<path d="M{x:.1f} {top}V{top + side}M{left} {y:.1f}H{left + side}" '
            f'stroke="{stroke}" fill="none"/>'
        )
        label = f"{tick:g}".replace("-", "\u2212")
        parts.append(text(x, top + side + 18, label, anchor="middle", size=12, fill=muted))
        parts.append(text(left - 8, y + 4, label, anchor="end", size=12, fill=muted))

    # Means of ten 1-9 ratings lie on a 0.025 grid. Edges halfway between grid points put exactly
    # two values in every bin; edges on the grid would show a false comb pattern.
    edges = np.arange(42) * 0.05 - 1.0125
    width = 0.05 / 2 * side - 2
    valence_counts, _ = np.histogram(dev["valence"], bins=edges)
    arousal_counts, _ = np.histogram(dev["arousal"], bins=edges)
    for start, count in zip(edges, valence_counts, strict=False):
        height = count / max(valence_counts) * bar_area
        if count:
            parts.append(
                f'<rect x="{x_of(start) + 1:.1f}" y="{top - gap - height:.1f}" '
                f'width="{width:.1f}" height="{height:.1f}" fill="{mark}"/>'
            )
    for start, count in zip(edges, arousal_counts, strict=False):
        if count:
            parts.append(
                f'<rect x="{left + side + gap}" y="{y_of(start + 0.05) + 1:.1f}" '
                f'width="{count / max(arousal_counts) * bar_area:.1f}" height="{width:.1f}" '
                f'fill="{mark}"/>'
            )

    dots = "".join(
        f'<circle cx="{x_of(v):.1f}" cy="{y_of(a):.1f}" r="4"/>'
        for v, a in zip(dev["valence"], dev["arousal"], strict=True)
    )
    parts.append(f'<g fill="{mark}" fill-opacity="0.55" stroke="#ffffff">{dots}</g>')

    counts = Counter(dev["quadrant"])
    corners = {
        "Q1": (left + side - 8, top + 20, "end", "happy / excited"),
        "Q2": (left + 8, top + 20, "start", "tense / angry"),
        "Q3": (left + 8, top + side - 26, "start", "sad / low"),
        "Q4": (left + side - 8, top + side - 26, "end", "calm / relaxed"),
    }
    for quadrant, (x, y, anchor, name) in corners.items():
        share = f"{counts[quadrant]} songs ({counts[quadrant] / len(dev):.0%})"
        parts.append(text(x, y, f"{quadrant} {name}", anchor=anchor, size=13, fill=ink))
        parts.append(text(x, y + 16, share, anchor=anchor, size=13, fill=ink))

    total_width, total_height = left + side + gap + bar_area + 16, top + side + 52
    middle = left + side / 2
    title = f"DEAM labels, {len(dev):,} development songs (shaded: ambiguous band)"
    parts.append(text(middle, 24, title, anchor="middle", size=15, fill=ink))
    parts.append(
        text(
            middle,
            top + side + 40,
            "Valence (negative to positive)",
            anchor="middle",
            size=13,
            fill=ink,
        )
    )
    parts.append(
        f'<g transform="translate(18 {top + side / 2:.1f}) rotate(-90)">'
        + text(0, 0, "Arousal (calm to energetic)", anchor="middle", size=13, fill=ink)
        + "</g>"
    )
    body = "\n".join(parts)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total_width} {total_height}" '
        f'width="{total_width}" height="{total_height}" role="img" '
        f'font-family="system-ui, sans-serif"><title>{title}</title>\n'
        f'<rect width="100%" height="100%" fill="#ffffff"/>\n{body}\n</svg>\n'
    )
