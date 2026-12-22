"""Ridge regression from its closed form (ML_STRATEGY.md section 5.5).

Minimises ||y - Xw - b||^2 + alpha * ||w||^2. The intercept is not penalised, so centring X and y
removes it from the problem; then w = (X'X + alpha I)^-1 X'y and b = mean(y) - mean(X) w.
"""

from __future__ import annotations

from typing import Any

import numpy as np
from sklearn.base import BaseEstimator, RegressorMixin


class ClosedFormRidge(RegressorMixin, BaseEstimator):  # type: ignore[misc]
    def __init__(self, alpha: float = 1.0) -> None:
        self.alpha = alpha

    def fit(self, X: Any, y: Any) -> ClosedFormRidge:  # noqa: N803 - scikit-learn naming
        features, target = np.asarray(X, dtype=float), np.asarray(y, dtype=float)
        if self.alpha <= 0:
            raise ValueError("alpha must be positive")
        feature_mean, target_mean = features.mean(axis=0), target.mean()
        centred = features - feature_mean
        gram = centred.T @ centred + self.alpha * np.eye(centred.shape[1])
        # Solving the linear system is faster and more accurate than forming the inverse.
        self.coef_ = np.linalg.solve(gram, centred.T @ (target - target_mean))
        self.intercept_ = float(target_mean - feature_mean @ self.coef_)
        self.n_features_in_ = features.shape[1]
        return self

    def predict(self, X: Any) -> np.ndarray:  # noqa: N803
        return np.asarray(np.asarray(X, dtype=float) @ self.coef_ + self.intercept_)
