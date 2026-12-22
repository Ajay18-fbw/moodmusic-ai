"""Exploratory analysis of DEAM for R1 (roadmap item 0.12), on the development set only.

The test songs are never read here: choices suggested by looking at them would make the final
test result optimistic.
"""

from __future__ import annotations

import statistics
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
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


def plot_labels(data: pd.DataFrame, dev_ids: Sequence[int], path: Path) -> None:
    """Valence-arousal scatter of the development songs, with marginal histograms."""
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    ink, muted, grid, mark, band = "#191919", "#666666", "#e4e4e4", "#257de0", "#f3f3f3"
    dev = data[data["song_id"].isin(set(dev_ids))]
    figure = Figure(figsize=(7.2, 7.2), dpi=150, facecolor="white", layout="constrained")
    FigureCanvasAgg(figure)
    axes = figure.subplot_mosaic(
        [["top", "."], ["main", "right"]],
        width_ratios=[5, 1],
        height_ratios=[1, 5],
    )
    main, top, right = axes["main"], axes["top"], axes["right"]

    main.axvspan(-AMBIGUITY_MARGIN, AMBIGUITY_MARGIN, color=band, linewidth=0, zorder=0)
    main.axhspan(-AMBIGUITY_MARGIN, AMBIGUITY_MARGIN, color=band, linewidth=0, zorder=0)
    main.axhline(0, color=muted, linewidth=0.8, zorder=1)
    main.axvline(0, color=muted, linewidth=0.8, zorder=1)
    main.scatter(
        dev["valence"],
        dev["arousal"],
        s=22,
        color=mark,
        alpha=0.55,
        edgecolors="white",
        linewidths=0.5,
        zorder=2,
    )
    counts = Counter(dev["quadrant"])
    corners = {
        "Q1": (0.97, 0.97, "right", "top", "happy / excited"),
        "Q2": (-0.97, 0.97, "left", "top", "tense / angry"),
        "Q3": (-0.97, -0.97, "left", "bottom", "sad / low"),
        "Q4": (0.97, -0.97, "right", "bottom", "calm / relaxed"),
    }
    for quadrant, (x, y, horizontal, vertical, name) in corners.items():
        share = counts[quadrant] / len(dev)
        main.text(
            x,
            y,
            f"{quadrant} {name}\n{counts[quadrant]} songs ({share:.0%})",
            ha=horizontal,
            va=vertical,
            color=ink,
            fontsize=9,
        )
    ticks = [-1, -0.5, 0, 0.5, 1]
    main.set(xlim=(-1, 1), ylim=(-1, 1), xticks=ticks, yticks=ticks)
    main.set_xlabel("Valence (negative to positive)", color=ink)
    main.set_ylabel("Arousal (calm to energetic)", color=ink)

    # Means of ten 1-9 ratings lie on a 0.025 grid. Edges halfway between grid points put exactly
    # two values in every bin; edges on the grid would show a false comb pattern.
    bins = (np.arange(42) * 0.05 - 1.0125).tolist()
    top.hist(dev["valence"], bins=bins, color=mark, rwidth=0.85)
    right.hist(dev["arousal"], bins=bins, color=mark, rwidth=0.85, orientation="horizontal")
    top.set(xlim=(-1, 1), xticks=[], yticks=[])
    right.set(ylim=(-1, 1), xticks=[], yticks=[])
    for axis in (main, top, right):
        axis.tick_params(colors=muted, length=0, labelsize=9)
        for side in axis.spines.values():
            side.set_visible(False)
    main.set_axisbelow(True)
    main.grid(color=grid, linewidth=0.6)
    figure.suptitle(
        f"DEAM labels, {len(dev):,} development songs (shaded: ambiguous band)",
        color=ink,
        fontsize=11,
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(path, metadata={"Software": None})
