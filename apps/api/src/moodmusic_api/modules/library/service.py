"""Use cases: save tracks and songs, and keep them in private playlists."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from moodmusic_api.core.db import transaction
from moodmusic_api.core.errors import ConflictError, NotFoundError, UnauthenticatedError
from moodmusic_api.core.ids import uuid7
from moodmusic_api.core.ratelimit import Limit, RateLimiter
from moodmusic_api.modules.catalog.queries import TrackRow
from moodmusic_api.modules.feedback.items import Described, ItemDirectory, ItemKind, ItemRef
from moodmusic_api.modules.feedback.likes import (
    FEEDBACK_PER_USER,
    FeedbackType,
    LikesService,
    Rating,
)
from moodmusic_api.modules.library import repository
from moodmusic_api.modules.library.repository import EntryRow, PlaylistRow
from moodmusic_api.modules.library.schemas import (
    MAX_PLAYLIST_ITEMS,
    Marks,
    NewPlaylist,
    PlaylistChange,
)

MAX_PLAYLISTS = 200
_CHANGES_PER_USER = Limit("playlist-user", 240, 60)


@dataclass(frozen=True, slots=True)
class Page:
    items: list[Described]
    next_offset: int | None


@dataclass(frozen=True, slots=True)
class OpenPlaylist:
    playlist: PlaylistRow
    items: list[tuple[ItemRef, Described]]
    missing_count: int


@dataclass(frozen=True, slots=True)
class ItemExport:
    kind: ItemKind
    title: str | None
    artist: str | None
    at: datetime


@dataclass(frozen=True, slots=True)
class RatingExport(ItemExport):
    rating: Rating


@dataclass(frozen=True, slots=True)
class FeedbackExport(ItemExport):
    type: FeedbackType


@dataclass(frozen=True, slots=True)
class PlaylistExport:
    name: str
    description: str | None
    created_at: datetime
    updated_at: datetime
    tracks: list[ItemExport]


@dataclass(frozen=True, slots=True)
class LibraryExport:
    track_ratings: list[RatingExport]
    track_feedback: list[FeedbackExport]
    saved_tracks: list[ItemExport]
    playlists: list[PlaylistExport]


class LibraryService:
    def __init__(
        self,
        *,
        engine: AsyncEngine,
        items: ItemDirectory,
        likes: LikesService,
        limiter: RateLimiter,
    ) -> None:
        self._engine = engine
        self._items = items
        self._likes = likes
        self._limiter = limiter

    # -------------------------------------------------------------- marks and saved tracks
    async def marks(self, user_id: UUID) -> Marks:
        rated = await self._likes.rated(user_id)
        async with transaction(self._engine) as conn:
            saved = await repository.list_saved(conn, user_id)
        current = await self._items.current(
            {row.item for row in rated} | {item for item, _ in saved}
        )

        def ids(items: Iterable[ItemRef]) -> list[UUID]:
            return list(dict.fromkeys(ref.id for item in items for ref in (item, current[item])))

        return Marks(
            liked=ids(row.item for row in rated if row.rating is Rating.LIKE),
            disliked=ids(row.item for row in rated if row.rating is Rating.DISLIKE),
            saved=ids(item for item, _ in saved),
        )

    async def save(self, user_id: UUID, item: ItemRef) -> None:
        self._limiter.check(FEEDBACK_PER_USER, str(user_id))
        [item] = await self._items.require([item])
        _, *merged = await self._items.every_id(item)
        try:
            async with transaction(self._engine) as conn:
                for old in merged:
                    await repository.unsave_item(conn, user_id, old)
                if await repository.save_item(conn, user_id, item):
                    await self._likes.record(conn, user_id, item, FeedbackType.SAVE)
        except IntegrityError as exc:
            raise UnauthenticatedError("This account no longer exists.") from exc

    async def unsave(self, user_id: UUID, item: ItemRef) -> None:
        self._limiter.check(FEEDBACK_PER_USER, str(user_id))
        ids = await self._items.every_id(item)
        async with transaction(self._engine) as conn:
            for known in ids:
                if await repository.unsave_item(conn, user_id, known):
                    await self._likes.record(conn, user_id, known, FeedbackType.UNSAVE)

    async def saved_page(self, user_id: UUID, *, limit: int, offset: int) -> Page:
        async with transaction(self._engine) as conn:
            saved = await repository.list_saved(conn, user_id, limit=limit + 1, offset=offset)
        return await self._page([item for item, _ in saved], limit=limit, offset=offset)

    async def rated_page(self, user_id: UUID, rating: Rating, *, limit: int, offset: int) -> Page:
        rated = await self._likes.rated(user_id, rating, limit=limit + 1, offset=offset)
        return await self._page([row.item for row in rated], limit=limit, offset=offset)

    async def _page(self, items: Sequence[ItemRef], *, limit: int, offset: int) -> Page:
        """`items` holds one more than `limit` when there is another page."""
        known = await self._items.describe(items[:limit])
        return Page(
            [known[item] for item in items[:limit] if item in known],
            offset + limit if len(items) > limit else None,
        )

    # -------------------------------------------------------------- playlists
    async def playlists(self, user_id: UUID) -> list[PlaylistRow]:
        async with transaction(self._engine) as conn:
            return await repository.list_playlists(conn, user_id)

    async def create(self, user_id: UUID, body: NewPlaylist) -> PlaylistRow:
        self._limiter.check(_CHANGES_PER_USER, str(user_id))
        items = await self._items.require([ItemRef(item.kind, item.id) for item in body.items])
        playlist_id = uuid7()
        try:
            async with transaction(self._engine) as conn:
                if await repository.count_playlists(conn, user_id) >= MAX_PLAYLISTS:
                    raise ConflictError(f"You can have at most {MAX_PLAYLISTS} playlists.")
                await repository.add_playlist(
                    conn,
                    {
                        "id": playlist_id,
                        "user_id": user_id,
                        "name": body.name,
                        "description": body.description or None,
                    },
                )
                await repository.append_entries(conn, playlist_id, items)
                return await _playlist(conn, user_id, playlist_id)
        except IntegrityError as exc:
            raise UnauthenticatedError("This account no longer exists.") from exc

    async def open(self, user_id: UUID, playlist_id: UUID) -> OpenPlaylist:
        async with transaction(self._engine) as conn:
            playlist = await _playlist(conn, user_id, playlist_id)
            entries = await repository.list_entries(conn, [playlist_id])
        known = await self._items.describe([entry.item for entry in entries])
        items = [(entry.item, known[entry.item]) for entry in entries if entry.item in known]
        return OpenPlaylist(playlist, items, missing_count=len(entries) - len(items))

    async def change(self, user_id: UUID, playlist_id: UUID, body: PlaylistChange) -> PlaylistRow:
        self._limiter.check(_CHANGES_PER_USER, str(user_id))
        values = body.model_dump(exclude_unset=True)
        if "description" in values:
            values["description"] = values["description"] or None
        async with transaction(self._engine) as conn:
            await _lock(conn, user_id, playlist_id, values)
            return await _playlist(conn, user_id, playlist_id)

    async def delete(self, user_id: UUID, playlist_id: UUID) -> None:
        async with transaction(self._engine) as conn:
            if not await repository.delete_playlist(conn, user_id, playlist_id):
                raise _no_playlist()

    async def add_items(self, user_id: UUID, playlist_id: UUID, items: Sequence[ItemRef]) -> int:
        """Append them. Returns how many were not in the playlist yet."""
        self._limiter.check(_CHANGES_PER_USER, str(user_id))
        items = await self._items.require(items)
        # A song can be in there under an ID that was merged into the one asked for.
        same = {known: item for item in items for known in await self._items.every_id(item)}
        async with transaction(self._engine) as conn:
            present = await _locked_items(conn, user_id, playlist_id)
            already = {same[item] for item in present if item in same}
            new = [item for item in items if item not in already]
            if len(present) + len(new) > MAX_PLAYLIST_ITEMS:
                raise ConflictError(f"A playlist holds at most {MAX_PLAYLIST_ITEMS} tracks.")
            await repository.append_entries(conn, playlist_id, new)
        return len(new)

    async def remove_item(self, user_id: UUID, playlist_id: UUID, item: ItemRef) -> None:
        self._limiter.check(_CHANGES_PER_USER, str(user_id))
        async with transaction(self._engine) as conn:
            await _lock(conn, user_id, playlist_id)
            if not await repository.remove_entry(conn, playlist_id, item):
                raise NotFoundError("This is not in the playlist.")

    async def reorder(self, user_id: UUID, playlist_id: UUID, items: Sequence[ItemRef]) -> None:
        """Refused if `items` does not name exactly what the user sees."""
        self._limiter.check(_CHANGES_PER_USER, str(user_id))
        shown = {item for item, _ in (await self.open(user_id, playlist_id)).items}
        async with transaction(self._engine) as conn:
            present = await _locked_items(conn, user_id, playlist_id)
            if Counter(items) != Counter(shown.intersection(present)):
                raise ConflictError("The playlist has changed. Load it again, then sort it.")
            # Tracks that have left the catalogue stay in the playlist, at the end.
            hidden = [item for item in present if item not in shown]
            await repository.reorder_entries(conn, playlist_id, [*items, *hidden])

    # -------------------------------------------------------------- export
    async def export(self, user_id: UUID) -> LibraryExport:
        """Everything the user marked, saved and collected, with names instead of IDs."""
        rated = await self._likes.rated(user_id)
        events = await self._likes.events(user_id)
        async with transaction(self._engine) as conn:
            saved = await repository.list_saved(conn, user_id)
            playlists = await repository.list_playlists(conn, user_id)
            entries = await repository.list_entries(conn, [playlist.id for playlist in playlists])
        refs = {row.item for row in rated} | {event.item for event in events}
        refs |= {item for item, _ in saved} | {entry.item for entry in entries}
        known = await self._items.describe(refs)

        def names(item: ItemRef) -> tuple[ItemKind, str | None, str | None]:
            found = known.get(item)
            if found is None:
                return item.kind, None, None
            if isinstance(found, TrackRow):
                return item.kind, found.title, ", ".join(artist.name for artist in found.artists)
            return item.kind, found.title, found.artist

        def of_playlist(playlist_id: UUID, entries: Sequence[EntryRow]) -> list[ItemExport]:
            return [
                ItemExport(*names(entry.item), entry.added_at)
                for entry in entries
                if entry.playlist_id == playlist_id
            ]

        return LibraryExport(
            track_ratings=[
                RatingExport(*names(row.item), row.changed_at, row.rating) for row in rated
            ],
            track_feedback=[
                FeedbackExport(*names(event.item), event.happened_at, event.type)
                for event in events
            ],
            saved_tracks=[ItemExport(*names(item), at) for item, at in saved],
            playlists=[
                PlaylistExport(
                    name=playlist.name,
                    description=playlist.description,
                    created_at=playlist.created_at,
                    updated_at=playlist.updated_at,
                    tracks=of_playlist(playlist.id, entries),
                )
                for playlist in playlists
            ],
        )


def _no_playlist() -> NotFoundError:
    return NotFoundError("There is no such playlist.")


async def _playlist(conn: AsyncConnection, user_id: UUID, playlist_id: UUID) -> PlaylistRow:
    found = await repository.list_playlists(conn, user_id, playlist_id)
    if not found:
        raise _no_playlist()
    return found[0]


async def _lock(
    conn: AsyncConnection,
    user_id: UUID,
    playlist_id: UUID,
    values: dict[str, str | None] | None = None,
) -> None:
    if not await repository.touch_playlist(conn, user_id, playlist_id, values):
        raise _no_playlist()


async def _locked_items(conn: AsyncConnection, user_id: UUID, playlist_id: UUID) -> list[ItemRef]:
    await _lock(conn, user_id, playlist_id)
    return [entry.item for entry in await repository.list_entries(conn, [playlist_id])]
