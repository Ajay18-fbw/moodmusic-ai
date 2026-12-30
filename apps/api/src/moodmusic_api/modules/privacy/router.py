from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response, status

from moodmusic_api.core.access import CurrentUser
from moodmusic_api.modules.identity.router import (
    LIMITED,
    CallerDevice,
    clear_session_cookie,
    respond_with_session,
)
from moodmusic_api.modules.identity.schemas import LoginRequest, SessionResponse
from moodmusic_api.modules.privacy.schemas import (
    EXPORT_SCHEMA_PATH,
    AccountExport,
    DeleteAccountRequest,
    DeletionResponse,
)
from moodmusic_api.modules.privacy.service import PrivacyService

_NOT_SIGNED_IN: dict[int | str, dict[str, Any]] = {
    401: {"description": "Not signed in (problem details)"}
}

router = APIRouter(tags=["privacy"])


def get_privacy(request: Request) -> PrivacyService:
    service: PrivacyService = request.app.state.privacy
    return service


Service = Annotated[PrivacyService, Depends(get_privacy)]


@router.post(
    "/me/export",
    summary="Download everything stored about the signed-in user",
    responses=_NOT_SIGNED_IN | LIMITED,
)
async def export_account(user: CurrentUser, service: Service, response: Response) -> AccountExport:
    export = await service.export(user.user_id)
    response.headers["Content-Disposition"] = (
        f'attachment; filename="moodmusic-data-{export.exported_at:%Y-%m-%d}.json"'
    )
    return export


@router.get(EXPORT_SCHEMA_PATH, summary="JSON Schema of the export file")
async def export_schema() -> dict[str, Any]:
    return AccountExport.model_json_schema(mode="serialization")


@router.delete(
    "/me",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Close the account now and delete it after 7 days",
    responses=_NOT_SIGNED_IN | LIMITED,
)
async def delete_account(
    body: DeleteAccountRequest,
    user: CurrentUser,
    service: Service,
    request: Request,
    response: Response,
) -> DeletionResponse:
    grace_period_ends = await service.request_deletion(user.user_id, body.password)
    clear_session_cookie(request, response)
    return DeletionResponse(grace_period_ends=grace_period_ends)


@router.post(
    "/auth/deletion/cancel",
    summary="Keep an account that is being deleted, and sign in",
    responses={401: {"description": "Wrong email or password (problem details)"}} | LIMITED,
)
async def cancel_deletion(
    body: LoginRequest,
    request: Request,
    response: Response,
    service: Service,
    client: CallerDevice,
) -> SessionResponse:
    signed_in = await service.cancel_deletion(
        email=body.email, password=body.password, client=client
    )
    return respond_with_session(request, response, signed_in)
