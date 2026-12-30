"""Search the file: exact words first, then likely spellings, ranked by how often people listen."""

from __future__ import annotations

import json
import math
import sqlite3
import time
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path

from moodmusic_song_index.build import FORMAT_VERSION
from moodmusic_song_index.text import (
    MIN_FUZZY_LENGTH,
    distance,
    near_keys,
    search_words,
    sound_keys,
    split_note,
)

CANDIDATES = 400
"""Most popular matches that are read and ranked, per way of reading the search."""
MAX_SOUND_ALIKES = 24
MAX_OTHER_SPELLINGS = 16
"""Counted apart, or common English words would push out "channa" when "chana" is typed."""
MAX_REGROUPINGS = 3
MAX_TYPED_WORDS = 16
SPELLING_SECONDS = 1.0
"""Correcting spellings stops after this time; what was found by then is returned."""

# Ranking points. One point equals twice as many listens. Chosen in SPIKE-M1A.md section 6.
EXTRA_WORD = 4.0  # a title word nobody typed: another song, or a longer title
EXTRA_NOTE = 1.0  # a note in brackets or after a dash: a remix, a live version, a film
UNFINISHED_WORD = 0.5
MISSING_LETTER = 8.0  # no word starts with the single letter typed last
SAME_SOUND = 2.0  # a typed word was read as a similar-sounding one
OTHER_LETTERS = 6.0  # a typed word was changed by a letter, split or joined
OTHER_START = 4.0  # added when the first letter changed: people rarely get that one wrong


class IndexFormatError(Exception):
    """The file is not a search file, or was built by another version of this package."""


@dataclass(frozen=True, slots=True)
class Hit:
    mbid: str
    title: str
    artist: str
    listens: int


@dataclass(frozen=True, slots=True)
class _Typed:
    """One typed word with the words it may stand for, and what each reading costs."""

    readings: dict[str, float]
    unfinished: str | None = None  # the last word also matches longer words
    only_ranks: bool = False  # does not have to match, but songs that do come first

    def expression(self) -> str:
        options = [f'"{word}"' for word in self.readings]
        if self.unfinished:
            options.append(f'"{self.unfinished}"*')
        return f"({' OR '.join(options)})"

    def cost(self, word: str) -> float | None:
        if (cost := self.readings.get(word)) is not None:
            return cost
        if self.unfinished and word.startswith(self.unfinished):
            return UNFINISHED_WORD
        return None


class SongIndex:
    """Read-only access to one search file. Use one instance per thread."""

    def __init__(self, database: Path) -> None:
        uri = f"{database.resolve().as_uri()}?mode=ro&immutable=1"
        try:
            self._connection = sqlite3.connect(uri, uri=True, check_same_thread=False)
            about = dict(self._connection.execute("SELECT name, value FROM about"))
        except sqlite3.Error as exc:
            raise IndexFormatError(f"{database.name} is not a readable song index") from exc
        if about.get("format") != str(FORMAT_VERSION):
            self._connection.close()
            raise IndexFormatError(f"{database.name} has another format; build it again")
        self._spelled: dict[str, dict[str, float]] = {}  # for the words of one search
        self.source_date = date.fromisoformat(about["source_date"])

    def close(self) -> None:
        self._connection.close()

    def search(self, typed: str, *, limit: int = 10) -> list[Hit]:
        """Songs whose title and artist contain every typed word, allowing for misspellings."""
        wanted = search_words(typed)[:MAX_TYPED_WORDS]
        if not wanted:
            return []
        ranked: dict[str, tuple[float, int, Hit]] = {}
        self._collect(_as_typed(wanted), 0.0, ranked)
        spaces_are_right = bool(ranked)
        try:
            with self._time_limit(SPELLING_SECONDS):
                self._spelled.clear()
                self._collect(self._respelled(wanted), 0.0, ranked)
                if not spaces_are_right:
                    for regrouped in self._regrouped(wanted):
                        self._collect(self._respelled(regrouped), OTHER_LETTERS, ranked)
        except sqlite3.OperationalError as exc:
            if exc.sqlite_errorcode != sqlite3.SQLITE_INTERRUPT:
                raise
        best = sorted(ranked.values(), key=lambda entry: (-entry[0], entry[1]))
        return [hit for _, _, hit in best[:limit]]

    def _collect(
        self, typed: Sequence[_Typed], cost: float, ranked: dict[str, tuple[float, int, Hit]]
    ) -> None:
        rows = self._connection.execute(
            "SELECT id, mbid, title, artist, listens FROM songs WHERE id IN "
            "(SELECT rowid FROM song_words WHERE song_words MATCH ? ORDER BY rowid LIMIT ?)",
            (" AND ".join(word.expression() for word in typed if not word.only_ranks), CANDIDATES),
        )
        for song_id, *song in rows:
            hit = Hit(*song)
            points = _points(hit, typed) - cost
            known = ranked.get(hit.mbid)
            if known is None or points > known[0]:
                ranked[hit.mbid] = (points, song_id, hit)

    def _respelled(self, wanted: Sequence[str]) -> list[_Typed]:
        return [
            replace(typed, readings=self._spellings(word))
            for word, typed in zip(wanted, _as_typed(wanted), strict=True)
        ]

    def _spellings(self, word: str) -> dict[str, float]:
        """The word itself and the likeliest other spellings, with what each one costs."""
        if (known := self._spelled.get(word)) is None:
            known = self._spelled[word] = self._look_up_spellings(word)
        return known

    def _look_up_spellings(self, word: str) -> dict[str, float]:
        spellings = {word: 0.0}
        if word.isdigit():
            return spellings
        sounds = sound_keys(word)
        keys = sorted({key for sound in sounds for key in near_keys(sound)})
        rows = self._connection.execute(
            "SELECT DISTINCT word, first_song FROM near JOIN vocabulary ON id = word_id "
            "WHERE key IN (SELECT value FROM json_each(?))",
            (json.dumps(keys),),
        )
        alike: list[tuple[float, str, float]] = []
        others: list[tuple[float, str, float]] = []
        for other, first_song in rows:
            if other == word:
                continue
            letters, other_start = min(
                (distance(a, b), a[:1] != b[:1]) for a in sounds for b in sound_keys(other)
            )
            popularity = math.log2(first_song)
            if letters == 0:
                alike.append((popularity, other, SAME_SOUND))
            elif letters == 1:
                cost = OTHER_LETTERS + (OTHER_START if other_start else 0.0)
                others.append((popularity + cost, other, cost))
        likeliest = sorted(alike)[:MAX_SOUND_ALIKES] + sorted(others)[:MAX_OTHER_SPELLINGS]
        spellings |= {other: cost for _, other, cost in likeliest}
        return spellings

    def _regrouped(self, wanted: Sequence[str]) -> Iterator[list[str]]:
        """The same letters with one space more or less: "some one" and "someone"."""
        options: list[tuple[int, list[str]]] = []
        for i, word in enumerate(wanted):
            before, after = list(wanted[:i]), list(wanted[i + 1 :])
            if after and (rank := self._rank(word + after[0])):
                options.append((rank, [*before, word + after[0], *after[1:]]))
            for cut in range(MIN_FUZZY_LENGTH - 1, len(word) - MIN_FUZZY_LENGTH + 2):
                left, right = self._rank(word[:cut]), self._rank(word[cut:])
                if left and right:
                    split = [*before, word[:cut], word[cut:], *after]
                    options.append((max(left, right), split))
        options.sort(key=lambda option: option[0])
        for _, regrouped in options[:MAX_REGROUPINGS]:
            yield regrouped

    def _rank(self, word: str) -> int | None:
        """The place of the most popular song with this word."""
        row = self._connection.execute(
            "SELECT first_song FROM vocabulary WHERE word = ?", (word,)
        ).fetchone()
        return int(row[0]) if row else None

    @contextmanager
    def _time_limit(self, seconds: float) -> Iterator[None]:
        deadline = time.monotonic() + seconds
        self._connection.set_progress_handler(lambda: time.monotonic() > deadline, 10_000)
        try:
            yield
        finally:
            self._connection.set_progress_handler(None, 0)


def _as_typed(wanted: Sequence[str]) -> list[_Typed]:
    typed = [_Typed({word: 0.0}) for word in wanted]
    # A single letter starts too many words to search for, as in "jazzy b" or "tum hi h".
    is_letter = len(wanted[-1]) == 1
    if len(wanted) > 1 or not is_letter:
        typed[-1] = replace(typed[-1], unfinished=wanted[-1], only_ranks=is_letter)
    return typed


def _points(hit: Hit, typed: Sequence[_Typed]) -> float:
    title, note = split_note(hit.title)
    title_words, note_words = search_words(title), search_words(note)

    def was_typed(word: str) -> bool:
        return any(reading.cost(word) is not None for reading in typed)

    points = math.log2(1 + hit.listens)
    points -= EXTRA_WORD * sum(not was_typed(word) for word in title_words)
    if not all(map(was_typed, note_words)):
        points -= EXTRA_NOTE
    song_words = {*title_words, *note_words, *search_words(hit.artist)}
    for reading in typed:
        costs = [cost for word in song_words if (cost := reading.cost(word)) is not None]
        points -= min(costs, default=MISSING_LETTER)
    return points
