"""Synthetic stand-ins for DEAM files. Shapes mimic the real CSVs (leading spaces in headers,
per-year metadata files with different columns); the values are random and mean nothing."""

import random
from pathlib import Path

import pytest

SONGS = 168
SONGS_WITH_ARTIST = 120
ARTISTS = 42


def write_synthetic_deam(root: Path, *, seed: int = 7) -> Path:
    rng = random.Random(seed)
    song_ids = list(range(2, SONGS + 2))
    rows = [
        f"{song_id}, {rng.uniform(1.5, 8.5):.2f}, {rng.uniform(0.5, 2.0):.2f}, "
        f"{rng.uniform(1.5, 8.5):.2f}, {rng.uniform(0.5, 2.0):.2f}"
        for song_id in song_ids
    ]
    header = "song_id, valence_mean, valence_std, arousal_mean, arousal_std"
    annotations = root / "annotations" / "annotations averaged per song" / "song_level"
    annotations.mkdir(parents=True)
    (annotations / "static_annotations_averaged_songs_1_2000.csv").write_text(
        "\n".join([header, *rows[:140]]) + "\n", encoding="utf-8"
    )
    (annotations / "static_annotations_averaged_songs_2000_2058.csv").write_text(
        "\n".join([header, *rows[140:]]) + "\n", encoding="utf-8"
    )

    metadata = root / "metadata"
    metadata.mkdir()
    with_artist = song_ids[:SONGS_WITH_ARTIST]
    lines = ["song_id,file_name,Artist,Song title"]
    for song_id in with_artist:
        # Vary case and spacing: grouping must normalise them to one artist.
        name = f"Artist {song_id % ARTISTS}" if song_id % 2 else f"  artist   {song_id % ARTISTS} "
        lines.append(f"{song_id},{song_id}.mp3,{name},Song {song_id}")
    (metadata / "metadata_2013.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    later = ["id,genre", *(f"{song_id},Electronic" for song_id in song_ids[SONGS_WITH_ARTIST:])]
    (metadata / "metadata_2015.csv").write_text("\n".join(later) + "\n", encoding="utf-8")
    return root


@pytest.fixture
def deam_dir(tmp_path: Path) -> Path:
    return write_synthetic_deam(tmp_path / "deam")


@pytest.fixture
def deam_counts() -> dict[str, int]:
    return {"songs": SONGS, "with_artist": SONGS_WITH_ARTIST, "artists": ARTISTS}
