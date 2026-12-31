"""Use cases: like a track, say that it is not for you, or take either back.

Every change is also written to an append-only log, from which recommendations can learn later.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from moodmusic_api.core.db import transaction
from moodmusic_api.core.errors import NotFoundError, UnauthenticatedError
from moodmusic_api.core.ratelimit import Limit, RateLimiter
from moodmusic_api.modules.catalog.queries import CatalogQueries
from moodmusic_api.modules.feedback import tracks_repository as repository

FEEDBACK_PER_USER = Limit("feedback-user", 240, 60)


class TrackRating(StrEnum):
    LIKE = "like"
    DISLIKE = "dislike"


class FeedbackType(StrEnum):
    LIKE = "like"
    UNLIKE = "unlike"
    DISLIKE = "dislike"
    UNDISLIKE = "undislike"
    SAVE = "save"
    UNSAVE = "unsave"


_STORED = {TrackRating.LIKE: 1, TrackRating.DISLIKE: -1}
_READ = {value: rating for rating, value in _STORED.items()}
_TAKEN_BACK = {1: FeedbackType.UNLIKE, -1: FeedbackType.UNDISLIKE}


@dataclass(frozen=True, slots=True)
class RatedTrack:
    track_id: UUID
    rating: TrackRating
    changed_at: datetime


@dataclass(frozen=True, slots=True)
class FeedbackEvent:
    track_id: UUID
    type: FeedbackType
    happened_at: datetime


class TrackFeedbackService:
    def __init__(
        self, *, engine: AsyncEngine, catalog: CatalogQueries, limiter: RateLimiter
    ) -> None:
        self._engine = engine
        self._catalog = catalog
        self._limiter = limiter

    async def rate(self, user_id: UUID, track_id: UUID, rating: TrackRating) -> None:
        self._limiter.check(FEEDBACK_PER_USER, str(user_id))
        if await self._catalog.track(track_id) is None:
            raise NotFoundError("There is no track with this ID.")
        try:
            async with transaction(self._engine) as conn:
                if await repository.set_rating(conn, user_id, track_id, _STORED[rating]):
                    await self.record(conn, user_id, track_id, FeedbackType(rating.value))
        except IntegrityError as exc:
            # The track was just read, so the missing row is the user.
            raise UnauthenticatedError("This account no longer exists.") from exc

    async def take_back(self, user_id: UUID, track_id: UUID) -> None:
        self._limiter.check(FEEDBACK_PER_USER, str(user_id))
        async with transaction(self._engine) as conn:
            old = await repository.delete_rating(conn, user_id, track_id)
            if old is not None:
                await self.record(conn, user_id, track_id, _TAKEN_BACK[old])

    async def record(
        self, conn: AsyncConnection, user_id: UUID, track_id: UUID, kind: FeedbackType
    ) -> None:
        """In the caller's transaction, so the log always matches what is stored."""
        await repository.add_event(conn, user_id, track_id, kind.value)

    async def rated(
        self,
        user_id: UUID,
        rating: TrackRating | None = None,
        *,
        limit: int | None = None,
        offset: int = 0,
    ) -> Sequence[RatedTrack]:
        """The latest change first."""
        async with transaction(self._engine) as conn:
            rows = await repository.list_ratings(
                conn,
                user_id,
                rating=_STORED[rating] if rating else None,
                limit=limit,
                offset=offset,
            )
        return [RatedTrack(row.track_id, _READ[row.rating], row.updated_at) for row in rows]

    async def events(self, user_id: UUID) -> Sequence[FeedbackEvent]:
        """Oldest first."""
        async with transaction(self._engine) as conn:
            rows = await repository.list_events(conn, user_id)
        return [FeedbackEvent(row.track_id, FeedbackType(row.type), row.created_at) for row in rows]
