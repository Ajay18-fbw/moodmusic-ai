from __future__ import annotations

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

from moodmusic_api.modules.catalog.schemas import Track
from moodmusic_api.modules.feedback.items import ItemKind
from moodmusic_api.modules.feedback.likes import Rating

MAX_PLAYLIST_ITEMS = 500


def _storable(text: str) -> str:
    if "\x00" in text:  # PostgreSQL cannot store it
        raise ValueError("remove the null character")
    return text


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


class Item(BaseModel):
    """A catalogue track by its ID, or a song with a report by its MusicBrainz ID."""

    model_config = ConfigDict(extra="forbid", from_attributes=True)

    kind: ItemKind
    id: UUID


Items = Annotated[list[Item], Field(max_length=MAX_PLAYLIST_ITEMS)]


class RatingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rating: Rating


class Marks(BaseModel):
    """IDs of the tracks and songs the user has marked, so that the app can show it everywhere.

    A song that MusicBrainz merged into another is listed under both IDs.
    """

    liked: list[UUID]
    disliked: list[UUID]
    saved: list[UUID]


class NewPlaylist(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name
    description: Description | None = None
    items: Annotated[Items, Field(description="The first tracks and songs, in order")] = []


class PlaylistChange(BaseModel):
    """Only the fields that are sent change. A null description removes it."""

    model_config = ConfigDict(extra="forbid")

    name: Name = "-"
    description: Description | None = None


class AddItems(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: Annotated[list[Item], Field(min_length=1, max_length=100)]


class ItemOrder(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: Annotated[Items, Field(description="Everything shown, in the new order")]


class AddedItems(BaseModel):
    added: Annotated[int, Field(description="What was in the playlist already does not count")]


class LibrarySong(BaseModel):
    """A song with a report. It plays on its report page, in YouTube's player."""

    model_config = ConfigDict(from_attributes=True)

    mbid: UUID
    title: str
    artist: str


class LibraryItem(BaseModel):
    """Either a track or a song."""

    track: Track | None
    song: LibrarySong | None


class LibraryPage(BaseModel):
    items: list[LibraryItem]
    next_cursor: str | None


class PlaylistSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    description: str | None
    item_count: int
    created_at: datetime
    updated_at: datetime


class PlaylistList(BaseModel):
    items: list[PlaylistSummary]


class Playlist(PlaylistSummary):
    items: list[LibraryItem]
    missing_count: Annotated[
        int, Field(description="Tracks of the playlist that have left the catalogue")
    ]
