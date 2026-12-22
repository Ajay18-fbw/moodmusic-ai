"""Pure functions: build search queries and read MusicBrainz JSON.

Only core (CC0) fields are read. Tags, genres and ratings are licensed CC BY-NC-SA and ignored.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import Any
from uuid import UUID

from moodmusic_api.providers.songs import AlbumRef, ArtistRef, SongFacts

# A lookup lists at most this many releases, ordered by ID, not by relevance.
LINKED_RELEASES_LIMIT = 25

_QUOTED_SPECIAL_RE = re.compile(r'(["\\])')
_PARTIAL_DATE_RE = re.compile(r"[0-9]{4}(-[0-9]{2}(-[0-9]{2})?)?")

_ALBUM_TYPES = {"Album": 0, "EP": 1}
# Collections of older songs: true appearances, but not "the album" of a song.
_COLLECTION_TYPES = {"Compilation", "DJ-mix", "Mixtape/Street"}


class UnexpectedResponseError(ValueError):
    """The JSON does not have the documented shape."""


def build_search_query(terms: str) -> str:
    """Every word must appear in the title, an alias or the artist name.

    Each word is quoted. That makes operators and special characters plain text, and it keeps a
    word whole: MusicBrainz splits Devanagari words at vowel signs, and unquoted pieces match
    unrelated songs.
    """
    clauses = []
    for word in terms.lower().split():
        if not any(char.isalnum() for char in word):
            continue
        quoted = '"' + _QUOTED_SPECIAL_RE.sub(r"\\\1", word) + '"'
        clauses.append(f"(recording:{quoted} OR alias:{quoted} OR artist:{quoted})")
    if not clauses:
        raise ValueError("the search has no letters or digits")
    return " AND ".join(clauses) + " AND NOT video:true"


def parse_search(payload: Any) -> tuple[SongFacts, ...]:
    recordings = payload.get("recordings") if isinstance(payload, Mapping) else None
    if not isinstance(recordings, list):
        raise UnexpectedResponseError("no recordings list")
    songs = []
    for recording in recordings:
        try:
            songs.append(parse_recording(recording))
        except UnexpectedResponseError:
            continue  # one malformed entry must not hide the others
    return _collapse_duplicates(songs)


def parse_recording(recording: Any) -> SongFacts:
    try:
        credits = recording["artist-credit"]
        title = recording["title"].strip()
        artist_credit = "".join(c["name"] + (c.get("joinphrase") or "") for c in credits).strip()
        if not title or not artist_credit:
            raise UnexpectedResponseError("empty title or artist")
        return SongFacts(
            mbid=UUID(recording["id"]),
            title=title,
            artist_credit=artist_credit,
            artists=tuple(ArtistRef(UUID(c["artist"]["id"]), c["artist"]["name"]) for c in credits),
            disambiguation=recording.get("disambiguation") or None,
            album=_pick_album(recording.get("releases") or ()),
            first_release_date=_partial_date(recording.get("first-release-date")),
            duration_ms=_duration(recording.get("length")),
        )
    except (KeyError, TypeError, AttributeError, ValueError) as exc:
        raise UnexpectedResponseError("not a recording") from exc


def has_all_releases(recording: Mapping[str, Any]) -> bool:
    return len(recording.get("releases") or ()) < LINKED_RELEASES_LIMIT


def _partial_date(value: Any) -> str | None:
    return value if isinstance(value, str) and _PARTIAL_DATE_RE.fullmatch(value) else None


def _duration(value: Any) -> int | None:
    return value if isinstance(value, int) and value > 0 else None


def _pick_album(releases: Iterable[Mapping[str, Any]]) -> AlbumRef | None:
    """The earliest official album or EP the song is on; collections do not count."""
    candidates = []
    for release in releases:
        group = release.get("release-group") or {}
        rank = _ALBUM_TYPES.get(group.get("primary-type") or "")
        if rank is None or release.get("status") != "Official":
            continue
        if _COLLECTION_TYPES & set(group.get("secondary-types") or ()):
            continue
        # The group's title is the album's name; a release title can carry an edition suffix.
        title = group.get("title") or release["title"]
        date = _partial_date(release.get("date")) or "9999"
        candidates.append((rank, date, group["id"], title))
    if not candidates:
        return None
    _, _, group_id, title = min(candidates)
    return AlbumRef(mbid=UUID(group_id), title=title)


def _collapse_duplicates(songs: Iterable[SongFacts]) -> tuple[SongFacts, ...]:
    """Show one entry per title, artist and version, at its best rank.

    MusicBrainz often holds several recordings of one song (album, compilation, remaster).
    The most likely original is kept: one on an official album, then the earliest.
    """
    best: dict[tuple[str, str, str], SongFacts] = {}
    for song in songs:
        key = (
            song.title.casefold(),
            song.artist_credit.casefold(),
            (song.disambiguation or "").casefold(),
        )
        kept = best.get(key)
        if kept is None or _originality(song) < _originality(kept):
            best[key] = song  # assigning to an existing key keeps its position
    return tuple(best.values())


def _originality(song: SongFacts) -> tuple[bool, str]:
    """Sorts the likely original first. Album comes before date, because stray entries without
    an official album often carry a wrong early year."""
    return song.album is None, song.first_release_date or "9999"
