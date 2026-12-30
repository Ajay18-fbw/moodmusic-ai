from __future__ import annotations

import dataclasses
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field

from moodmusic_api.core.access import OptionalUser, require_catalogue_access
from moodmusic_api.modules.feedback.router import get_song_moods
from moodmusic_api.modules.feedback.service import SongMoodService
from moodmusic_api.modules.songs.schemas import (
    SongReportResponse,
    SongSearchResponse,
    SongSuggestion,
    SongSuggestions,
    report_response,
    search_response,
)
from moodmusic_api.modules.songs.service import SongService
from moodmusic_api.modules.songs.videos import NoVideoReason, VideoService

_RESPONSES: dict[int | str, dict[str, Any]] = {
    401: {"description": "Not signed in (problem details)"},
    503: {
        "description": "MusicBrainz or the database is unavailable and nothing is stored "
        "(problem details; `reason` and `Retry-After` when MusicBrainz is the cause)"
    },
}

router = APIRouter(
    prefix="/songs",
    tags=["songs"],
    dependencies=[Depends(require_catalogue_access)],
    responses=_RESPONSES,
)


def get_song_service(request: Request) -> SongService:
    service: SongService = request.app.state.songs
    return service


Service = Annotated[SongService, Depends(get_song_service)]
SongMoods = Annotated[SongMoodService, Depends(get_song_moods)]


@router.get(
    "/search", response_model=SongSearchResponse, summary="Search any song by title and artist"
)
async def search_songs(
    service: Service,
    q: Annotated[str, Query(min_length=1, max_length=120, description="Title and/or artist")],
    limit: Annotated[int, Query(ge=1, le=25)] = 10,
) -> SongSearchResponse:
    return search_response(await service.search(q, limit))


@router.get(
    "/suggestions", response_model=SongSuggestions, summary="Songs to offer while somebody types"
)
async def suggest_songs(
    service: Service,
    q: Annotated[str, Query(min_length=1, max_length=120, description="What was typed so far")],
    limit: Annotated[int, Query(ge=1, le=10)] = 6,
) -> SongSuggestions:
    songs = await service.suggest(q, limit)
    return SongSuggestions(
        items=[
            SongSuggestion(mbid=song.mbid, title=song.title, artist=song.artist_credit)
            for song in songs
        ]
    )


@router.get(
    "/{mbid}/report",
    response_model=SongReportResponse,
    summary="Report on one song: facts with their sources, and how listeners say it feels",
    responses={404: {"description": "MusicBrainz has no such recording (problem details)"}},
)
async def song_report(
    service: Service, moods: SongMoods, user: OptionalUser, mbid: UUID
) -> SongReportResponse:
    outcome = await service.report(mbid)
    summary = await moods.summary(outcome.song.facts.mbid, user.user_id if user else None)
    return report_response(outcome, summary)


class SongVideo(BaseModel):
    video_id: str
    title: str
    channel: str
    duration_ms: int | None


class SongVideos(BaseModel):
    kind: Literal["videos"]
    items: list[SongVideo]


class NoSongVideos(BaseModel):
    kind: Literal["unavailable"]
    reason: NoVideoReason


SongVideosResponse = Annotated[SongVideos | NoSongVideos, Field(discriminator="kind")]


def get_video_service(request: Request) -> VideoService:
    service: VideoService = request.app.state.videos
    return service


@router.get(
    "/{mbid}/videos",
    response_model=SongVideosResponse,
    summary="YouTube videos that may play this song, the likeliest first",
    responses={404: {"description": "MusicBrainz has no such recording (problem details)"}},
)
async def song_videos(
    service: Annotated[VideoService, Depends(get_video_service)], mbid: UUID
) -> SongVideos | NoSongVideos:
    """Ask only when somebody wants to play the song: Google allows 100 new searches a day."""
    found = await service.find(mbid)
    if isinstance(found, NoVideoReason):
        return NoSongVideos(kind="unavailable", reason=found)
    return SongVideos(
        kind="videos", items=[SongVideo(**dataclasses.asdict(video)) for video in found]
    )
