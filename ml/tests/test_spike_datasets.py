from pathlib import Path

import pytest
from typer.testing import CliRunner

from moodmusic_ml.cli import app
from moodmusic_ml.spikes.datasets import deam_report, mtg_report, parse_mtg_tsv, tag_category

MTG_TSV = (
    "TRACK_ID\tARTIST_ID\tALBUM_ID\tPATH\tDURATION\tTAGS\n"
    "track_0000214\tartist_000014\talbum_000031\t14/214.mp3\t124.6\tgenre---punkrock\tmood/theme---energetic\n"
    "track_0000215\tartist_000014\talbum_000031\t15/215.mp3\t98.0\tgenre---rock\tinstrument---guitar\tmood/theme---energetic\n"
    "track_0000999\tartist_000020\talbum_000040\t99/999.mp3\tn/a\tmood/theme---calm\n"
)


def test_parses_mtg_rows() -> None:
    tracks = parse_mtg_tsv(MTG_TSV.splitlines(keepends=True))
    assert [t.track_id for t in tracks] == [214, 215, 999]
    assert tracks[1].tags == ("genre---rock", "instrument---guitar", "mood/theme---energetic")
    assert tracks[2].duration_s is None
    assert tag_category("mood/theme---calm") == "mood/theme"
    with pytest.raises(ValueError, match="at least 5"):
        parse_mtg_tsv(["track_1\tartist_1\n"])


def test_mtg_report_counts_tags_and_overlap(tmp_path: Path) -> None:
    path = tmp_path / "autotagging.tsv"
    path.write_text(MTG_TSV, encoding="utf-8")
    report = mtg_report([path], jamendo_ids={214, 999, 123456})
    stats = report["files"]["autotagging.tsv"]
    assert stats["tracks"] == 3
    assert stats["artists"] == 2
    assert stats["categories"]["mood/theme"]["unique_tags"] == 2
    assert stats["categories"]["mood/theme"]["top"][0] == ("mood/theme---energetic", 2)
    assert report["jamendo_overlap"] == {
        "catalogue_tracks": 3,
        "in_mtg": 2,
        "share_of_catalogue": 0.6667,
    }


def test_deam_report_on_synthetic_files(deam_dir: Path, deam_counts: dict[str, int]) -> None:
    report = deam_report(deam_dir)
    assert report["songs_annotated"] == deam_counts["songs"]
    assert report["songs_with_artist"] == deam_counts["with_artist"]
    assert report["unique_artists"] == deam_counts["artists"]
    assert report["artist_coverage_by_subset"] == {"2013": 1.0, "2015": 0.0}
    assert sum(report["quadrants"].values()) == deam_counts["songs"]


def test_cli_datasets_writes_report(deam_dir: Path, tmp_path: Path) -> None:
    out = tmp_path / "reports"
    result = CliRunner().invoke(
        app, ["spike", "datasets", "--deam-dir", str(deam_dir), "--out", str(out)]
    )
    assert result.exit_code == 0, result.output
    assert (out / "datasets.json").is_file()
    missing = CliRunner().invoke(app, ["spike", "datasets"])
    assert missing.exit_code == 2
