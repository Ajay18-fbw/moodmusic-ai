"""M1a prototype: search MusicBrainz's canonical metadata in a local SQLite file (ADR-011).

It answers one question before anything is built into the API: does a local copy find the songs
people type, and fast enough? SQLite needs no server, so this runs on any development machine.
"""

from __future__ import annotations

import csv
import sqlite3
import statistics
import time
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from moodmusic_ml.spikes.coverage import Song, closeness, matches, words

CANDIDATES = 400
_BATCH = 50_000


@dataclass(frozen=True, slots=True)
class Hit:
    mbid: str
    title: str
    artist: str
    album: str


def search_words(text: str) -> list[str]:
    """Normalised words, with initials joined: "A. R. Rahman", "A.R. Rahman" and "AR Rahman" agree."""
    merged: list[str] = []
    initials = ""
    for word in words(text):
        if len(word) == 1 and word.isalpha():
            initials += word
            continue
        if initials:
            merged.append(initials)
            initials = ""
        merged.append(word)
    return [*merged, initials] if initials else merged


def read_rows(path: Path) -> Iterator[tuple[int, str, str, str, str]]:
    """(score, recording MBID, title, artist, album) from canonical_musicbrainz_data.csv."""
    with path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            yield (
                int(row["score"]),
                row["recording_mbid"],
                row["recording_name"],
                row["artist_credit_name"],
                row["release_name"],
            )


def build(rows: Iterable[tuple[int, str, str, str, str]], database: Path) -> int:
    """Create the search file. Songs are numbered by priority, so the first matches are the best."""
    database.parent.mkdir(parents=True, exist_ok=True)
    partial = database.with_suffix(".partial")
    partial.unlink(missing_ok=True)
    connection = sqlite3.connect(partial)
    try:
        connection.executescript(
            """
            PRAGMA journal_mode = OFF;
            PRAGMA synchronous = OFF;
            PRAGMA cache_size = -500000;
            CREATE TABLE incoming (score INTEGER, mbid TEXT, title TEXT, artist TEXT, album TEXT);
            CREATE TABLE songs (id INTEGER PRIMARY KEY, mbid TEXT, title TEXT, artist TEXT, album TEXT);
            CREATE VIRTUAL TABLE song_words USING fts5(text, content='', detail=none);
            """
        )
        connection.executemany("INSERT INTO incoming VALUES (?, ?, ?, ?, ?)", rows)
        connection.execute(
            "INSERT INTO songs (mbid, title, artist, album) "
            "SELECT mbid, title, artist, album FROM incoming ORDER BY score, mbid"
        )
        connection.execute("DROP TABLE incoming")
        reader = connection.execute("SELECT id, title, artist FROM songs ORDER BY id")
        while batch := reader.fetchmany(_BATCH):
            connection.executemany(
                "INSERT INTO song_words (rowid, text) VALUES (?, ?)",
                (
                    (song_id, " ".join([*search_words(title), *search_words(artist)]))
                    for song_id, title, artist in batch
                ),
            )
        connection.commit()
        count = int(connection.execute("SELECT count(*) FROM songs").fetchone()[0])
    finally:
        connection.close()
    partial.replace(database)
    return count


def open_index(database: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True)


def search(connection: sqlite3.Connection, typed: str, *, limit: int = 10) -> list[Hit]:
    """Songs containing every typed word (the last may be unfinished), closest titles first."""
    wanted = search_words(typed)
    if not wanted:
        return []
    query = " ".join(f'"{word}"' for word in wanted) + "*"
    found = connection.execute(
        "SELECT mbid, title, artist, album FROM songs WHERE id IN "
        "(SELECT rowid FROM song_words WHERE song_words MATCH ? ORDER BY rowid LIMIT ?) ORDER BY id",
        (query, CANDIDATES),
    )
    typed_words = set(wanted)

    def extra_words(hit: Hit) -> int:
        """Title words the user did not type: a remix or a longer title comes later."""
        return len([w for w in search_words(hit.title) if w not in typed_words])

    return sorted((Hit(*row) for row in found), key=extra_words)[:limit]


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


def evaluate(connection: sqlite3.Connection, cases: Sequence[tuple[str, Song]]) -> dict[str, Any]:
    """How often the wanted song is first or in the first ten, and the search time."""
    places: list[int | None] = []
    milliseconds: list[float] = []
    for typed, song in cases:
        started = time.perf_counter()
        hits = search(connection, typed)
        milliseconds.append((time.perf_counter() - started) * 1000)
        places.append(position(song, hits))
    return {
        "searches": len(cases),
        "first": sum(place == 1 for place in places),
        "in_first_ten": sum(place is not None for place in places),
        "median_ms": round(statistics.median(milliseconds), 1),
        "slowest_ms": round(max(milliseconds), 1),
        "not_found": [typed for (typed, _), place in zip(cases, places, strict=True) if not place],
    }
