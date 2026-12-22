"""EXP-B1: classical models on handcrafted features, with nested grouped cross-validation.

Outer folds estimate performance; inner folds, built from the outer training part only, choose the
hyperparameters. Both group by artist. Imputation and scaling live inside the pipeline, so they are
fitted on training songs only. The test set is not touched here.
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.metrics import make_scorer
from sklearn.model_selection import GroupKFold, RandomizedSearchCV
from sklearn.neural_network import MLPRegressor
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVR

from moodmusic_core.metrics import ccc, regression_report
from moodmusic_ml.mer.ridge import ClosedFormRidge
from moodmusic_ml.mer.splits import dev_folds

MODELS = ("ridge", "svr", "random_forest", "gradient_boosting", "mlp")
"""Simplest first: ties go to the earlier model (section 5.12)."""


def build(model: str, seed: int) -> tuple[Pipeline, dict[str, Any]]:
    """The pipeline and its search space."""
    spaces: dict[str, tuple[Any, dict[str, Any]]] = {
        "ridge": (ClosedFormRidge(), {"alpha": stats.loguniform(1e-2, 1e4)}),
        "svr": (
            SVR(kernel="rbf"),
            {
                "C": stats.loguniform(1e-2, 1e1),
                "gamma": stats.loguniform(1e-4, 1e-1),
                "epsilon": stats.uniform(0.02, 0.18),
            },
        ),
        "random_forest": (
            RandomForestRegressor(n_estimators=200, random_state=seed),
            {
                "max_features": stats.uniform(0.1, 0.5),
                "min_samples_leaf": stats.randint(1, 12),
            },
        ),
        "gradient_boosting": (
            HistGradientBoostingRegressor(early_stopping=False, random_state=seed),
            {
                "learning_rate": stats.loguniform(0.02, 0.2),
                "max_iter": stats.randint(80, 300),
                "max_leaf_nodes": stats.randint(4, 24),
                "min_samples_leaf": stats.randint(10, 50),
                "l2_regularization": stats.loguniform(1e-2, 1e1),
            },
        ),
        "mlp": (
            MLPRegressor(early_stopping=True, max_iter=400, random_state=seed),
            {
                "hidden_layer_sizes": [(32,), (64,), (64, 32)],
                "alpha": stats.loguniform(1e-3, 1e1),
                "learning_rate_init": stats.loguniform(3e-4, 1e-2),
            },
        ),
    }
    if model not in spaces:
        raise ValueError(f"unknown model {model!r}; choose from {MODELS}")
    estimator, space = spaces[model]
    pipeline = Pipeline(
        [
            ("impute", SimpleImputer(strategy="median")),
            ("scale", StandardScaler()),
            ("model", estimator),
        ]
    )
    return pipeline, {f"model__{name}": values for name, values in space.items()}


def nested_cv(
    data: pd.DataFrame,
    feature_columns: Sequence[str],
    dimension: str,
    model: str,
    *,
    outer_splits: int,
    repeats: int,
    inner_splits: int,
    candidates: int,
    seed: int,
    workers: int,
) -> dict[str, Any]:
    """Scores per outer fold plus out-of-fold predictions of the first repeat."""
    by_id = data.set_index("song_id")
    per_fold: list[dict[str, Any]] = []
    out_of_fold: dict[str, float] = {}
    for repeat in range(repeats):
        folds = dev_folds(
            data["song_id"].tolist(),
            data["group"].tolist(),
            n_splits=outer_splits,
            seed=seed + repeat,
        )
        for index, (train_ids, validation_ids) in enumerate(folds):
            train, validation = by_id.loc[train_ids], by_id.loc[validation_ids]
            pipeline, space = build(model, seed)
            search = RandomizedSearchCV(
                pipeline,
                space,
                n_iter=candidates,
                scoring=make_scorer(ccc),
                cv=GroupKFold(n_splits=inner_splits, shuffle=True, random_state=seed + repeat),
                random_state=seed + 100 * repeat + index,
                n_jobs=workers,
                error_score="raise",
            )
            search.fit(
                train[list(feature_columns)].to_numpy(), train[dimension], groups=train["group"]
            )
            predicted = search.predict(validation[list(feature_columns)].to_numpy())
            if repeat == 0:
                out_of_fold.update(
                    zip(map(str, validation_ids), map(float, predicted), strict=True)
                )
            per_fold.append(
                {
                    "repeat": repeat,
                    "fold": index,
                    **regression_report(validation[dimension].tolist(), predicted.tolist()),
                    "best_params": {k: _plain(v) for k, v in search.best_params_.items()},
                }
            )
    return {"per_fold": per_fold, "out_of_fold": out_of_fold}


def label_reference(
    data: pd.DataFrame, known: str, target: str, *, outer_splits: int, repeats: int, seed: int
) -> list[float]:
    """CCC per fold when ``target`` is predicted by a straight line from the *true* ``known`` label.

    No model can do this in practice: it shows how much of one score the correlation between the
    two labels explains. A valence model below this level may only be hearing energy.
    """
    by_id = data.set_index("song_id")
    scores = []
    for repeat in range(repeats):
        for train_ids, validation_ids in dev_folds(
            data["song_id"].tolist(),
            data["group"].tolist(),
            n_splits=outer_splits,
            seed=seed + repeat,
        ):
            train, validation = by_id.loc[train_ids], by_id.loc[validation_ids]
            slope, intercept = np.polyfit(train[known], train[target], deg=1)
            predicted = slope * validation[known] + intercept
            scores.append(ccc(validation[target].tolist(), predicted.tolist()))
    return scores


def _plain(value: Any) -> Any:
    return value.item() if isinstance(value, np.generic) else value


def corrected_t_test(
    first: Sequence[float], second: Sequence[float], *, test_train_ratio: float
) -> dict[str, float]:
    """Nadeau & Bengio's corrected resampled t-test on paired fold scores.

    Cross-validation folds share training songs, so their scores are not independent and the
    ordinary t-test is far too confident. The correction adds the test/train size ratio to 1/n.
    """
    differences = [a - b for a, b in zip(first, second, strict=True)]
    n = len(differences)
    if n < 2:
        raise ValueError("need at least two paired scores")
    mean, variance = statistics.fmean(differences), statistics.variance(differences)
    error = math.sqrt((1 / n + test_train_ratio) * variance)
    margin = float(stats.t.ppf(0.975, n - 1)) * error
    p_value = 1.0 if error == 0 else float(2 * stats.t.sf(abs(mean) / error, n - 1))
    return {"difference": mean, "ci_low": mean - margin, "ci_high": mean + margin, "p": p_value}


def slice_report(data: pd.DataFrame, predictions: Mapping[str, float], dimension: str) -> Any:
    """Out-of-fold results per quadrant, year, arousal band and ambiguity (sections 5.3, 5.7)."""
    scored = data.assign(predicted=data["song_id"].astype(str).map(predictions))
    slices = {
        "all": scored,
        **{f"quadrant {q}": g for q, g in scored.groupby("quadrant")},
        **{f"year {y}": g for y, g in scored.groupby("subset")},
        **{
            f"arousal {band}": g
            for band, g in scored.groupby(
                pd.qcut(scored["arousal"], 3, labels=["low", "middle", "high"]), observed=True
            )
        },
        "clear songs": scored[~scored["ambiguous"]],
    }
    report = {}
    for name, group in slices.items():
        metrics = regression_report(group[dimension].tolist(), group["predicted"].tolist())
        bias = float((group["predicted"] - group[dimension]).mean())
        report[name] = {"songs": len(group), "bias": bias, **metrics}
    return report


def summarise(records: Mapping[str, Any]) -> dict[str, Any]:
    """Mean and spread of every metric, plus a paired test of each model against the best."""
    summary: dict[str, Any] = {}
    for dimension in ("valence", "arousal"):
        folds = {name: r["results"][dimension]["per_fold"] for name, r in records.items()}
        table = {
            name: {
                metric: {
                    "mean": statistics.fmean(fold[metric] for fold in per_fold),
                    "std": statistics.stdev(fold[metric] for fold in per_fold),
                }
                for metric in ("ccc", "pearson", "rmse", "mae", "r2")
            }
            for name, per_fold in folds.items()
        }
        best = max(table, key=lambda name: table[name]["ccc"]["mean"])
        best_scores = [fold["ccc"] for fold in folds[best]]
        outer_splits = next(iter(records.values()))["config"]["outer_splits"]
        summary[dimension] = {
            "best": best,
            "models": table,
            "best_minus_other_ccc": {
                name: corrected_t_test(
                    best_scores,
                    [fold["ccc"] for fold in per_fold],
                    test_train_ratio=1 / (outer_splits - 1),
                )
                for name, per_fold in folds.items()
                if name != best
            },
        }
    return summary
