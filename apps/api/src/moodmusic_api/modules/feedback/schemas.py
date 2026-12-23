from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

from moodmusic_api.modules.feedback.service import MIN_RATINGS, MoodSummary, SongMood


class MoodCount(BaseModel):
    mood: SongMood
    count: int


class ListenerMood(BaseModel):
    """What listeners say. `moods` is empty until there are `min_ratings` ratings."""

    status: Literal["known", "not_enough_data"]
    message: str | None
    rating_count: int
    min_ratings: int
    moods: list[MoodCount]


class SongMoodRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mood: SongMood


class SongMoodResponse(BaseModel):
    your_mood_rating: SongMood | None
    listener_mood: ListenerMood

    @classmethod
    def of(cls, summary: MoodSummary) -> SongMoodResponse:
        return cls(your_mood_rating=summary.your_mood, listener_mood=listener_mood(summary))


def listener_mood(summary: MoodSummary) -> ListenerMood:
    known = summary.counts is not None
    return ListenerMood(
        status="known" if known else "not_enough_data",
        message=None if known else "not enough data yet",
        rating_count=summary.rating_count,
        min_ratings=MIN_RATINGS,
        moods=[MoodCount(mood=mood, count=n) for mood, n in (summary.counts or {}).items()],
    )
