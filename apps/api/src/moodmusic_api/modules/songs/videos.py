"""Use case: which YouTube videos can play this song.

Asked only when somebody presses Play, because Google allows 100 searches a day. Answers are
stored so that the same song costs one search a month, and deleted before YouTube's limit of 30
days for keeping its data.
"""

from __future__ import annotations

import asyncio
import re
import unicodedata
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert

from moodmusic_api.core.logging import get_logger
from moodmusic_api.modules.songs.repository import SongRepository
from moodmusic_api.modules.songs.service import SongService
from moodmusic_api.modules.songs.tables import song_videos
from moodmusic_api.providers.base import ProviderError
from moodmusic_api.providers.resilience import CircuitBreaker
from moodmusic_api.providers.songs import SongFacts
from moodmusic_api.providers.youtube import QuotaUsedUpError, Video, YouTubeClient

KEPT_FOR = timedelta(days=28)
EMPTY_KEPT_FOR = timedelta(days=1)  # a video may be added soon
_LENGTH_TOLERANCE_MS = 20_000

log = get_logger(__name__)


class NoVideoReason(StrEnum):
    NOT_FOUND = "not_found"
    QUOTA_USED_UP = "quota_used_up"  # works again after midnight Pacific time
    PROVIDER_DOWN = "provider_down"
    NOT_CONFIGURED = "not_configured"


class VideoService:
    def __init__(
        self, *, repository: SongRepository, songs: SongService, youtube: YouTubeClient | None
    ) -> None:
        self._repository = repository
        self._songs = songs
        self._youtube = youtube
        self._breaker = CircuitBreaker()
        self._running: dict[UUID, asyncio.Task[tuple[Video, ...]]] = {}

    async def find(self, mbid: UUID) -> tuple[Video, ...] | NoVideoReason:
        """The likeliest video first."""
        if self._youtube is None:
            return NoVideoReason.NOT_CONFIGURED
        await self._delete_expired()
        song = (await self._songs.report(mbid)).song.facts
        videos = await self._stored(song.mbid)
        if videos is None:
            if self._breaker.seconds_until_closed():
                return NoVideoReason.PROVIDER_DOWN
            try:
                videos = await self._search_once(self._youtube, song)
            except QuotaUsedUpError:
                log.warning("youtube.quota_used_up")
                return NoVideoReason.QUOTA_USED_UP
            except ProviderError as error:
                self._breaker.record_failure()
                log.warning("youtube.failed", reason=str(error))
                return NoVideoReason.PROVIDER_DOWN
            self._breaker.record_success()
        return likeliest_first(song, videos) or NoVideoReason.NOT_FOUND

    async def _delete_expired(self) -> None:
        async with self._repository.transaction() as conn:
            await conn.execute(
                sa.delete(song_videos).where(
                    song_videos.c.retrieved_at < datetime.now(UTC) - KEPT_FOR
                )
            )

    async def _stored(self, mbid: UUID) -> tuple[Video, ...] | None:
        query = sa.select(song_videos).where(song_videos.c.song_mbid == mbid)
        async with self._repository.transaction() as conn:
            row = (await conn.execute(query)).one_or_none()
        if row is None:
            return None
        kept_for = KEPT_FOR if row.videos else EMPTY_KEPT_FOR
        if row.retrieved_at < datetime.now(UTC) - kept_for:
            return None
        return tuple(Video(**video) for video in row.videos)

    async def _search_once(self, youtube: YouTubeClient, song: SongFacts) -> tuple[Video, ...]:
        """Two people who press Play at the same time share one of the 100 searches."""
        task = self._running.get(song.mbid)
        if task is None:
            task = asyncio.create_task(self._search_and_store(youtube, song))
            self._running[song.mbid] = task
            task.add_done_callback(lambda _: self._running.pop(song.mbid, None))
        # Shielded: one person leaving must not waste the search for the other.
        return await asyncio.shield(task)

    async def _search_and_store(self, youtube: YouTubeClient, song: SongFacts) -> tuple[Video, ...]:
        videos = await youtube.find_videos(f"{song.artist_credit} {song.title}")
        statement = insert(song_videos).values(
            song_mbid=song.mbid,
            videos=[asdict(video) for video in videos],
            retrieved_at=datetime.now(UTC),
        )
        async with self._repository.transaction() as conn:
            await conn.execute(
                statement.on_conflict_do_update(
                    index_elements=["song_mbid"],
                    set_={
                        "videos": statement.excluded.videos,
                        "retrieved_at": statement.excluded.retrieved_at,
                    },
                )
            )
        return videos


def likeliest_first(song: SongFacts, videos: tuple[Video, ...]) -> tuple[Video, ...]:
    """YouTube's order, except that a matching title and length come before others."""
    title_words = _words(song.title)

    def doubts(video: Video) -> int:
        other_title = not title_words <= _words(video.title)
        other_length = (
            song.duration_ms is not None
            and video.duration_ms is not None
            and abs(song.duration_ms - video.duration_ms) > _LENGTH_TOLERANCE_MS
        )
        return 2 * other_title + other_length

    return tuple(sorted(videos, key=doubts))


def _words(text: str) -> set[str]:
    return set(re.findall(r"\w+", unicodedata.normalize("NFKC", text).lower()))
