from __future__ import annotations

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

from moodmusic_api.modules.catalog.schemas import Track
from moodmusic_api.modules.feedback.tracks import TrackRating

MAX_PLAYLIST_TRACKS = 500


def _storable(text: str) -> str:
    if "\x00" in text:  # PostgreSQL cannot store it
        raise ValueError("remove the null character")
    return text


def _without_repeats(ids: list[UUID]) -> list[UUID]:
    return list(dict.fromkeys(ids))


Name = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=100),
    AfterValidator(_storable),
]
Description = Annotated[
    str,
    StringConstraints(strip_whitespace=True, max_length=500),
    AfterValidator(_storable),
]
TrackIds = Annotated[
    list[UUID], Field(max_length=MAX_PLAYLIST_TRACKS), AfterValidator(_without_repeats)
]


class RatingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rating: TrackRating


class Marks(BaseModel):
    """What the user has marked, so that every track in the app can show it."""

    liked: list[UUID]
    disliked: list[UUID]
    saved: list[UUID]


class NewPlaylist(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name
    description: Description | None = None
    track_ids: Annotated[TrackIds, Field(description="The first tracks, in order")] = []


class PlaylistChange(BaseModel):
    """Only the fields that are sent change. A null description removes it."""

    model_config = ConfigDict(extra="forbid")

    name: Name = "-"
    description: Description | None = None


class AddTracks(BaseModel):
    model_config = ConfigDict(extra="forbid")

    track_ids: Annotated[TrackIds, Field(min_length=1)]


class TrackOrder(BaseModel):
    model_config = ConfigDict(extra="forbid")

    track_ids: Annotated[
        list[UUID],
        Field(max_length=MAX_PLAYLIST_TRACKS, description="Every track shown, in the new order"),
    ]


class AddedTracks(BaseModel):
    added: Annotated[
        int, Field(description="Tracks that were in the playlist already do not count")
    ]


class PlaylistSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    description: str | None
    track_count: int
    created_at: datetime
    updated_at: datetime


class PlaylistList(BaseModel):
    items: list[PlaylistSummary]


class Playlist(PlaylistSummary):
    tracks: list[Track]
    missing_count: Annotated[
        int, Field(description="Tracks of the playlist that have left the catalogue")
    ]
