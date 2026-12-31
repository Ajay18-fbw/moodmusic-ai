from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Self
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Query, Request, status
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from moodmusic_api.core.access import CurrentUser
from moodmusic_api.modules.catalog.schemas import Track, track_response
from moodmusic_api.modules.playback.history import (
    EndReason,
    HistoryItem,
    HistoryService,
    Outcome,
)

_ONE_DAY_MS = 24 * 3600 * 1000
_NOT_FOUND: dict[int | str, dict[str, Any]] = {
    404: {"description": "Not there, or not yours (problem details)"}
}
_LIMITED: dict[int | str, dict[str, Any]] = {
    429: {"description": "Too many requests (problem details, with `Retry-After`)"}
}

router = APIRouter(
    tags=["history"], responses={401: {"description": "Not signed in (problem details)"}}
)


PlayId = Annotated[int, Path(ge=1, lt=2**63)]


class PlayRequest(BaseModel):
    """Either a catalogue track, or a report song that plays in YouTube's player."""

    model_config = ConfigDict(extra="forbid")

    track_id: UUID | None = None
    song_mbid: UUID | None = None

    @model_validator(mode="after")
    def _one_of_them(self) -> Self:
        if (self.track_id is None) == (self.song_mbid is None):
            raise ValueError("send either track_id or song_mbid")
        return self


class PlayResponse(BaseModel):
    id: int
    started_at: datetime


class PlayReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ms_played: Annotated[
        int, Field(ge=0, le=_ONE_DAY_MS, description="Heard so far, without the parts jumped over")
    ]
    end_reason: Annotated[
        EndReason | None, Field(description="Leave out while the track is still playing")
    ] = None


class HistorySong(BaseModel):
    mbid: UUID
    title: str
    artist: str


class HistoryEntry(BaseModel):
    id: int
    started_at: datetime
    ms_played: Annotated[int | None, Field(description="Null for songs played on YouTube")]
    end_reason: EndReason | None
    completed: Annotated[bool, Field(description="At least 80 % was heard")]
    track: Annotated[Track | None, Field(description="Null if it has left the catalogue")]
    song: HistorySong | None

    @classmethod
    def of(cls, item: HistoryItem) -> HistoryEntry:
        play = item.play
        song = None
        if play.song_mbid and item.song:
            song = HistorySong(mbid=play.song_mbid, title=item.song[0], artist=item.song[1])
        return cls(
            id=play.id,
            started_at=play.started_at,
            ms_played=play.ms_played,
            end_reason=EndReason(play.end_reason) if play.end_reason else None,
            completed=play.completed,
            track=track_response(item.track) if item.track else None,
            song=song,
        )


class HistoryResponse(BaseModel):
    items: list[HistoryEntry]
    next_cursor: str | None


def get_history(request: Request) -> HistoryService:
    service: HistoryService = request.app.state.history
    return service


Service = Annotated[HistoryService, Depends(get_history)]


@router.post(
    "/plays",
    status_code=status.HTTP_201_CREATED,
    summary="Remember that a track or song started",
    responses=_NOT_FOUND | _LIMITED,
)
async def start_play(body: PlayRequest, user: CurrentUser, service: Service) -> PlayResponse:
    if body.track_id is not None:
        play = await service.start_track(user.user_id, body.track_id)
    else:
        assert body.song_mbid is not None  # noqa: S101  # checked by the model
        play = await service.start_song(user.user_id, body.song_mbid)
    return PlayResponse(id=play.id, started_at=play.started_at)


@router.patch(
    "/plays/{play_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Say how much of a track was heard, and how it ended",
    responses=_NOT_FOUND | _LIMITED,
)
async def report_play(
    play_id: PlayId, body: PlayReport, user: CurrentUser, service: Service
) -> None:
    await service.report(
        user.user_id, play_id, ms_played=body.ms_played, end_reason=body.end_reason
    )


@router.get("/me/history", summary="What the user played, newest first")
async def list_history(
    user: CurrentUser,
    service: Service,
    since: Annotated[AwareDatetime | None, Query(alias="from")] = None,
    until: Annotated[AwareDatetime | None, Query(alias="to", description="Not included")] = None,
    outcome: Annotated[Outcome | None, Query(alias="filter")] = None,
    cursor: Annotated[
        str | None, Query(pattern=r"^[1-9]\d{0,17}$", description="From `next_cursor`")
    ] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> HistoryResponse:
    page = await service.page(
        user.user_id,
        since=since,
        until=until,
        outcome=outcome,
        before_id=int(cursor) if cursor else None,
        limit=limit,
    )
    return HistoryResponse(
        items=[HistoryEntry.of(item) for item in page.items],
        next_cursor=str(page.next_before_id) if page.next_before_id else None,
    )


@router.delete(
    "/me/history/{play_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete one entry for good",
    responses=_NOT_FOUND,
)
async def delete_history_entry(play_id: PlayId, user: CurrentUser, service: Service) -> None:
    await service.forget(user.user_id, play_id)


@router.delete(
    "/me/history", status_code=status.HTTP_204_NO_CONTENT, summary="Delete all entries for good"
)
async def delete_history(user: CurrentUser, service: Service) -> None:
    await service.forget_all(user.user_id)
