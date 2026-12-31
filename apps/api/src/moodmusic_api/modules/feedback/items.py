"""What a user can like, save or put in a playlist: a catalogue track or a song with a report."""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol
from uuid import UUID

from moodmusic_api.core.errors import NotFoundError
from moodmusic_api.modules.catalog.queries import TrackRow


class ItemKind(StrEnum):
    TRACK = "track"
    SONG = "song"


@dataclass(frozen=True, slots=True)
class ItemRef:
    """`id` is our track ID or the song's MusicBrainz ID.

    The two never collide: ours are version 7 UUIDs, and MusicBrainz uses other versions.
    """

    kind: ItemKind
    id: UUID

    @classmethod
    def of(cls, track_id: UUID | None, song_mbid: UUID | None) -> ItemRef:
        if track_id is not None:
            return cls(ItemKind.TRACK, track_id)
        assert song_mbid is not None  # noqa: S101 - the database checks that one of them is set
        return cls(ItemKind.SONG, song_mbid)

    @property
    def columns(self) -> dict[str, UUID]:
        """The column that points to it, in every table of the `activity` schema."""
        return {"track_id" if self.kind is ItemKind.TRACK else "song_mbid": self.id}


@dataclass(frozen=True, slots=True)
class SongName:
    mbid: UUID
    title: str
    artist: str


Described = TrackRow | SongName


class TrackDirectory(Protocol):
    async def tracks(self, track_ids: Collection[UUID]) -> dict[UUID, TrackRow]: ...


class SongDirectory(Protocol):
    async def recording_ids(self, mbid: UUID) -> Sequence[UUID]: ...

    async def current_ids(self, mbids: Collection[UUID]) -> dict[UUID, UUID]: ...

    async def names(self, mbids: Collection[UUID]) -> dict[UUID, tuple[str, str]]: ...


class ItemDirectory:
    def __init__(self, *, catalog: TrackDirectory, songs: SongDirectory) -> None:
        self._catalog = catalog
        self._songs = songs

    async def describe(self, items: Collection[ItemRef]) -> dict[ItemRef, Described]:
        """Tracks that have left the catalogue are missing from the answer."""
        tracks = await self._catalog.tracks(_ids(items, ItemKind.TRACK))
        songs = await self._songs.names(_ids(items, ItemKind.SONG))
        found: dict[ItemRef, Described] = {
            ItemRef(ItemKind.TRACK, track_id): track for track_id, track in tracks.items()
        }
        for mbid, (title, artist) in songs.items():
            found[ItemRef(ItemKind.SONG, mbid)] = SongName(mbid, title, artist)
        return found

    async def current(self, items: Collection[ItemRef]) -> Mapping[ItemRef, ItemRef]:
        """Under which ID each is known now: MusicBrainz merges songs that are the same."""
        ids = await self._songs.current_ids(_ids(items, ItemKind.SONG))
        return {
            item: ItemRef(item.kind, ids.get(item.id, item.id))
            if item.kind is ItemKind.SONG
            else item
            for item in items
        }

    async def require(self, items: Collection[ItemRef]) -> list[ItemRef]:
        """The same ones under their current IDs, each once. Raises if one does not exist."""
        if len(await self.describe(items)) < len(set(items)):
            raise NotFoundError("There is no track or song with this ID.")
        current = await self.current(items)
        return list(dict.fromkeys(current[item] for item in items))

    async def every_id(self, item: ItemRef) -> list[ItemRef]:
        """The item, and for a song also the IDs that were merged into it."""
        if item.kind is ItemKind.TRACK:
            return [item]
        mbids = await self._songs.recording_ids(item.id)
        return [ItemRef(ItemKind.SONG, mbid) for mbid in mbids] or [item]


def _ids(items: Collection[ItemRef], kind: ItemKind) -> set[UUID]:
    return {item.id for item in items if item.kind is kind}
