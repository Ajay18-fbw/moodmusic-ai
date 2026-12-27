from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request

from moodmusic_api.core.access import CurrentUser
from moodmusic_api.modules.feedback.schemas import SongMoodRequest, SongMoodResponse
from moodmusic_api.modules.feedback.service import SongMoodService

router = APIRouter(
    prefix="/songs/{mbid}/mood-rating",
    tags=["songs"],
    responses={
        401: {"description": "Not signed in (problem details)"},
        404: {"description": "No report on this song has been opened yet (problem details)"},
        429: {"description": "Too many requests (problem details, with `Retry-After`)"},
    },
)


def get_song_moods(request: Request) -> SongMoodService:
    service: SongMoodService = request.app.state.song_moods
    return service


Service = Annotated[SongMoodService, Depends(get_song_moods)]


@router.put("", summary="Say how this song feels (one rating per user, replaced on change)")
async def rate_song(
    mbid: UUID, body: SongMoodRequest, user: CurrentUser, service: Service
) -> SongMoodResponse:
    return SongMoodResponse.of(await service.rate(mbid, user.user_id, body.mood))


@router.delete("", summary="Take back your rating")
async def remove_song_rating(mbid: UUID, user: CurrentUser, service: Service) -> SongMoodResponse:
    return SongMoodResponse.of(await service.remove(mbid, user.user_id))
