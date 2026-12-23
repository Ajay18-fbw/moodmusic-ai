from __future__ import annotations

from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field

from moodmusic_api.core.access import require_catalogue_access
from moodmusic_api.modules.catalog.schemas import Attribution, attribution
from moodmusic_api.modules.playback.service import PlaybackService, UnavailableReason

_RESPONSES: dict[int | str, dict[str, Any]] = {
    401: {"description": "Not signed in (problem details)"},
    404: {"description": "Not in the catalogue"},
    503: {"description": "The database is not reachable (problem details)"},
}

router = APIRouter(
    tags=["playback"], dependencies=[Depends(require_catalogue_access)], responses=_RESPONSES
)


class StreamPlayback(BaseModel):
    kind: Literal["stream"]
    url: str
    mime: str
    attribution: Attribution


class UnavailablePlayback(BaseModel):
    kind: Literal["unavailable"]
    reason: UnavailableReason


PlaybackResponse = Annotated[StreamPlayback | UnavailablePlayback, Field(discriminator="kind")]


def get_playback_service(request: Request) -> PlaybackService:
    service: PlaybackService = request.app.state.playback
    return service


@router.get(
    "/tracks/{track_id}/playback",
    response_model=PlaybackResponse,
    summary="Where to play a track right now",
)
async def get_playback(
    service: Annotated[PlaybackService, Depends(get_playback_service)],
    track_id: UUID,
    refresh: Annotated[
        bool, Query(description="Ask the provider again, because the last address failed")
    ] = False,
) -> StreamPlayback | UnavailablePlayback:
    playback = await service.resolve(track_id, refresh=refresh)
    if isinstance(playback.result, UnavailableReason):
        return UnavailablePlayback(kind="unavailable", reason=playback.result)
    return StreamPlayback(
        kind="stream",
        url=playback.result.url,
        mime=playback.result.mime,
        attribution=attribution(playback.track),
    )
