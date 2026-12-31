"""Use cases: save tracks, and keep them in private playlists."""

from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from moodmusic_api.core.db import transaction
from moodmusic_api.core.errors import ConflictError, NotFoundError, UnauthenticatedError
from moodmusic_api.core.ids import uuid7
from moodmusic_api.core.ratelimit import Limit, RateLimiter
from moodmusic_api.modules.catalog.queries import CatalogQueries, Page, TrackRow
from moodmusic_api.modules.feedback.tracks import (
    FEEDBACK_PER_USER,
    FeedbackType,
    TrackFeedbackService,
    TrackRating,
)
from moodmusic_api.modules.library import repository
from moodmusic_api.modules.library.repository import EntryRow, PlaylistRow
from moodmusic_api.modules.library.schemas import (
    MAX_PLAYLIST_TRACKS,
    Marks,
    NewPlaylist,
    PlaylistChange,
)

MAX_PLAYLISTS = 200
_CHANGES_PER_USER = Limit("playlist-user", 240, 60)


@dataclass(frozen=True, slots=True)
class OpenPlaylist:
    playlist: PlaylistRow
    tracks: list[TrackRow]
    missing_count: int


@dataclass(frozen=True, slots=True)
class TrackExport:
    title: str | None
    artist: str | None
    at: datetime


@dataclass(frozen=True, slots=True)
class RatingExport(TrackExport):
    rating: TrackRating


@dataclass(frozen=True, slots=True)
class FeedbackExport(TrackExport):
    type: FeedbackType


@dataclass(frozen=True, slots=True)
class PlaylistExport:
    name: str
    description: str | None
    created_at: datetime
    updated_at: datetime
    tracks: list[TrackExport]


@dataclass(frozen=True, slots=True)
class LibraryExport:
    track_ratings: list[RatingExport]
    track_feedback: list[FeedbackExport]
    saved_tracks: list[TrackExport]
    playlists: list[PlaylistExport]


class LibraryService:
    def __init__(
        self,
        *,
        engine: AsyncEngine,
        catalog: CatalogQueries,
        feedback: TrackFeedbackService,
        limiter: RateLimiter,
    ) -> None:
        self._engine = engine
        self._catalog = catalog
        self._feedback = feedback
        self._limiter = limiter

    # -------------------------------------------------------------- marks and saved tracks
    async def marks(self, user_id: UUID) -> Marks:
        rated = await self._feedback.rated(user_id)
        async with transaction(self._engine) as conn:
            saved = await repository.list_saved(conn, user_id)
        return Marks(
            liked=[item.track_id for item in rated if item.rating is TrackRating.LIKE],
            disliked=[item.track_id for item in rated if item.rating is TrackRating.DISLIKE],
            saved=[row.track_id for row in saved],
        )

    async def save(self, user_id: UUID, track_id: UUID) -> None:
        self._limiter.check(FEEDBACK_PER_USER, str(user_id))
        await self._require_tracks([track_id])
        try:
            async with transaction(self._engine) as conn:
                if await repository.save_track(conn, user_id, track_id):
                    await self._feedback.record(conn, user_id, track_id, FeedbackType.SAVE)
        except IntegrityError as exc:
            raise UnauthenticatedError("This account no longer exists.") from exc

    async def unsave(self, user_id: UUID, track_id: UUID) -> None:
        self._limiter.check(FEEDBACK_PER_USER, str(user_id))
        async with transaction(self._engine) as conn:
            if await repository.unsave_track(conn, user_id, track_id):
                await self._feedback.record(conn, user_id, track_id, FeedbackType.UNSAVE)

    async def saved_page(self, user_id: UUID, *, limit: int, offset: int) -> Page:
        async with transaction(self._engine) as conn:
            rows = await repository.list_saved(conn, user_id, limit=limit + 1, offset=offset)
        return await self._page([row.track_id for row in rows], limit=limit, offset=offset)

    async def rated_page(
        self, user_id: UUID, rating: TrackRating, *, limit: int, offset: int
    ) -> Page:
        rated = await self._feedback.rated(user_id, rating, limit=limit + 1, offset=offset)
        return await self._page([item.track_id for item in rated], limit=limit, offset=offset)

    async def _page(self, track_ids: Sequence[UUID], *, limit: int, offset: int) -> Page:
        """`track_ids` holds one more than `limit` when there is another page."""
        known = await self._catalog.tracks(track_ids[:limit])
        return Page(
            tuple(known[track_id] for track_id in track_ids[:limit] if track_id in known),
            offset + limit if len(track_ids) > limit else None,
        )

    # -------------------------------------------------------------- playlists
    async def playlists(self, user_id: UUID) -> list[PlaylistRow]:
        async with transaction(self._engine) as conn:
            return await repository.list_playlists(conn, user_id)

    async def create(self, user_id: UUID, body: NewPlaylist) -> PlaylistRow:
        self._limiter.check(_CHANGES_PER_USER, str(user_id))
        await self._require_tracks(body.track_ids)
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
                await repository.append_entries(conn, playlist_id, body.track_ids)
                return await _playlist(conn, user_id, playlist_id)
        except IntegrityError as exc:
            raise UnauthenticatedError("This account no longer exists.") from exc

    async def open(self, user_id: UUID, playlist_id: UUID) -> OpenPlaylist:
        async with transaction(self._engine) as conn:
            playlist = await _playlist(conn, user_id, playlist_id)
            entries = await repository.list_entries(conn, [playlist_id])
        known = await self._catalog.tracks([entry.track_id for entry in entries])
        tracks = [known[entry.track_id] for entry in entries if entry.track_id in known]
        return OpenPlaylist(playlist, tracks, missing_count=len(entries) - len(tracks))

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

    async def add_tracks(self, user_id: UUID, playlist_id: UUID, track_ids: Sequence[UUID]) -> int:
        """Append them. Returns how many were not in the playlist yet."""
        self._limiter.check(_CHANGES_PER_USER, str(user_id))
        await self._require_tracks(track_ids)
        async with transaction(self._engine) as conn:
            present = set(await _locked_track_ids(conn, user_id, playlist_id))
            new = [track_id for track_id in track_ids if track_id not in present]
            if len(present) + len(new) > MAX_PLAYLIST_TRACKS:
                raise ConflictError(f"A playlist holds at most {MAX_PLAYLIST_TRACKS} tracks.")
            await repository.append_entries(conn, playlist_id, new)
        return len(new)

    async def remove_track(self, user_id: UUID, playlist_id: UUID, track_id: UUID) -> None:
        self._limiter.check(_CHANGES_PER_USER, str(user_id))
        async with transaction(self._engine) as conn:
            await _lock(conn, user_id, playlist_id)
            if not await repository.remove_entry(conn, playlist_id, track_id):
                raise NotFoundError("This track is not in the playlist.")

    async def reorder(self, user_id: UUID, playlist_id: UUID, track_ids: Sequence[UUID]) -> None:
        """Refused if `track_ids` does not name exactly the tracks that the user sees."""
        self._limiter.check(_CHANGES_PER_USER, str(user_id))
        shown = {track.id for track in (await self.open(user_id, playlist_id)).tracks}
        async with transaction(self._engine) as conn:
            present = await _locked_track_ids(conn, user_id, playlist_id)
            if sorted(track_ids) != sorted(shown.intersection(present)):
                raise ConflictError("The playlist has changed. Load it again, then sort it.")
            # Tracks that have left the catalogue stay in the playlist, at the end.
            hidden = [track_id for track_id in present if track_id not in shown]
            await repository.reorder_entries(conn, playlist_id, [*track_ids, *hidden])

    async def _require_tracks(self, track_ids: Collection[UUID]) -> None:
        if track_ids and len(await self._catalog.tracks(track_ids)) < len(track_ids):
            raise NotFoundError("There is no track with this ID.")

    # -------------------------------------------------------------- export
    async def export(self, user_id: UUID) -> LibraryExport:
        """Everything the user marked, saved and collected, with names instead of IDs."""
        rated = await self._feedback.rated(user_id)
        events = await self._feedback.events(user_id)
        async with transaction(self._engine) as conn:
            saved = await repository.list_saved(conn, user_id)
            playlists = await repository.list_playlists(conn, user_id)
            entries = await repository.list_entries(conn, [playlist.id for playlist in playlists])
        track_ids = {item.track_id for item in rated} | {event.track_id for event in events}
        track_ids |= {row.track_id for row in saved} | {entry.track_id for entry in entries}
        known = await self._catalog.tracks(track_ids)

        def names(track_id: UUID) -> tuple[str | None, str | None]:
            track = known.get(track_id)
            if track is None:
                return None, None
            return track.title, ", ".join(artist.name for artist in track.artists)

        def of_playlist(playlist_id: UUID, entries: Sequence[EntryRow]) -> list[TrackExport]:
            return [
                TrackExport(*names(entry.track_id), entry.added_at)
                for entry in entries
                if entry.playlist_id == playlist_id
            ]

        return LibraryExport(
            track_ratings=[
                RatingExport(*names(item.track_id), item.changed_at, item.rating) for item in rated
            ],
            track_feedback=[
                FeedbackExport(*names(event.track_id), event.happened_at, event.type)
                for event in events
            ],
            saved_tracks=[TrackExport(*names(row.track_id), row.saved_at) for row in saved],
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


async def _locked_track_ids(conn: AsyncConnection, user_id: UUID, playlist_id: UUID) -> list[UUID]:
    await _lock(conn, user_id, playlist_id)
    return [entry.track_id for entry in await repository.list_entries(conn, [playlist_id])]
