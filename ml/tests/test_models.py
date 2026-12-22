import json
import math
import random
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from sklearn.linear_model import Ridge
from typer.testing import CliRunner

from moodmusic_ml.cli import app
from moodmusic_ml.mer.models import (
    MODELS,
    build,
    corrected_t_test,
    label_reference,
    nested_cv,
    slice_report,
    summarise,
)
from moodmusic_ml.mer.ridge import ClosedFormRidge
from moodmusic_ml.mer.splits import read_ids
from moodmusic_ml.runs import code_digest


@pytest.mark.parametrize("alpha", [0.01, 1.0, 500.0])
def test_closed_form_ridge_matches_scikit_learn(alpha: float) -> None:
    rng = np.random.default_rng(0)
    x = rng.normal(3, 2, (120, 15))
    y = x @ rng.normal(size=15) + 4 + rng.normal(size=120)
    ours, reference = ClosedFormRidge(alpha).fit(x, y), Ridge(alpha=alpha).fit(x, y)
    np.testing.assert_allclose(ours.coef_, reference.coef_, atol=1e-6)
    assert ours.intercept_ == pytest.approx(reference.intercept_, abs=1e-6)
    np.testing.assert_allclose(ours.predict(x), reference.predict(x), atol=1e-6)
    with pytest.raises(ValueError, match="positive"):
        ClosedFormRidge(0).fit(x, y)


def _songs(signal: float) -> pd.DataFrame:
    """200 songs by 50 artists. Labels depend on feature_a (scaled by ``signal``), never on artist."""
    rng = random.Random(4)
    rows = []
    for song in range(200):
        a, b = rng.gauss(0, 1), rng.gauss(0, 1)
        valence = max(-1.0, min(1.0, signal * 0.3 * a + rng.gauss(0, 0.05 if signal else 0.3)))
        rows.append((song, f"artist {song % 50}", a, b if song % 20 else math.nan, valence))
    data = pd.DataFrame(rows, columns=["song_id", "group", "a", "b", "valence"])
    return data.assign(
        arousal=[rng.uniform(-1, 1) for _ in rows],
        quadrant=["Q1" if v > 0 else "Q3" for v in data["valence"]],
        subset=["2013" if s < 100 else "2014" for s in data["song_id"]],
        ambiguous=data["valence"].abs() < 0.1,
    )


CV = {"outer_splits": 4, "repeats": 1, "inner_splits": 3, "candidates": 3, "seed": 1, "workers": 1}


def test_nested_cv_finds_a_real_signal_and_covers_every_song() -> None:
    data = _songs(signal=1.0)
    result = nested_cv(data, ["a", "b"], "valence", "ridge", **{**CV, "candidates": 15})
    assert len(result["per_fold"]) == 4
    assert min(fold["ccc"] for fold in result["per_fold"]) > 0.9
    assert set(result["out_of_fold"]) == {str(s) for s in data["song_id"]}
    report = slice_report(data, result["out_of_fold"], "valence")
    assert report["all"]["songs"] == 200
    assert {"quadrant Q1", "year 2014", "clear songs", "arousal low"} <= set(report)


def test_nested_cv_reports_nothing_when_there_is_nothing() -> None:
    result = nested_cv(_songs(signal=0.0), ["a", "b"], "valence", "ridge", **CV)
    assert abs(np.mean([fold["ccc"] for fold in result["per_fold"]])) < 0.15


@pytest.mark.parametrize("model", MODELS)
def test_every_model_fits_with_missing_values(model: str) -> None:
    data = _songs(signal=1.0)
    pipeline, space = build(model, seed=1)
    assert set(space) <= set(pipeline.get_params())
    predicted = pipeline.fit(data[["a", "b"]], data["valence"]).predict(data[["a", "b"]])
    assert np.isfinite(predicted).all()


def test_corrected_t_test_is_more_cautious_than_the_ordinary_one() -> None:
    first, second = [0.52, 0.55, 0.50, 0.56, 0.53], [0.50, 0.52, 0.49, 0.52, 0.51]
    corrected = corrected_t_test(first, second, test_train_ratio=0.25)
    ordinary = corrected_t_test(first, second, test_train_ratio=0.0)
    assert corrected["difference"] == pytest.approx(0.024)
    assert corrected["p"] > ordinary["p"]
    assert corrected["ci_low"] < ordinary["ci_low"]
    # By hand: differences .02 .03 .01 .04 .02; variance 1.3e-4; error = sqrt((1/5 + 1/4) * 1.3e-4)
    assert ordinary["difference"] / math.sqrt(1.3e-4 / 5) == pytest.approx(4.7068, abs=1e-3)
    assert corrected["p"] == pytest.approx(0.0350, abs=1e-3)
    assert corrected_t_test(first, first, test_train_ratio=0.25)["p"] == 1.0


def test_cli_features_train_compare(deam_dir: Path, tmp_path: Path) -> None:
    """Extraction reports an unreadable file, and training then refuses to run without it."""
    import soundfile

    runner = CliRunner()
    split, audio = tmp_path / "split", tmp_path / "audio"
    audio.mkdir()
    rng = np.random.default_rng(2)
    for song in range(2, 170):
        soundfile.write(audio / f"{song}.mp3", rng.normal(0, 0.05, 4 * 22050), 22050)
    (audio / "2.mp3").write_bytes(b"not audio")

    common = ["--deam-dir", str(deam_dir), "--split-dir", str(split)]
    made = runner.invoke(app, ["r1", "split", "--deam-dir", str(deam_dir), "--out", str(split)])
    assert made.exit_code == 0
    cache = ["--features-dir", str(tmp_path / "cache")]
    first = runner.invoke(app, ["r1", "features", str(audio), *cache, "--workers", "2"])
    assert first.exit_code == 0, first.output
    report = json.loads(next((tmp_path / "cache").rglob("report.json")).read_text("utf-8"))
    assert report["extracted"] == 167
    assert list(report["failures"]) == ["2"]
    again = runner.invoke(app, ["r1", "features", str(audio), *cache])
    assert "already extracted" in again.output

    # Song 2 is a development song without features: dropping it silently would change the split.
    assert 2 in read_ids(split / "dev_ids.txt")
    trained = runner.invoke(app, ["r1", "train", *common, *cache, "--model", "ridge"])
    assert trained.exit_code != 0
    assert not (tmp_path / "f1_ridge.json").exists()


def _record(scores: list[float]) -> dict[str, object]:
    folds = [{"ccc": s, "pearson": s, "rmse": 1 - s, "mae": 1 - s, "r2": s} for s in scores]
    results = {"valence": {"per_fold": folds}, "arousal": {"per_fold": folds}}
    return {"config": {"outer_splits": 5}, "results": results}


def test_comparison_ranks_by_ccc_and_tests_against_the_best() -> None:
    summary = summarise({"ridge": _record([0.4, 0.42, 0.38]), "svr": _record([0.6, 0.63, 0.59])})
    assert summary["valence"]["best"] == "svr"
    assert summary["valence"]["best_minus_other_ccc"]["ridge"]["difference"] == pytest.approx(
        0.62 / 3
    )


def test_label_reference_measures_the_link_between_labels() -> None:
    data = _songs(signal=1.0)
    linked = data.assign(arousal=2 * data["valence"] + 0.1)
    arguments = {"outer_splits": 4, "repeats": 1, "seed": 1}
    assert min(label_reference(linked, "arousal", "valence", **arguments)) > 0.999
    assert abs(np.mean(label_reference(data, "arousal", "valence", **arguments))) < 0.15


def test_code_digest_follows_the_code_but_not_line_endings(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_bytes(b"x = 1\ny = 2\n")
    original = code_digest(tmp_path)
    (tmp_path / "a.py").write_bytes(b"x = 1\r\ny = 2\r\n")
    assert code_digest(tmp_path) == original
    (tmp_path / "a.py").write_bytes(b"x = 1\ny = 3\n")
    assert code_digest(tmp_path) != original
