"""Use cases: search for a song, and report on one song.

Both prefer stored data, ask the provider only when needed, and fall back to older stored data
when the provider is down. No database connection is held while waiting for the provider.
"""

from __future__ import annotations

import hashlib
import unicodedata
from collections.abc import Collection
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from uuid import UUID

from moodmusic_api.core.errors import InvalidInputError, NotFoundError, ProviderProblemError
from moodmusic_api.modules.songs.repository import SongRepository, StoredSong
from moodmusic_api.providers.songs import (
    ProviderUnavailableError,
    SongFacts,
    SongLookupProvider,
    SongSearchProvider,
    UnavailableReason,
)

SEARCH_FRESH_FOR = timedelta(days=7)
EMPTY_SEARCH_FRESH_FOR = timedelta(days=1)  # the song may be added soon
SEARCH_DELETED_AFTER = timedelta(days=30)
SONG_FRESH_FOR = timedelta(days=30)


class Freshness(StrEnum):
    LIVE = "live"  # read from the source for this request
    CACHED = "cached"  # stored earlier and still fresh
    STALE = "stale"  # stored earlier; the source could not be reached to refresh it


@dataclass(frozen=True, slots=True)
class SearchOutcome:
    songs: tuple[StoredSong, ...]
    retrieved_at: datetime
    freshness: Freshness


@dataclass(frozen=True, slots=True)
class ReportOutcome:
    song: StoredSong
    freshness: Freshness


class SongService:
    def __init__(
        self,
        *,
        repository: SongRepository,
        search: SongSearchProvider,
        lookup: SongLookupProvider,
    ) -> None:
        self._repository = repository
        self._search = search
        self._lookup = lookup

    async def search(self, query: str, limit: int) -> SearchOutcome:
        terms = normalise_query(query)
        if not any(char.isalnum() for char in terms):
            message = "Type at least one letter or digit."
            raise InvalidInputError(
                "The request did not pass validation.",
                errors=[{"loc": ["query", "q"], "msg": message, "code": "no_searchable_text"}],
            )
        provider = self._search
        query_hash = hashlib.sha256(terms.encode()).digest()
        cached = None
        if provider.cache_searches:
            cached = await self._repository.get_search(provider.search_name, query_hash)
            if cached is not None:
                fresh_for = SEARCH_FRESH_FOR if cached.songs else EMPTY_SEARCH_FRESH_FOR
                if datetime.now(UTC) - cached.retrieved_at < fresh_for:
                    return SearchOutcome(
                        cached.songs[:limit], cached.retrieved_at, Freshness.CACHED
                    )
        try:
            result = await provider.search_songs(terms)
        except ProviderUnavailableError as exc:
            if cached is None:
                raise _search_problem(exc) from exc
            return SearchOutcome(cached.songs[:limit], cached.retrieved_at, Freshness.STALE)

        await self._repository.save_songs(
            result.songs, retrieved_at=result.retrieved_at, is_complete=result.complete
        )
        if provider.cache_searches:
            await self._repository.save_search(
                provider.search_name,
                query_hash,
                [song.mbid for song in result.songs],
                retrieved_at=result.retrieved_at,
                delete_older_than=datetime.now(UTC) - SEARCH_DELETED_AFTER,
            )
        songs = tuple(
            StoredSong(song, result.retrieved_at, result.complete) for song in result.songs[:limit]
        )
        return SearchOutcome(songs, result.retrieved_at, Freshness.LIVE)

    async def suggest(self, query: str, limit: int) -> list[SongFacts]:
        """Songs to offer while somebody types. Never waits for a remote source: without a local
        index, only songs that were found before are offered."""
        terms = normalise_query(query)
        if not any(char.isalnum() for char in terms):
            return []
        if self._search.cache_searches:
            stored = await self._repository.find_by_words(terms.split(), limit)
            return [song.facts for song in stored]
        result = await self._search.search_songs(terms)
        songs = result.songs[:limit]
        # Stored, so that a report can open even while MusicBrainz is down.
        await self._repository.save_songs(
            songs, retrieved_at=result.retrieved_at, is_complete=result.complete
        )
        return list(songs)

    async def report(self, mbid: UUID) -> ReportOutcome:
        stored = await self._repository.get_song(mbid)
        if (
            stored is not None
            and stored.is_complete
            and datetime.now(UTC) - stored.retrieved_at < SONG_FRESH_FOR
        ):
            return ReportOutcome(stored, Freshness.CACHED)

        target = stored.facts.mbid if stored else mbid
        try:
            result = await self._lookup.get_song(target)
        except ProviderUnavailableError as exc:
            if stored is None:
                raise _report_problem(exc) from exc
            return ReportOutcome(stored, Freshness.STALE)
        if result is None:
            raise NotFoundError("MusicBrainz has no song with this ID.")

        song = result.song
        if result.album_uncertain and stored is not None and stored.facts.album is not None:
            # The search answer saw every release; this lookup saw only some of them.
            song = replace(song, album=stored.facts.album)
        await self._repository.save_song(song, requested=target, retrieved_at=result.retrieved_at)
        return ReportOutcome(StoredSong(song, result.retrieved_at, True), Freshness.LIVE)

    async def recording_ids(self, mbid: UUID) -> list[UUID]:
        """Every ID of a stored song, the current one first. Empty if no report was opened."""
        return await self._repository.recording_ids(mbid)

    async def current_ids(self, mbids: Collection[UUID]) -> dict[UUID, UUID]:
        """The current ID of each stored song."""
        return await self._repository.current_ids(mbids)

    async def names(self, mbids: Collection[UUID]) -> dict[UUID, tuple[str, str]]:
        """Title and artist of stored songs."""
        return await self._repository.get_names(mbids)


def normalise_query(query: str) -> str:
    """Same words, same cache entry: Unicode form, case and spacing do not matter."""
    return " ".join(unicodedata.normalize("NFKC", query).lower().split())


_CAUSE = {
    UnavailableReason.BUSY: "Too many song lookups are waiting right now.",
    UnavailableReason.UNAVAILABLE: "MusicBrainz, our source for songs, is not answering right now.",
    UnavailableReason.NOT_CONFIGURED: "Song lookups are not set up on this server.",
}


def _search_problem(exc: ProviderUnavailableError) -> ProviderProblemError:
    return _problem(exc, "Searches made earlier still work.")


def _report_problem(exc: ProviderUnavailableError) -> ProviderProblemError:
    return _problem(exc, "Reports on songs found earlier still work.")


def _problem(exc: ProviderUnavailableError, still_works: str) -> ProviderProblemError:
    return ProviderProblemError(
        f"{_CAUSE[exc.reason]} {still_works}",
        provider="musicbrainz",
        reason=exc.reason.value,
        retry_after=exc.retry_after,
    )
