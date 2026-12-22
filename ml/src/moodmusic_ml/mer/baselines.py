"""Baselines every model must beat (ML_STRATEGY.md section 5.5, EXP-B1).

The mean baseline predicts the training-set mean for every song. Its CCC is 0 by construction
(a constant has no covariance with the labels), so its useful numbers are RMSE and MAE: the error
of knowing nothing about the audio.
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Sequence
from typing import Any

import pandas as pd

from moodmusic_core.metrics import regression_report
from moodmusic_ml.mer.splits import dev_folds

DIMENSIONS = ("valence", "arousal")


class MeanBaseline:
    def __init__(self) -> None:
        self.mean_: float | None = None

    def fit(self, y: Sequence[float]) -> MeanBaseline:
        if len(y) == 0:
            raise ValueError("cannot fit on an empty training set")
        self.mean_ = math.fsum(float(v) for v in y) / len(y)
        return self

    def predict(self, n: int) -> list[float]:
        if self.mean_ is None:
            raise RuntimeError("fit before predict")
        return [self.mean_] * n


def _summarise(values: list[float]) -> dict[str, float | None]:
    finite = [v for v in values if math.isfinite(v)]
    if not finite:
        return {"mean": None, "std": None}
    return {
        "mean": statistics.fmean(finite),
        "std": statistics.stdev(finite) if len(finite) > 1 else 0.0,
    }


def evaluate_mean_baseline(
    data: pd.DataFrame, dev_ids: Sequence[int], *, n_splits: int, seed: int, repeats: int = 1
) -> dict[str, Any]:
    """Repeated grouped K-fold on the development set only. The test set is never touched."""
    dev = data.set_index("song_id").loc[list(dev_ids)].reset_index()
    folds = [
        (repeat, index, train_ids, validation_ids)
        for repeat in range(repeats)
        for index, (train_ids, validation_ids) in enumerate(
            dev_folds(
                dev["song_id"].tolist(),
                dev["group"].tolist(),
                n_splits=n_splits,
                seed=seed + repeat,
            )
        )
    ]
    by_id = dev.set_index("song_id")

    per_fold: list[dict[str, Any]] = []
    for repeat, index, train_ids, validation_ids in folds:
        fold: dict[str, Any] = {
            "repeat": repeat,
            "fold": index,
            "train_size": len(train_ids),
            "validation_size": len(validation_ids),
        }
        for dimension in DIMENSIONS:
            model = MeanBaseline().fit(by_id.loc[train_ids, dimension].tolist())
            truth = by_id.loc[validation_ids, dimension].tolist()
            fold[dimension] = regression_report(truth, model.predict(len(truth)))
        per_fold.append(fold)

    aggregate = {
        dimension: {
            metric: _summarise([fold[dimension][metric] for fold in per_fold])
            for metric in per_fold[0][dimension]
        }
        for dimension in DIMENSIONS
    }
    return {"n_splits": n_splits, "repeats": repeats, "per_fold": per_fold, "aggregate": aggregate}
