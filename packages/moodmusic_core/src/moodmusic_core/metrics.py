"""Regression metrics for valence/arousal models (ML_STRATEGY.md section 5.7).

Pure Python on purpose (ADR-004): the API and the offline harness share one implementation,
and the package stays dependency-free. Inputs are any sequences of finite floats, including
NumPy arrays. ``math.fsum`` keeps sums exact enough for a few thousand items.

Undefined cases return ``math.nan`` rather than raising, so a report can show "n/a":
Pearson r and R^2 are undefined when a series has zero variance.
"""

from __future__ import annotations

import math
from collections.abc import Sequence


def _pair(y_true: Sequence[float], y_pred: Sequence[float]) -> tuple[list[float], list[float]]:
    a = [float(v) for v in y_true]
    b = [float(v) for v in y_pred]
    if len(a) != len(b):
        raise ValueError(f"length mismatch: {len(a)} true vs {len(b)} predicted")
    if not a:
        raise ValueError("metrics need at least one item")
    if not all(math.isfinite(v) for v in a + b):
        raise ValueError("metrics need finite values")
    return a, b


def _mean(values: Sequence[float]) -> float:
    first = values[0]
    if all(v == first for v in values):
        return first  # exact: fsum(n * c) / n can be 1 ulp off, leaving phantom variance
    return math.fsum(values) / len(values)


def _population_variance(values: Sequence[float], mean: float) -> float:
    return math.fsum((v - mean) ** 2 for v in values) / len(values)


def rmse(y_true: Sequence[float], y_pred: Sequence[float]) -> float:
    a, b = _pair(y_true, y_pred)
    return math.sqrt(math.fsum((x - y) ** 2 for x, y in zip(a, b, strict=True)) / len(a))


def mae(y_true: Sequence[float], y_pred: Sequence[float]) -> float:
    a, b = _pair(y_true, y_pred)
    return math.fsum(abs(x - y) for x, y in zip(a, b, strict=True)) / len(a)


def r2(y_true: Sequence[float], y_pred: Sequence[float]) -> float:
    """1 - SS_res / SS_tot. NaN when the true values are constant."""
    a, b = _pair(y_true, y_pred)
    mean_a = _mean(a)
    ss_tot = math.fsum((x - mean_a) ** 2 for x in a)
    if ss_tot == 0.0:
        return math.nan
    ss_res = math.fsum((x - y) ** 2 for x, y in zip(a, b, strict=True))
    return 1.0 - ss_res / ss_tot


def pearson(y_true: Sequence[float], y_pred: Sequence[float]) -> float:
    """Pearson correlation. NaN when either series is constant."""
    a, b = _pair(y_true, y_pred)
    mean_a, mean_b = _mean(a), _mean(b)
    cov = math.fsum((x - mean_a) * (y - mean_b) for x, y in zip(a, b, strict=True))
    var_a = math.fsum((x - mean_a) ** 2 for x in a)
    var_b = math.fsum((y - mean_b) ** 2 for y in b)
    if var_a == 0.0 or var_b == 0.0:
        return math.nan
    return max(-1.0, min(1.0, cov / math.sqrt(var_a * var_b)))


def ccc(y_true: Sequence[float], y_pred: Sequence[float]) -> float:
    """Lin's concordance correlation coefficient, the primary MER metric.

    ccc = 2 * cov / (var_true + var_pred + (mean_true - mean_pred)^2), with population moments.
    It is 1 only for perfect agreement. It penalises low correlation, bias and scale mismatch.
    A constant prediction scores 0 (zero covariance). NaN only if both series are the same constant.
    """
    a, b = _pair(y_true, y_pred)
    mean_a, mean_b = _mean(a), _mean(b)
    var_a = _population_variance(a, mean_a)
    var_b = _population_variance(b, mean_b)
    cov = math.fsum((x - mean_a) * (y - mean_b) for x, y in zip(a, b, strict=True)) / len(a)
    denominator = var_a + var_b + (mean_a - mean_b) ** 2
    if denominator == 0.0:
        return math.nan
    return max(-1.0, min(1.0, 2.0 * cov / denominator))


def regression_report(y_true: Sequence[float], y_pred: Sequence[float]) -> dict[str, float]:
    """All section 5.7 metrics for one dimension, keyed by name."""
    return {
        "ccc": ccc(y_true, y_pred),
        "pearson": pearson(y_true, y_pred),
        "rmse": rmse(y_true, y_pred),
        "mae": mae(y_true, y_pred),
        "r2": r2(y_true, y_pred),
    }
