"""Interfaces for song search and song facts (ADR-011).

Search and lookup are separate because they can come from different places: a local index of
the MusicBrainz canonical dump can answer searches, while the live API fills in what the dump
lacks (such as the release year).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol
from uuid import UUID


@dataclass(frozen=True, slots=True)
class ArtistRef:
    mbid: UUID
    name: str


@dataclass(frozen=True, slots=True)
class AlbumRef:
    mbid: UUID  # MusicBrainz release group
    title: str


@dataclass(frozen=True, slots=True)
class SongFacts:
    """What a source states about one recording. `None` means the source does not say."""

    mbid: UUID  # MusicBrainz recording
    title: str
    artist_credit: str  # as printed, e.g. "A feat. B"
    artists: tuple[ArtistRef, ...] = ()
    disambiguation: str | None = None  # e.g. "live, 2015"
    album: AlbumRef | None = None
    first_release_date: str | None = None  # YYYY, YYYY-MM or YYYY-MM-DD
    duration_ms: int | None = None


@dataclass(frozen=True, slots=True)
class SongSearchResult:
    songs: tuple[SongFacts, ...]  # best match first
    retrieved_at: datetime  # when the source's data was read (for a dump: the dump's date)
    complete: bool  # False when the source lacks fields that a lookup could still fill


@dataclass(frozen=True, slots=True)
class SongLookupResult:
    song: SongFacts  # its mbid differs from the requested one when recordings were merged
    retrieved_at: datetime
    album_uncertain: bool = False  # the source listed only some of the song's releases


class UnavailableReason(StrEnum):
    BUSY = "busy"  # our own queue for the provider is full
    UNAVAILABLE = "unavailable"  # the provider refused, failed or timed out
    NOT_CONFIGURED = "not_configured"


class ProviderUnavailableError(Exception):
    def __init__(self, reason: UnavailableReason, *, retry_after: int | None = None) -> None:
        super().__init__(reason.value)
        self.reason = reason
        self.retry_after = retry_after


class SongSearchProvider(Protocol):
    @property
    def search_name(self) -> str:
        """Identifies this source in the search cache."""
        ...

    @property
    def cache_searches(self) -> bool:
        """True for remote sources; a local index is fast enough without the cache."""
        ...

    async def search_songs(self, terms: str) -> SongSearchResult:
        """Search by title and/or artist words. Raises ProviderUnavailableError."""
        ...


class SongLookupProvider(Protocol):
    async def get_song(self, mbid: UUID) -> SongLookupResult | None:
        """Facts for one recording, or None if it does not exist. Raises ProviderUnavailableError."""
        ...
