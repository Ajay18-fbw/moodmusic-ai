"""Build and measure the local song search on MusicBrainz's canonical metadata (ADR-011).

The search itself is in `moodmusic_song_index`, which the API uses too.
"""

from __future__ import annotations

import csv
import statistics
import time
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

from moodmusic_ml.spikes.coverage import Song, closeness, matches
from moodmusic_song_index import Hit, SongIndex, SourceSong
from moodmusic_song_index.text import search_words


def read_canonical(path: Path) -> Iterator[SourceSong]:
    """Songs from canonical_musicbrainz_data.csv."""
    with path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            yield SourceSong(
                int(row["score"]),
                row["recording_mbid"],
                row["recording_name"],
                row["artist_credit_name"],
            )


def read_listeners(path: Path) -> Iterator[tuple[str, int]]:
    """(recording MBID, listeners) from a CSV file with those columns."""
    with path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            yield row["recording_mbid"], int(row["listeners"])


def position(song: Song, hits: Sequence[Hit]) -> int | None:
    """1-based place of the wanted song, by the same title (extras in brackets are fine)."""
    for place, hit in enumerate(hits, start=1):
        artist = " ".join(search_words(hit.artist))
        recording = {"title": hit.title, "artist-credit": [{"name": artist}]}
        if closeness(song, recording) < 2 and matches(song, recording):
            return place
    return None


def read_typos(path: Path) -> list[tuple[str, Song]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return [
            (row["typed"], Song("", row["title"], row["artist"], 0))
            for row in csv.DictReader(handle)
        ]


def evaluate(index: SongIndex, cases: Sequence[tuple[str, Song]]) -> dict[str, Any]:
    """How often the wanted song is first or in the first ten, and the search time."""
    places: list[int | None] = []
    milliseconds: list[float] = []
    for typed, song in cases:
        started = time.perf_counter()
        hits = index.search(typed)
        milliseconds.append((time.perf_counter() - started) * 1000)
        places.append(position(song, hits))
    return {
        "searches": len(cases),
        "first": sum(place == 1 for place in places),
        "in_first_ten": sum(place is not None for place in places),
        "median_ms": round(statistics.median(milliseconds), 1),
        "slowest_ms": round(max(milliseconds), 1),
        "not_first": {
            typed: place for (typed, _), place in zip(cases, places, strict=True) if place != 1
        },
    }
