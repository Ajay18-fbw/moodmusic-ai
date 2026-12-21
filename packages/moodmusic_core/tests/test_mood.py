import math

import pytest
from hypothesis import given
from hypothesis import strategies as st

from moodmusic_core.mood import MoodPoint, from_nine_point_scale

in_range = st.floats(min_value=-1.0, max_value=1.0, allow_nan=False)


@given(in_range, in_range)
def test_accepts_every_point_in_range(valence: float, arousal: float) -> None:
    point = MoodPoint(valence, arousal)
    assert point.valence == valence
    assert point.arousal == arousal


@pytest.mark.parametrize(
    ("valence", "arousal"),
    [(1.01, 0.0), (0.0, -1.5), (math.nan, 0.0), (0.0, math.inf)],
)
def test_rejects_out_of_range_or_non_finite(valence: float, arousal: float) -> None:
    with pytest.raises(ValueError, match="must be a finite number"):
        MoodPoint(valence, arousal)


@given(in_range, in_range, in_range, in_range)
def test_distance_is_symmetric_and_bounded(a: float, b: float, c: float, d: float) -> None:
    p, q = MoodPoint(a, b), MoodPoint(c, d)
    assert p.distance_to(q) == pytest.approx(q.distance_to(p))
    assert 0.0 <= p.distance_to(q) <= 2 * math.sqrt(2) + 1e-12


@pytest.mark.parametrize(("rating", "expected"), [(1, -1.0), (5, 0.0), (9, 1.0), (7, 0.5)])
def test_nine_point_scale_mapping(rating: float, expected: float) -> None:
    assert from_nine_point_scale(rating) == pytest.approx(expected)


@pytest.mark.parametrize("rating", [0.99, 9.01, math.nan])
def test_nine_point_scale_rejects_out_of_range(rating: float) -> None:
    with pytest.raises(ValueError, match=r"expected a rating in \[1, 9\]"):
        from_nine_point_scale(rating)
