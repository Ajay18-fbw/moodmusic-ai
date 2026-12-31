"""Use cases: like a track or song, say that it is not for you, or take either back.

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
from moodmusic_api.core.errors import UnauthenticatedError
from moodmusic_api.core.ratelimit import Limit, RateLimiter
from moodmusic_api.modules.feedback import likes_repository as repository
from moodmusic_api.modules.feedback.items import ItemDirectory, ItemRef

FEEDBACK_PER_USER = Limit("feedback-user", 240, 60)


class Rating(StrEnum):
    LIKE = "like"
    DISLIKE = "dislike"


class FeedbackType(StrEnum):
    LIKE = "like"
    UNLIKE = "unlike"
    DISLIKE = "dislike"
    UNDISLIKE = "undislike"
    SAVE = "save"
    UNSAVE = "unsave"


_STORED = {Rating.LIKE: 1, Rating.DISLIKE: -1}
_READ = {value: rating for rating, value in _STORED.items()}
_TAKEN_BACK = {1: FeedbackType.UNLIKE, -1: FeedbackType.UNDISLIKE}


@dataclass(frozen=True, slots=True)
class RatedItem:
    item: ItemRef
    rating: Rating
    changed_at: datetime


@dataclass(frozen=True, slots=True)
class FeedbackEvent:
    item: ItemRef
    type: FeedbackType
    happened_at: datetime


class LikesService:
    def __init__(self, *, engine: AsyncEngine, items: ItemDirectory, limiter: RateLimiter) -> None:
        self._engine = engine
        self._items = items
        self._limiter = limiter

    async def rate(self, user_id: UUID, item: ItemRef, rating: Rating) -> None:
        self._limiter.check(FEEDBACK_PER_USER, str(user_id))
        [item] = await self._items.require([item])
        _, *merged = await self._items.every_id(item)
        try:
            async with transaction(self._engine) as conn:
                for old in merged:
                    await repository.delete_rating(conn, user_id, old)
                if await repository.set_rating(conn, user_id, item, _STORED[rating]):
                    await self.record(conn, user_id, item, FeedbackType(rating.value))
        except IntegrityError as exc:
            # The track or song was just read, so the missing row is the user.
            raise UnauthenticatedError("This account no longer exists.") from exc

    async def take_back(self, user_id: UUID, item: ItemRef) -> None:
        self._limiter.check(FEEDBACK_PER_USER, str(user_id))
        ids = await self._items.every_id(item)
        async with transaction(self._engine) as conn:
            for known in ids:
                old = await repository.delete_rating(conn, user_id, known)
                if old is not None:
                    await self.record(conn, user_id, known, _TAKEN_BACK[old])

    async def record(
        self, conn: AsyncConnection, user_id: UUID, item: ItemRef, kind: FeedbackType
    ) -> None:
        """In the caller's transaction, so the log always matches what is stored."""
        await repository.add_event(conn, user_id, item, kind.value)

    async def rated(
        self,
        user_id: UUID,
        rating: Rating | None = None,
        *,
        limit: int | None = None,
        offset: int = 0,
    ) -> Sequence[RatedItem]:
        """The latest change first."""
        async with transaction(self._engine) as conn:
            rows = await repository.list_ratings(
                conn,
                user_id,
                rating=_STORED[rating] if rating else None,
                limit=limit,
                offset=offset,
            )
        return [RatedItem(item, _READ[value], at) for item, value, at in rows]

    async def events(self, user_id: UUID) -> Sequence[FeedbackEvent]:
        """Oldest first."""
        async with transaction(self._engine) as conn:
            rows = await repository.list_events(conn, user_id)
        return [FeedbackEvent(item, FeedbackType(kind), at) for item, kind, at in rows]
