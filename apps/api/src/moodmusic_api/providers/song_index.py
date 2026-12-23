"""Song search in the local copy of MusicBrainz's song list (ADR-011).

The file is built offline (`mm-ml spike song-index`). It has no album or year, so a report still
asks MusicBrainz once per song.
"""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, time
from pathlib import Path
from queue import SimpleQueue
from uuid import UUID

from moodmusic_api.providers.songs import SongFacts, SongSearchResult
from moodmusic_song_index import Hit, SongIndex

SEARCH_RESULTS = 25  # the most a client may ask for
WORKERS = 4


class LocalSongSearch:
    search_name = "song_index"
    cache_searches = False

    def __init__(self, database: Path) -> None:
        """Raises IndexFormatError if the file is missing or was built for another version."""
        # SQLite blocks, so searches run on threads. Each thread takes one connection.
        self._indexes = [SongIndex(database) for _ in range(WORKERS)]
        self._free: SimpleQueue[SongIndex] = SimpleQueue()
        for index in self._indexes:
            self._free.put(index)
        self._threads = ThreadPoolExecutor(WORKERS, thread_name_prefix="song-index")
        self._retrieved_at = datetime.combine(self._indexes[0].source_date, time(), UTC)

    async def search_songs(self, terms: str) -> SongSearchResult:
        loop = asyncio.get_running_loop()
        hits = await loop.run_in_executor(self._threads, self._search, terms)
        return SongSearchResult(
            songs=tuple(
                SongFacts(mbid=UUID(hit.mbid), title=hit.title, artist_credit=hit.artist)
                for hit in hits
            ),
            retrieved_at=self._retrieved_at,
            complete=False,
        )

    def close(self) -> None:
        self._threads.shutdown()
        for index in self._indexes:
            index.close()

    def _search(self, terms: str) -> list[Hit]:
        index = self._free.get()
        try:
            return index.search(terms, limit=SEARCH_RESULTS)
        finally:
            self._free.put(index)
