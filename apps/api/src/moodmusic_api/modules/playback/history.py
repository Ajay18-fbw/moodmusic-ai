"""Use cases: remember what a user plays, look back at it, and forget it again."""

from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine

from moodmusic_api.core.db import transaction
from moodmusic_api.core.errors import NotFoundError, UnauthenticatedError
from moodmusic_api.core.ratelimit import Limit, RateLimiter
from moodmusic_api.modules.catalog.queries import TrackRow
from moodmusic_api.modules.playback import repository
from moodmusic_api.modules.playback.repository import PlayRow

_LOG_PER_USER = Limit("feedback-user", 240, 60)


class EndReason(StrEnum):
    COMPLETED = "completed"  # the track reached its end
    SKIPPED = "skipped"  # the user moved on to another one
    STOPPED = "stopped"  # the page was closed
    ERROR = "error"


class Outcome(StrEnum):
    COMPLETED = "completed"  # at least 80 % was heard, however it ended
    SKIPPED = "skipped"


@dataclass(frozen=True, slots=True)
class HistoryItem:
    play: PlayRow
    track: TrackRow | None  # None for a song, or if the track has left the catalogue
    song: tuple[str, str] | None  # title and artist


@dataclass(frozen=True, slots=True)
class HistoryPage:
    items: list[HistoryItem]
    next_before_id: int | None


@dataclass(frozen=True, slots=True)
class PlayExport:
    title: str | None
    artist: str | None
    source: str
    started_at: datetime
    ended_at: datetime | None
    ms_played: int | None
    end_reason: str | None


class TrackDirectory(Protocol):
    async def track(self, track_id: UUID) -> TrackRow | None: ...

    async def tracks(self, track_ids: Collection[UUID]) -> dict[UUID, TrackRow]: ...


class SongDirectory(Protocol):
    async def recording_ids(self, mbid: UUID) -> Sequence[UUID]: ...

    async def names(self, mbids: Collection[UUID]) -> dict[UUID, tuple[str, str]]: ...


class HistoryService:
    def __init__(
        self,
        *,
        engine: AsyncEngine,
        catalog: TrackDirectory,
        songs: SongDirectory,
        limiter: RateLimiter,
    ) -> None:
        self._engine = engine
        self._catalog = catalog
        self._songs = songs
        self._limiter = limiter

    async def start_track(self, user_id: UUID, track_id: UUID) -> PlayRow:
        self._limiter.check(_LOG_PER_USER, str(user_id))
        track = await self._catalog.track(track_id)
        if track is None:
            raise NotFoundError("There is no track with this ID.")
        return await self._add(
            user_id,
            track_id=track_id,
            source_provider=track.provider,
            track_duration_ms=track.duration_ms,
            ms_played=0,
        )

    async def start_song(self, user_id: UUID, mbid: UUID) -> PlayRow:
        """A song in YouTube's own player, which does not tell us how much was heard."""
        self._limiter.check(_LOG_PER_USER, str(user_id))
        mbids = await self._songs.recording_ids(mbid)
        if not mbids:
            raise NotFoundError("No report on this song has been opened yet.")
        return await self._add(user_id, song_mbid=mbids[0], source_provider="youtube")

    async def _add(self, user_id: UUID, **values: object) -> PlayRow:
        try:
            async with transaction(self._engine) as conn:
                return await repository.add_play(conn, {"user_id": user_id} | values)
        except IntegrityError as exc:
            # The track or song was just read, so the missing row is the user.
            raise UnauthenticatedError("This account no longer exists.") from exc

    async def report(
        self, user_id: UUID, play_id: int, *, ms_played: int, end_reason: EndReason | None
    ) -> None:
        self._limiter.check(_LOG_PER_USER, str(user_id))
        async with transaction(self._engine) as conn:
            if not await repository.update_play(
                conn, user_id, play_id, ms_played=ms_played, end_reason=end_reason
            ):
                raise NotFoundError("There is no such play.")

    async def page(
        self,
        user_id: UUID,
        *,
        since: datetime | None,
        until: datetime | None,
        outcome: Outcome | None,
        before_id: int | None,
        limit: int,
    ) -> HistoryPage:
        async with transaction(self._engine) as conn:
            plays = await repository.list_plays(
                conn,
                user_id,
                since=since,
                until=until,
                outcome=outcome,
                before_id=before_id,
                limit=limit + 1,  # one more says whether there is another page
            )
        shown = plays[:limit]
        return HistoryPage(
            items=await self._describe(shown),
            next_before_id=shown[-1].id if len(plays) > limit else None,
        )

    async def forget(self, user_id: UUID, play_id: int) -> None:
        async with transaction(self._engine) as conn:
            if not await repository.delete_play(conn, user_id, play_id):
                raise NotFoundError("There is no such play.")

    async def forget_all(self, user_id: UUID) -> None:
        async with transaction(self._engine) as conn:
            await repository.delete_all_plays(conn, user_id)

    async def export(self, user_id: UUID) -> list[PlayExport]:
        """Oldest first."""
        async with transaction(self._engine) as conn:
            plays = await repository.list_plays(conn, user_id)
        exported = []
        for item in reversed(await self._describe(plays)):
            title, artist = item.song or (None, None)
            if item.track:
                title = item.track.title
                artist = ", ".join(ref.name for ref in item.track.artists)
            exported.append(
                PlayExport(
                    title=title,
                    artist=artist,
                    source=item.play.source_provider,
                    started_at=item.play.started_at,
                    ended_at=item.play.ended_at,
                    ms_played=item.play.ms_played,
                    end_reason=item.play.end_reason,
                )
            )
        return exported

    async def _describe(self, plays: Sequence[PlayRow]) -> list[HistoryItem]:
        track_ids = {play.track_id for play in plays if play.track_id}
        song_mbids = {play.song_mbid for play in plays if play.song_mbid}
        tracks = await self._catalog.tracks(track_ids) if track_ids else {}
        songs = await self._songs.names(song_mbids) if song_mbids else {}
        return [
            HistoryItem(
                play=play,
                track=tracks.get(play.track_id) if play.track_id else None,
                song=songs.get(play.song_mbid) if play.song_mbid else None,
            )
            for play in plays
        ]
