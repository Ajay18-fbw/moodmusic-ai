import math

import pytest
from hypothesis import given
from hypothesis import strategies as st

from moodmusic_core.metrics import ccc, mae, pearson, r2, regression_report, rmse

# Labels on a 0.001 grid: realistic, and avoids float underflow in squared deviations.
values = st.integers(min_value=-1000, max_value=1000).map(lambda i: i / 1000)
paired = st.integers(min_value=2, max_value=60).flatmap(
    lambda n: st.tuples(
        st.lists(values, min_size=n, max_size=n), st.lists(values, min_size=n, max_size=n)
    )
)


def test_known_values() -> None:
    y = [1.0, 2.0, 3.0, 4.0]
    p = [1.5, 2.0, 2.5, 5.0]
    assert rmse(y, p) == pytest.approx(math.sqrt((0.25 + 0 + 0.25 + 1) / 4))
    assert mae(y, p) == pytest.approx(0.5)
    assert r2(y, p) == pytest.approx(1 - 1.5 / 5.0)
    # Hand-computed: population var(y)=1.25, var(p)=1.8125, cov=1.375, means 2.5 and 2.75.
    assert ccc(y, p) == pytest.approx(2 * 1.375 / (1.25 + 1.8125 + 0.0625))
    assert ccc(y, p) == pytest.approx(0.88)


def test_perfect_correlation_with_bias_is_penalised_by_ccc_only() -> None:
    y = [-0.5, 0.0, 0.5, 0.8]
    shifted = [v + 0.3 for v in y]
    assert pearson(y, shifted) == pytest.approx(1.0)
    assert ccc(y, shifted) < 0.9


def test_constant_prediction_scores_zero_ccc_and_undefined_pearson() -> None:
    y = [-0.4, 0.1, 0.3, 0.6]
    mean_prediction = [0.15] * 4
    assert ccc(y, mean_prediction) == 0.0
    assert math.isnan(pearson(y, mean_prediction))
    assert r2(y, mean_prediction) == pytest.approx(0.0)


def test_report_contains_every_metric() -> None:
    assert set(regression_report([0.0, 1.0], [0.1, 0.9])) == {"ccc", "pearson", "rmse", "mae", "r2"}


@pytest.mark.parametrize(
    ("y_true", "y_pred"),
    [([], []), ([1.0], [1.0, 2.0]), ([math.nan], [0.0]), ([0.0], [math.inf])],
)
def test_rejects_bad_input(y_true: list[float], y_pred: list[float]) -> None:
    with pytest.raises(ValueError, match=r"metrics need|length mismatch"):
        rmse(y_true, y_pred)


@given(paired)
def test_ccc_is_bounded_symmetric_and_at_most_abs_pearson(
    pair: tuple[list[float], list[float]],
) -> None:
    y, p = pair
    c = ccc(y, p)
    if math.isnan(c):
        return
    assert -1.0 <= c <= 1.0
    assert c == pytest.approx(ccc(p, y), abs=1e-12)
    r = pearson(y, p)
    if not math.isnan(r):
        assert abs(c) <= abs(r) + 1e-9


@given(st.lists(values, min_size=2, max_size=60))
def test_identity_is_perfect(y: list[float]) -> None:
    assert rmse(y, y) == 0.0
    assert mae(y, y) == 0.0
    if len(set(y)) > 1:
        assert ccc(y, y) == pytest.approx(1.0)
