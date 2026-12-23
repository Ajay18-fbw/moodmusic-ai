"""Build the search file. It is written once, offline, and only read afterwards."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import NamedTuple

from moodmusic_song_index.text import near_keys, search_words, sound_keys

FORMAT_VERSION = 1
VOCABULARY_SONGS = 5_000_000
"""Misspellings are corrected only towards words of this many most popular songs."""
_BATCH = 50_000


class SourceSong(NamedTuple):
    score: int  # MusicBrainz's own priority, lower is better; orders songs nobody listened to
    mbid: str
    title: str
    artist: str


@dataclass(frozen=True, slots=True)
class BuildReport:
    songs: int
    with_listeners: int
    vocabulary: int


def build(
    songs: Iterable[SourceSong],
    database: Path,
    *,
    source_date: date,
    listeners: Iterable[tuple[str, int]] = (),
    vocabulary_songs: int = VOCABULARY_SONGS,
) -> BuildReport:
    """Songs are numbered from the most to the least popular, so the first matches are the best.

    `listeners` holds (recording MBID, number of people who listened to it).
    """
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
            CREATE TABLE incoming (score INTEGER, mbid TEXT, title TEXT, artist TEXT);
            CREATE TABLE popularity (mbid TEXT PRIMARY KEY, listeners INTEGER) WITHOUT ROWID;
            CREATE TABLE about (name TEXT PRIMARY KEY, value TEXT) WITHOUT ROWID;
            CREATE TABLE songs (
              id INTEGER PRIMARY KEY, mbid TEXT, title TEXT, artist TEXT, listeners INTEGER
            );
            CREATE VIRTUAL TABLE song_words
              USING fts5(text, content='', detail=none, prefix='2 3');
            """
        )
        connection.executemany("INSERT INTO incoming VALUES (?, ?, ?, ?)", songs)
        connection.executemany("INSERT OR REPLACE INTO popularity VALUES (?, ?)", listeners)
        connection.execute(
            "INSERT INTO songs (mbid, title, artist, listeners) "
            "SELECT mbid, title, artist, coalesce(listeners, 0) AS heard "
            "FROM incoming LEFT JOIN popularity USING (mbid) ORDER BY heard DESC, score, mbid"
        )
        connection.executescript("DROP TABLE incoming; DROP TABLE popularity;")

        first_song: dict[str, int] = {}
        connection.executemany(
            "INSERT INTO song_words (rowid, text) VALUES (?, ?)",
            _song_words(connection, first_song, vocabulary_songs),
        )
        _write_vocabulary(connection, first_song)
        connection.executemany(
            "INSERT INTO about VALUES (?, ?)",
            [("format", str(FORMAT_VERSION)), ("source_date", source_date.isoformat())],
        )
        connection.commit()
        count, heard = connection.execute(
            "SELECT count(*), count(nullif(listeners, 0)) FROM songs"
        ).fetchone()
    finally:
        connection.close()
    partial.replace(database)
    return BuildReport(int(count), int(heard), len(first_song))


def _song_words(
    connection: sqlite3.Connection, first_song: dict[str, int], vocabulary_songs: int
) -> Iterator[tuple[int, str]]:
    """The searchable words of each song. Also notes the most popular song using each word."""
    reader = connection.execute("SELECT id, title, artist FROM songs ORDER BY id")
    while batch := reader.fetchmany(_BATCH):
        for song_id, title, artist in batch:
            found = [*search_words(title), *search_words(artist)]
            if song_id <= vocabulary_songs:
                for word in found:
                    first_song.setdefault(word, song_id)
            yield song_id, " ".join(found)


def _write_vocabulary(connection: sqlite3.Connection, first_song: dict[str, int]) -> None:
    connection.executescript(
        """
        CREATE TABLE vocabulary (id INTEGER PRIMARY KEY, word TEXT, first_song INTEGER);
        CREATE TABLE near (key TEXT, word_id INTEGER, PRIMARY KEY (key, word_id)) WITHOUT ROWID;
        """
    )
    connection.executemany(
        "INSERT INTO vocabulary VALUES (?, ?, ?)",
        ((i, word, song_id) for i, (word, song_id) in enumerate(first_song.items(), start=1)),
    )
    connection.executescript("CREATE UNIQUE INDEX vocabulary_word ON vocabulary (word);")
    connection.executemany(
        "INSERT OR IGNORE INTO near VALUES (?, ?)",
        (
            (key, word_id)
            for word_id, word in enumerate(first_song, start=1)
            if not word.isdigit()
            for sound in sound_keys(word)
            for key in near_keys(sound)
        ),
    )
