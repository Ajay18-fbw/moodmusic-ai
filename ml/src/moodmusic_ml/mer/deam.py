"""DEAM static (per-song) annotations and metadata (ML_STRATEGY.md section 5.3).

The loaders are deliberately tolerant of header differences between DEAM's CSV files (leading
spaces, capitalisation, "Id" vs "song_id"), because the files were produced in different years.
Anything we cannot interpret raises a ValueError instead of being guessed.
"""

from __future__ import annotations

import csv
import re
import warnings
from collections.abc import Iterable, Sequence
from pathlib import Path

import pandas as pd

from moodmusic_core.mood import from_nine_point_scale

ANNOTATION_GLOB = "static_annotations_averaged_songs_*.csv"
METADATA_GLOB = "metadata_*.csv"
AMBIGUITY_MARGIN = 0.1
"""Items with |valence'| or |arousal'| below this are flagged ambiguous (section 5.3 step 5)."""

_ID_COLUMNS = ("song_id", "id", "track_id")
_ARTIST_COLUMNS = ("artist", "artist_name", "artists")


def normalise_column(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(name).strip().lower()).strip("_")


def find_files(root: Path, pattern: str) -> list[Path]:
    files = sorted(path for path in root.rglob(pattern) if path.is_file())
    if not files:
        raise FileNotFoundError(f"no files matching {pattern!r} under {root}")
    return files


def _read_csv(path: Path) -> pd.DataFrame:
    """Comma-separated, read against the header's column count.

    DEAM's metadata_2014.csv ends each row with an unquoted, variable-length list of last.fm
    tags, so rows can have more fields than the header. Extra trailing fields are dropped (the
    columns we use come first), and ``index_col=False`` stops pandas from silently turning
    leading columns into an index, which would shift every column.
    """
    with path.open(encoding="utf-8", errors="replace", newline="") as handle:
        header_width = len(next(csv.reader(handle), []))
    if header_width == 0:
        raise ValueError(f"{path.name}: empty file or missing header")
    with warnings.catch_warnings():
        # The dropped trailing tags are intentional; pandas warns about "loss of data".
        warnings.simplefilter("ignore", pd.errors.ParserWarning)
        frame = pd.read_csv(
            path,
            sep=",",
            engine="python",
            index_col=False,
            skipinitialspace=True,
            encoding_errors="replace",
            on_bad_lines=lambda fields: fields[:header_width],
        )
    frame.columns = [normalise_column(column) for column in frame.columns]
    return frame


def _first_present(frame: pd.DataFrame, candidates: Sequence[str]) -> str | None:
    return next((column for column in candidates if column in frame.columns), None)


def quadrant_of(valence: float, arousal: float) -> str:
    """Russell-plane quadrant from rescaled values: Q1 +V+A, Q2 -V+A, Q3 -V-A, Q4 +V-A."""
    if arousal >= 0:
        return "Q1" if valence >= 0 else "Q2"
    return "Q4" if valence >= 0 else "Q3"


def load_static_annotations(paths: Iterable[Path]) -> pd.DataFrame:
    """Per-song means (and std when present), rescaled from 1-9 to [-1, 1]."""
    frames = []
    for path in paths:
        frame = _read_csv(path)
        missing = {"song_id", "valence_mean", "arousal_mean"} - set(frame.columns)
        if missing:
            raise ValueError(f"{path.name}: missing columns {sorted(missing)}")
        keep = [
            column
            for column in ("song_id", "valence_mean", "valence_std", "arousal_mean", "arousal_std")
            if column in frame.columns
        ]
        frames.append(frame[keep].assign(source_file=path.name))
    if not frames:
        raise ValueError("no annotation files given")

    data = pd.concat(frames, ignore_index=True)
    data["song_id"] = data["song_id"].astype(int)
    duplicated = data["song_id"][data["song_id"].duplicated()]
    if not duplicated.empty:
        raise ValueError(f"duplicate song ids across annotation files: {sorted(duplicated)[:10]}")

    for dimension in ("valence", "arousal"):
        data[dimension] = data[f"{dimension}_mean"].astype(float).map(from_nine_point_scale)
        if f"{dimension}_std" in data.columns:
            data[f"{dimension}_std_rescaled"] = data[f"{dimension}_std"].astype(float) / 4.0

    data["quadrant"] = [
        quadrant_of(v, a) for v, a in zip(data["valence"], data["arousal"], strict=True)
    ]
    data["ambiguous"] = (data["valence"].abs() < AMBIGUITY_MARGIN) | (
        data["arousal"].abs() < AMBIGUITY_MARGIN
    )
    return data.sort_values("song_id").reset_index(drop=True)


def load_metadata(paths: Iterable[Path]) -> pd.DataFrame:
    """song_id, artist (may be missing), subset (the year in the file name, else the file stem)."""
    frames = []
    for path in paths:
        frame = _read_csv(path)
        id_column = _first_present(frame, _ID_COLUMNS)
        if id_column is None:
            raise ValueError(f"{path.name}: no song id column (looked for {_ID_COLUMNS})")
        artist_column = _first_present(frame, _ARTIST_COLUMNS)
        year = re.search(r"(19|20)\d{2}", path.stem)
        frames.append(
            pd.DataFrame(
                {
                    "song_id": pd.to_numeric(frame[id_column], errors="coerce"),
                    "artist": frame[artist_column] if artist_column else pd.NA,
                    "subset": year.group(0) if year else path.stem,
                    "metadata_file": path.name,
                }
            )
        )
    if not frames:
        raise ValueError("no metadata files given")

    metadata = pd.concat(frames, ignore_index=True).dropna(subset=["song_id"])
    metadata["song_id"] = metadata["song_id"].astype(int)
    artist = metadata["artist"].astype("string").str.strip()
    metadata["artist"] = artist.mask(artist.eq("") | artist.isna())
    return metadata.drop_duplicates(subset="song_id", keep="first").reset_index(drop=True)


def artist_key(artist: str) -> str:
    """Grouping key: case- and whitespace-insensitive."""
    return re.sub(r"\s+", " ", artist).strip().casefold()


def attach_groups(annotations: pd.DataFrame, metadata: pd.DataFrame) -> pd.DataFrame:
    """Add ``group`` (artist key) and ``subset``. Songs without an artist get a singleton group.

    Singleton fallback groups can leak (the same unknown artist may appear twice), so their count
    is reported by the spike, and section 5.3 step 4 asks for a better grouping if it is large.
    """
    merged = annotations.merge(
        metadata[["song_id", "artist", "subset"]], on="song_id", how="left", validate="one_to_one"
    )
    merged["group"] = [
        artist_key(artist) if isinstance(artist, str) else f"unknown-artist:{song_id}"
        for song_id, artist in zip(merged["song_id"], merged["artist"], strict=True)
    ]
    merged["group_is_fallback"] = merged["artist"].isna()
    return merged
