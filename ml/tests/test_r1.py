import json
from pathlib import Path

import pandas as pd
import pytest
from typer.testing import CliRunner

from moodmusic_ml.cli import app
from moodmusic_ml.mer.baselines import MeanBaseline, evaluate_mean_baseline
from moodmusic_ml.mer.deam import (
    ANNOTATION_GLOB,
    METADATA_GLOB,
    attach_groups,
    find_files,
    load_metadata,
    load_static_annotations,
    quadrant_of,
)
from moodmusic_ml.mer.splits import grouped_holdout, read_ids, write_split


def _data(deam_dir: Path) -> pd.DataFrame:
    return attach_groups(
        load_static_annotations(find_files(deam_dir, ANNOTATION_GLOB)),
        load_metadata(find_files(deam_dir, METADATA_GLOB)),
    )


def test_annotations_are_rescaled_and_labelled(deam_dir: Path, deam_counts: dict[str, int]) -> None:
    data = load_static_annotations(find_files(deam_dir, ANNOTATION_GLOB))
    assert len(data) == deam_counts["songs"]
    assert data["valence"].between(-1, 1).all()
    assert data["arousal"].between(-1, 1).all()
    first = data.iloc[0]
    assert first["valence"] == pytest.approx((first["valence_mean"] - 5) / 4)
    assert first["valence_std_rescaled"] == pytest.approx(first["valence_std"] / 4)
    assert set(data["quadrant"]) == {"Q1", "Q2", "Q3", "Q4"}


@pytest.mark.parametrize(
    ("valence", "arousal", "expected"),
    [(0.5, 0.5, "Q1"), (-0.5, 0.5, "Q2"), (-0.5, -0.5, "Q3"), (0.5, -0.5, "Q4"), (0.0, 0.0, "Q1")],
)
def test_quadrants(valence: float, arousal: float, expected: str) -> None:
    assert quadrant_of(valence, arousal) == expected


def test_annotation_errors_are_loud(tmp_path: Path) -> None:
    bad_scale = tmp_path / "static_annotations_averaged_songs_1_2.csv"
    bad_scale.write_text("song_id, valence_mean, arousal_mean\n1, 9.5, 5\n", encoding="utf-8")
    with pytest.raises(ValueError, match=r"\[1, 9\]"):
        load_static_annotations([bad_scale])
    missing = tmp_path / "missing.csv"
    missing.write_text("song_id, valence_mean\n1, 5\n", encoding="utf-8")
    with pytest.raises(ValueError, match="missing columns"):
        load_static_annotations([missing])


def test_artist_grouping_normalises_names_and_counts_fallbacks(
    deam_dir: Path, deam_counts: dict[str, int]
) -> None:
    data = _data(deam_dir)
    assert int(data["group_is_fallback"].sum()) == deam_counts["songs"] - deam_counts["with_artist"]
    real = data.loc[~data["group_is_fallback"], "group"]
    assert real.nunique() == deam_counts["artists"]  # "Artist 7" and "  artist   7 " are one group
    assert set(data["subset"]) == {"2013", "2015"}


def test_holdout_is_grouped_stratified_and_reproducible(deam_dir: Path) -> None:
    data = _data(deam_dir)
    args = (data["song_id"].tolist(), data["group"].tolist(), data["quadrant"].tolist())
    split = grouped_holdout(*args, seed=11)
    groups = dict(zip(data["song_id"], data["group"], strict=True))
    assert not {groups[i] for i in split.test_ids} & {groups[i] for i in split.dev_ids}
    assert set(split.test_ids) | set(split.dev_ids) == set(data["song_id"])
    assert 0.08 < split.info["actual_test_fraction"] < 0.22
    assert set(split.info["test_strata"]) == {"Q1", "Q2", "Q3", "Q4"}
    assert grouped_holdout(*args, seed=11) == split
    assert grouped_holdout(*args, seed=12).test_ids != split.test_ids


def test_frozen_split_is_not_overwritten(deam_dir: Path, tmp_path: Path) -> None:
    data = _data(deam_dir)
    split = grouped_holdout(
        data["song_id"].tolist(), data["group"].tolist(), data["quadrant"].tolist()
    )
    out = tmp_path / "splits"
    write_split(split, out, extra={}, force=False)
    assert tuple(read_ids(out / "test_ids.txt")) == split.test_ids
    with pytest.raises(FileExistsError, match="frozen"):
        write_split(split, out, extra={}, force=False)


def test_mean_baseline_has_zero_ccc_and_real_error(deam_dir: Path) -> None:
    assert MeanBaseline().fit([0.0, 1.0]).predict(3) == [0.5, 0.5, 0.5]
    with pytest.raises(RuntimeError):
        MeanBaseline().predict(1)

    data = _data(deam_dir)
    split = grouped_holdout(
        data["song_id"].tolist(), data["group"].tolist(), data["quadrant"].tolist()
    )
    results = evaluate_mean_baseline(data, split.dev_ids, n_splits=5, seed=1)
    assert len(results["per_fold"]) == 5
    for dimension in ("valence", "arousal"):
        assert results["aggregate"][dimension]["ccc"]["mean"] == 0.0
        assert results["aggregate"][dimension]["rmse"]["mean"] > 0.1
        assert results["aggregate"][dimension]["pearson"]["mean"] is None  # undefined


def test_cli_split_then_baseline(deam_dir: Path, tmp_path: Path) -> None:
    runner = CliRunner()
    split_dir = tmp_path / "splits"
    first = runner.invoke(
        app, ["r1", "split", "--deam-dir", str(deam_dir), "--out", str(split_dir)]
    )
    assert first.exit_code == 0, first.output
    again = runner.invoke(
        app, ["r1", "split", "--deam-dir", str(deam_dir), "--out", str(split_dir)]
    )
    assert again.exit_code == 1

    out = tmp_path / "exp" / "mean.json"
    baseline = runner.invoke(
        app,
        [
            "r1",
            "baseline-mean",
            "--deam-dir",
            str(deam_dir),
            "--split-dir",
            str(split_dir),
            "--out",
            str(out),
        ],
    )
    assert baseline.exit_code == 0, baseline.output
    record = json.loads(out.read_text(encoding="utf-8"))
    assert record["experiment"] == "EXP-B1"
    assert record["seed"] == 20261221
    assert {"git_sha", "code_digest", "packages", "created_at", "manifest_digest"} <= set(record)
    dev_ids = set(read_ids(split_dir / "dev_ids.txt"))
    test_ids = set(read_ids(split_dir / "test_ids.txt"))
    assert record["results"]["repeats"] == 3
    assert sum(f["validation_size"] for f in record["results"]["per_fold"]) == 3 * len(dev_ids)
    assert not dev_ids & test_ids


def test_metadata_quirks_from_the_real_files(tmp_path: Path) -> None:
    """Shapes seen in the real DEAM metadata (values invented): quoted tabs (2013), unquoted
    variable-length tag lists making rows wider than the header (2014), a trailing comma (2015)."""
    (tmp_path / "metadata_2013.csv").write_text(
        'song_id,file_name,Artist,Song title\r\n2,"\t2.mp3","Band One\t","\tSong\t"\r\n',
        encoding="utf-8",
    )
    (tmp_path / "metadata_2014.csv").write_text(
        "Id,Artist,Album,Track,Genre,last.fm labels\r\n"
        "1001,Band Two,Album,Track,Rock,tag-a,tag-b,tag-c,tag-d\r\n"
        "1002,Band Three,Album,Track,Pop,tag-a\r\n"
        "1003,Band Four,Album,Track,Folk,tag-a,tag-b\r\n",
        encoding="utf-8",
    )
    (tmp_path / "metadata_2015.csv").write_text(
        "id,Filename,title,artist,album,genre,\r\n2001,f,Title,Band Five,n/a,Rock,\r\n",
        encoding="utf-8",
    )
    metadata = load_metadata(sorted(tmp_path.glob("metadata_*.csv")))
    assert dict(zip(metadata["song_id"], metadata["artist"], strict=True)) == {
        2: "Band One",
        1001: "Band Two",
        1002: "Band Three",
        1003: "Band Four",
        2001: "Band Five",
    }
