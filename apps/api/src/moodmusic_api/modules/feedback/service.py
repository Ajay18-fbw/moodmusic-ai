"""Use cases: rate a song's mood, take the rating back, and sum up what listeners say.

A rating describes the song, never the listener's own mood (ADR-007).
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from moodmusic_api.core.db import transaction
from moodmusic_api.core.errors import NotFoundError, UnauthenticatedError
from moodmusic_api.core.ratelimit import Limit, RateLimiter
from moodmusic_api.modules.feedback import repository

# With fewer ratings the moods stay hidden: they would say little, and could point to a person.
MIN_RATINGS = 5
_RATE_PER_USER = Limit("feedback-user", 240, 60)


class SongMood(StrEnum):
    HAPPY = "happy"
    SAD = "sad"
    CALM = "calm"
    ENERGETIC = "energetic"


@dataclass(frozen=True, slots=True)
class MoodSummary:
    rating_count: int
    counts: dict[SongMood, int] | None  # None below MIN_RATINGS
    your_mood: SongMood | None


@dataclass(frozen=True, slots=True)
class OwnRating:
    song_mbid: UUID
    title: str
    artist: str
    mood: SongMood
    rated_at: datetime
    changed_at: datetime


class SongDirectory(Protocol):
    async def recording_ids(self, mbid: UUID) -> Sequence[UUID]:
        """The song's current ID, then the IDs merged into it. Empty if the song is unknown."""
        ...

    async def names(self, mbids: Collection[UUID]) -> dict[UUID, tuple[str, str]]:
        """Title and artist by ID."""
        ...


class SongMoodService:
    def __init__(self, *, engine: AsyncEngine, songs: SongDirectory, limiter: RateLimiter) -> None:
        self._engine = engine
        self._songs = songs
        self._limiter = limiter

    async def summary(self, mbid: UUID, user_id: UUID | None) -> MoodSummary:
        mbids = await self._recording_ids(mbid)
        async with transaction(self._engine) as conn:
            return await _summarise(conn, mbids, user_id)

    async def rate(self, mbid: UUID, user_id: UUID, mood: SongMood) -> MoodSummary:
        self._limiter.check(_RATE_PER_USER, str(user_id))
        mbids = await self._recording_ids(mbid)
        current, *merged = mbids
        try:
            async with transaction(self._engine) as conn:
                await repository.set_mood(conn, user_id, current, mood.value)
                await repository.delete_moods(conn, user_id, merged)
                return await _summarise(conn, mbids, user_id)
        except IntegrityError as exc:
            # Songs are never deleted, so the missing row is the user: deleted since the sign-in.
            raise UnauthenticatedError("This account no longer exists.") from exc

    async def remove(self, mbid: UUID, user_id: UUID) -> MoodSummary:
        self._limiter.check(_RATE_PER_USER, str(user_id))
        mbids = await self._recording_ids(mbid)
        async with transaction(self._engine) as conn:
            await repository.delete_moods(conn, user_id, mbids)
            return await _summarise(conn, mbids, user_id)

    async def list_own(self, user_id: UUID) -> list[OwnRating]:
        async with transaction(self._engine) as conn:
            ratings = await repository.list_ratings(conn, user_id)
        names = await self._songs.names({rating.song_mbid for rating in ratings})
        return [
            OwnRating(
                song_mbid=rating.song_mbid,
                title=names[rating.song_mbid][0],
                artist=names[rating.song_mbid][1],
                mood=SongMood(rating.mood),
                rated_at=rating.created_at,
                changed_at=rating.updated_at,
            )
            for rating in ratings
        ]

    async def _recording_ids(self, mbid: UUID) -> Sequence[UUID]:
        mbids = await self._songs.recording_ids(mbid)
        if not mbids:
            raise NotFoundError("Open this song's report before rating it.")
        return mbids


async def _summarise(
    conn: AsyncConnection, mbids: Sequence[UUID], user_id: UUID | None
) -> MoodSummary:
    counts = await repository.count_moods(conn, mbids)
    yours = await repository.get_mood(conn, user_id, mbids) if user_id else None
    total = sum(counts.values())
    return MoodSummary(
        rating_count=total,
        counts={mood: counts.get(mood.value, 0) for mood in SongMood}
        if total >= MIN_RATINGS
        else None,
        your_mood=SongMood(yours) if yours else None,
    )
