import json
import math
import random
from pathlib import Path
from xml.etree import ElementTree

import pandas as pd
import pytest
from typer.testing import CliRunner

from moodmusic_ml.cli import app
from moodmusic_ml.mer.explore import artist_leakage
from moodmusic_ml.mer.reliability import icc_of_mean, load_ratings, split_half

SHROUT_FLEISS = [
    [9, 2, 5, 8],
    [6, 1, 3, 2],
    [8, 4, 6, 8],
    [7, 1, 2, 6],
    [10, 5, 6, 9],
    [6, 2, 4, 7],
]


def test_icc_matches_the_published_example() -> None:
    """Shrout & Fleiss (1979), table 4: ICC(1,4) = 0.44."""
    assert icc_of_mean(SHROUT_FLEISS) == pytest.approx(0.44, abs=0.005)


def test_icc_extremes_and_errors() -> None:
    assert icc_of_mean([[1, 1], [2, 2], [5, 5]]) == 1.0
    assert icc_of_mean([[1, 5], [2, 5], [3, 5]]) < 0  # songs differ less than raters do
    with pytest.raises(ValueError, match="two songs"):
        icc_of_mean([[1.0, 2.0], [3.0]])


def test_reliability_estimates_recover_a_known_value() -> None:
    """True variance 1, rater noise variance 4, 8 raters: R = 1 / (1 + 4/8) = 0.667."""
    rng = random.Random(3)
    groups = []
    for _ in range(3000):
        truth = rng.gauss(0, 1)
        groups.append([truth + rng.gauss(0, 2) for _ in range(8)])
    assert icc_of_mean(groups) == pytest.approx(2 / 3, abs=0.03)
    assert split_half(groups, repeats=5, seed=1) == pytest.approx(2 / 3, abs=0.03)


def test_ratings_load_from_both_real_layouts(tmp_path: Path) -> None:
    early = tmp_path / "static_annotations_songs_1_2000.csv"
    early.write_text("workerID, SongId, Valence, Arousal\nw1,2,5,1\nw2,2,9,3\n", encoding="utf-8")
    late = tmp_path / "static_annotations_songs_2000_2058.csv"
    late.write_text(
        "SongId, WorkerId, Arousal_Average, Valence_Average, Arousal_Maximum\n2001,w3,7,3,8\n",
        encoding="utf-8",
    )
    ratings = load_ratings([early, late])
    assert ratings.columns.tolist() == ["song_id", "valence", "arousal"]  # no worker IDs
    assert ratings.to_numpy().tolist() == [[2, 0.0, -1.0], [2, 1.0, -0.5], [2001, -0.5, 0.5]]


def test_leakage_appears_only_with_random_folds() -> None:
    """Labels depend on the artist alone, so recognising the artist is the whole task."""
    rng = random.Random(5)
    rows = []
    for artist in range(40):
        level = rng.uniform(-0.8, 0.8)
        for _ in range(6):
            rows.append((len(rows), f"artist {artist}", level, -level))
    data = pd.DataFrame(rows, columns=["song_id", "group", "valence", "arousal"])
    result = artist_leakage(data, n_splits=5, repeats=1, seed=1)
    for dimension in ("valence", "arousal"):
        assert result[dimension]["random_folds_ccc"] > 0.9
        assert result[dimension]["artist_grouped_folds_ccc"] == pytest.approx(0.0, abs=1e-9)


def test_cli_explore_uses_only_development_songs(deam_dir: Path, tmp_path: Path) -> None:
    rng = random.Random(9)
    folder = deam_dir / "annotations" / "annotations per each rater" / "song_level"
    folder.mkdir(parents=True)
    rows = [
        f"w{rater},{song},{rng.randint(1, 9)},{rng.randint(1, 9)}"
        for song in range(2, 170)
        for rater in range(6)
    ]
    (folder / "static_annotations_songs_1_2000.csv").write_text(
        "\n".join(["workerID, SongId, Valence, Arousal", *rows]) + "\n", encoding="utf-8"
    )
    split_dir, out, figure = tmp_path / "split", tmp_path / "eda.json", tmp_path / "fig.svg"
    common = ["--deam-dir", str(deam_dir)]
    runner = CliRunner()
    assert runner.invoke(app, ["r1", "split", *common, "--out", str(split_dir)]).exit_code == 0
    arguments = ["--split-dir", str(split_dir), "--out", str(out), "--figure", str(figure)]
    result = runner.invoke(app, ["r1", "explore", *common, *arguments, "--repeats", "1"])
    assert result.exit_code == 0, result.output

    record = json.loads(out.read_text(encoding="utf-8"))["results"]
    dev_size = len((split_dir / "dev_ids.txt").read_text(encoding="utf-8").split())
    assert record["labels"]["songs"] == record["reliability"]["songs"] == dev_size < 168
    assert record["reliability"]["ratings"] == dev_size * 6
    assert math.isfinite(record["reliability"]["valence"]["icc_of_mean"])
    drawing = ElementTree.fromstring(figure.read_text(encoding="utf-8"))  # noqa: S314 - our own file
    circles = drawing.findall(".//{http://www.w3.org/2000/svg}circle")
    assert len(circles) == dev_size  # one dot per development song, none from the test set
