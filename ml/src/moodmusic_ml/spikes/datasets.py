"""Spike C: research dataset checks (DEVELOPMENT_ROADMAP.md item 0.10).

DEAM: label distributions, quadrant balance, and, most importantly, artist-field coverage, which
decides whether the artist-grouped split of ML_STRATEGY.md section 5.6 is possible as designed.
MTG-Jamendo: tag counts per category and overlap of its track IDs with the Jamendo catalogue.
"""

from __future__ import annotations

import statistics
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from moodmusic_ml.mer.artists import artist_key
from moodmusic_ml.mer.deam import (
    ANNOTATION_GLOB,
    METADATA_GLOB,
    attach_groups,
    find_files,
    load_metadata,
    load_static_annotations,
)


def deam_report(deam_dir: Path) -> dict[str, Any]:
    annotations = load_static_annotations(find_files(deam_dir, ANNOTATION_GLOB))
    metadata = load_metadata(find_files(deam_dir, METADATA_GLOB))
    data = attach_groups(annotations, metadata)

    songs = len(data)
    real_groups = data.loc[~data["group_is_fallback"], "group"]
    songs_per_artist = Counter(real_groups)
    labels: dict[str, Any] = {}
    for dimension in ("valence", "arousal"):
        series = data[dimension]
        labels[dimension] = {
            "mean": round(float(series.mean()), 4),
            "std": round(float(series.std()), 4),
            "min": round(float(series.min()), 4),
            "max": round(float(series.max()), 4),
        }
        std_column = f"{dimension}_std_rescaled"
        if std_column in data.columns:
            labels[dimension]["mean_annotator_std"] = round(float(data[std_column].mean()), 4)

    return {
        "annotation_files": sorted(data["source_file"].unique().tolist()),
        "metadata_files": sorted(metadata["metadata_file"].unique().tolist()),
        "songs_annotated": songs,
        "songs_with_metadata": int(data["subset"].notna().sum()),
        "songs_with_artist": int((~data["group_is_fallback"]).sum()),
        "artist_coverage": round(float((~data["group_is_fallback"]).mean()), 4) if songs else None,
        "artist_coverage_by_subset": {
            str(subset): round(float((~group["group_is_fallback"]).mean()), 4)
            for subset, group in data.groupby(data["subset"].fillna("no-metadata"))
        },
        "artist_credits": int(data["artist"].dropna().map(artist_key).nunique()),
        "unique_artists": len(songs_per_artist),
        "songs_per_artist": {
            "max": max(songs_per_artist.values(), default=0),
            "median": statistics.median(songs_per_artist.values()) if songs_per_artist else None,
            "top": songs_per_artist.most_common(5),
        },
        "fallback_singleton_groups": int(data["group_is_fallback"].sum()),
        "labels_rescaled": labels,
        "quadrants": dict(sorted(Counter(data["quadrant"]).items())),
        "ambiguous_items": int(data["ambiguous"].sum()),
    }


@dataclass(frozen=True, slots=True)
class MtgTrack:
    track_id: int
    artist_id: str
    album_id: str
    path: str
    duration_s: float | None
    tags: tuple[str, ...]


def _numeric_suffix(value: str) -> int:
    digits = value.rsplit("_", 1)[-1]
    if not digits.isdigit():
        raise ValueError(f"unexpected id {value!r}")
    return int(digits)


def parse_mtg_tsv(lines: Iterable[str]) -> list[MtgTrack]:
    """TRACK_ID, ARTIST_ID, ALBUM_ID, PATH, DURATION, then one tag per remaining column."""
    tracks = []
    for number, line in enumerate(lines, start=1):
        line = line.rstrip("\r\n")
        if not line or line.startswith("TRACK_ID"):
            continue
        fields = line.split("\t")
        if len(fields) < 5:
            raise ValueError(f"line {number}: expected at least 5 tab-separated fields")
        try:
            duration: float | None = float(fields[4])
        except ValueError:
            duration = None
        tracks.append(
            MtgTrack(
                track_id=_numeric_suffix(fields[0]),
                artist_id=fields[1],
                album_id=fields[2],
                path=fields[3],
                duration_s=duration,
                tags=tuple(tag for tag in fields[5:] if tag),
            )
        )
    return tracks


def tag_category(tag: str) -> str:
    return tag.split("---", 1)[0] if "---" in tag else "unknown"


def mtg_report(files: Sequence[Path], *, jamendo_ids: set[int] | None = None) -> dict[str, Any]:
    per_file: dict[str, Any] = {}
    all_ids: set[int] = set()
    for path in files:
        with path.open(encoding="utf-8") as handle:
            tracks = parse_mtg_tsv(handle)
        all_ids.update(t.track_id for t in tracks)
        counts: dict[str, Counter[str]] = {}
        for track in tracks:
            for tag in track.tags:
                counts.setdefault(tag_category(tag), Counter())[tag] += 1
        per_file[path.name] = {
            "tracks": len(tracks),
            "artists": len({t.artist_id for t in tracks}),
            "categories": {
                category: {
                    "unique_tags": len(counter),
                    "tracks_per_tag_min": min(counter.values()),
                    "tracks_per_tag_max": max(counter.values()),
                    "top": counter.most_common(10),
                }
                for category, counter in sorted(counts.items())
            },
        }

    report: dict[str, Any] = {"files": per_file, "unique_track_ids": len(all_ids)}
    if jamendo_ids is not None:
        overlap = all_ids & jamendo_ids
        report["jamendo_overlap"] = {
            "catalogue_tracks": len(jamendo_ids),
            "in_mtg": len(overlap),
            "share_of_catalogue": round(len(overlap) / len(jamendo_ids), 4)
            if jamendo_ids
            else None,
        }
    return report
