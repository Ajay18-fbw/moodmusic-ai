from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from pydantic import AwareDatetime

from moodmusic_api.core.access import CurrentUser
from moodmusic_api.modules.mood.schemas import (
    Checkin,
    CheckinChange,
    CheckinOptions,
    CheckinRequest,
    CheckinsResponse,
)
from moodmusic_api.modules.mood.service import MoodService

_NOT_FOUND: dict[int | str, dict[str, Any]] = {
    404: {"description": "Not there, or not yours (problem details)"}
}
_STORES: dict[int | str, dict[str, Any]] = {
    403: {"description": "The user has not turned on `mood_tracking` (problem details)"},
    429: {"description": "Too many requests (problem details, with `Retry-After`)"},
    503: {"description": "A note was sent, but the server has no key to encrypt it with"},
}

router = APIRouter(
    tags=["mood"], responses={401: {"description": "Not signed in (problem details)"}}
)


def get_mood(request: Request) -> MoodService:
    service: MoodService = request.app.state.mood
    return service


Service = Annotated[MoodService, Depends(get_mood)]


@router.post(
    "/mood-checkins",
    status_code=status.HTTP_201_CREATED,
    summary="Keep a check-in",
    responses=_STORES,
)
async def add_checkin(body: CheckinRequest, user: CurrentUser, service: Service) -> Checkin:
    return await service.add(user.user_id, body)


@router.get("/mood-checkins", summary="The user's check-ins, newest first")
async def list_checkins(
    user: CurrentUser,
    service: Service,
    since: Annotated[AwareDatetime | None, Query(alias="from")] = None,
    until: Annotated[AwareDatetime | None, Query(alias="to", description="Not included")] = None,
    cursor: Annotated[UUID | None, Query(description="From `next_cursor`")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> CheckinsResponse:
    page = await service.page(user.user_id, since=since, until=until, before_id=cursor, limit=limit)
    return CheckinsResponse(
        items=page.items, next_cursor=str(page.next_before_id) if page.next_before_id else None
    )


@router.get("/mood-checkins/options", summary="What a check-in can hold on this server")
async def checkin_options(user: CurrentUser, service: Service) -> CheckinOptions:
    return CheckinOptions(can_save_notes=service.can_save_notes)


@router.get("/mood-checkins/{checkin_id}", summary="One check-in", responses=_NOT_FOUND)
async def get_checkin(checkin_id: UUID, user: CurrentUser, service: Service) -> Checkin:
    return await service.get(user.user_id, checkin_id)


@router.patch(
    "/mood-checkins/{checkin_id}", summary="Correct a check-in", responses=_STORES | _NOT_FOUND
)
async def change_checkin(
    checkin_id: UUID, body: CheckinChange, user: CurrentUser, service: Service
) -> Checkin:
    return await service.change(user.user_id, checkin_id, body)


@router.delete(
    "/mood-checkins/{checkin_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete one check-in for good",
    responses=_NOT_FOUND,
)
async def delete_checkin(checkin_id: UUID, user: CurrentUser, service: Service) -> None:
    await service.forget(user.user_id, checkin_id)


@router.delete(
    "/me/wellbeing",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete all check-ins for good",
)
async def delete_wellbeing(user: CurrentUser, service: Service) -> None:
    await service.forget_all(user.user_id)
