from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any
from urllib.parse import urlsplit

from fastapi import APIRouter, Cookie, Depends, Request, Response, status

from moodmusic_api.core.access import CurrentUser
from moodmusic_api.core.config import Settings
from moodmusic_api.core.errors import ForbiddenError
from moodmusic_api.modules.identity.consents import ConsentPurpose, ConsentService
from moodmusic_api.modules.identity.schemas import (
    ConsentRequest,
    ConsentResponse,
    ConsentsResponse,
    LoginRequest,
    OnboardingRequest,
    RegisterRequest,
    SessionResponse,
    UserResponse,
)
from moodmusic_api.modules.identity.service import Client, IdentityService, SignedIn

REFRESH_COOKIE = "mm_refresh"
_COOKIE_PATH = "/api/v1/auth"
_BROWSERS = (("Edg/", "Edge"), ("OPR/", "Opera"), ("Firefox/", "Firefox"), ("Chrome/", "Chrome"))
_SYSTEMS = (
    ("Android", "Android"),
    ("iPhone", "iOS"),
    ("iPad", "iOS"),
    ("Windows", "Windows"),
    ("Mac OS X", "macOS"),
    ("Linux", "Linux"),
)

LIMITED: dict[int | str, dict[str, Any]] = {
    429: {"description": "Too many attempts (problem details, with `Retry-After`)"}
}
_NO_SESSION: dict[int | str, dict[str, Any]] = {
    401: {"description": "Not signed in (problem details)"}
}

auth_router = APIRouter(prefix="/auth", tags=["auth"])
me_router = APIRouter(prefix="/me", tags=["me"], responses=_NO_SESSION)


def get_identity(request: Request) -> IdentityService:
    service: IdentityService = request.app.state.identity
    return service


def get_consents(request: Request) -> ConsentService:
    service: ConsentService = request.app.state.consents
    return service


def require_same_origin(request: Request) -> None:
    """CSRF defence for the endpoints that act on the cookie alone (ADR-006)."""
    settings: Settings = request.app.state.settings
    origin = request.headers.get("origin", "")
    if settings.app_origin is not None:
        same_origin = origin == settings.app_origin
    else:
        same_origin = origin != "" and urlsplit(origin).netloc == request.headers.get("host")
    if not same_origin or request.headers.get("x-requested-with") != "moodmusic":
        raise ForbiddenError("This request did not come from the app.")


def describe_client(request: Request) -> Client:
    """Only a coarse device name is kept, such as "Firefox on Windows"."""
    agent = request.headers.get("user-agent", "")
    browser = next((name for mark, name in _BROWSERS if mark in agent), None)
    if browser is None and "Safari/" in agent:
        browser = "Safari"
    system = next((name for mark, name in _SYSTEMS if mark in agent), None)
    summary = " on ".join(part for part in (browser, system) if part)
    return Client(
        ip=request.client.host if request.client else "unknown",
        user_agent_summary=summary or None,
    )


Service = Annotated[IdentityService, Depends(get_identity)]
Consents = Annotated[ConsentService, Depends(get_consents)]
CallerDevice = Annotated[Client, Depends(describe_client)]
RefreshCookie = Annotated[str | None, Cookie(alias=REFRESH_COOKIE, include_in_schema=False)]


def _is_secure(request: Request) -> bool:
    # Plain http is possible only on a local copy, where some browsers drop Secure cookies.
    settings: Settings = request.app.state.settings
    return settings.is_production_like or request.url.scheme == "https"


def respond_with_session(
    request: Request, response: Response, signed_in: SignedIn
) -> SessionResponse:
    remaining = signed_in.refresh_expires_at - datetime.now(UTC)
    response.set_cookie(
        REFRESH_COOKIE,
        signed_in.refresh_token,
        max_age=int(remaining.total_seconds()),
        path=_COOKIE_PATH,
        secure=_is_secure(request),
        httponly=True,
        samesite="strict",
    )
    return SessionResponse.of(signed_in)


def clear_session_cookie(request: Request, response: Response) -> None:
    response.delete_cookie(
        REFRESH_COOKIE,
        path=_COOKIE_PATH,
        secure=_is_secure(request),
        httponly=True,
        samesite="strict",
    )


@auth_router.post(
    "/register",
    status_code=status.HTTP_201_CREATED,
    summary="Create an account and sign in",
    responses={409: {"description": "The email is taken (problem details)"}} | LIMITED,
)
async def register(
    body: RegisterRequest,
    request: Request,
    response: Response,
    service: Service,
    client: CallerDevice,
) -> SessionResponse:
    signed_in = await service.register(
        email=body.email,
        password=body.password,
        display_name=body.display_name,
        timezone=body.timezone,
        client=client,
    )
    return respond_with_session(request, response, signed_in)


@auth_router.post(
    "/login",
    summary="Sign in",
    responses={
        401: {"description": "Wrong email or password, without saying which (problem details)"},
        409: {
            "description": "The account is being deleted (problem details, with `cancel_url` and "
            "`grace_period_ends`)"
        },
    }
    | LIMITED,
)
async def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    service: Service,
    client: CallerDevice,
) -> SessionResponse:
    signed_in = await service.login(email=body.email, password=body.password, client=client)
    return respond_with_session(request, response, signed_in)


@auth_router.post(
    "/refresh",
    dependencies=[Depends(require_same_origin)],
    summary="Exchange the refresh cookie for a new access token and a new cookie",
    responses={403: {"description": "Not sent by the app (problem details)"}}
    | _NO_SESSION
    | LIMITED,
)
async def refresh(
    request: Request,
    response: Response,
    service: Service,
    client: CallerDevice,
    refresh_token: RefreshCookie = None,
) -> SessionResponse:
    return respond_with_session(request, response, await service.refresh(refresh_token, client))


@auth_router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_same_origin)],
    summary="End this session",
    responses={403: {"description": "Not sent by the app (problem details)"}},
)
async def logout(
    request: Request, response: Response, service: Service, refresh_token: RefreshCookie = None
) -> None:
    await service.logout(refresh_token)
    clear_session_cookie(request, response)


@me_router.get("", summary="The signed-in user")
async def me(user: CurrentUser, service: Service) -> UserResponse:
    return UserResponse.of(await service.profile(user.user_id))


@me_router.get("/consents", summary="The user's privacy choices (off until turned on)")
async def list_consents(user: CurrentUser, service: Consents) -> ConsentsResponse:
    states = await service.current(user.user_id)
    return ConsentsResponse(consents=[ConsentResponse.of(state) for state in states])


@me_router.put("/consents/{purpose}", summary="Change one privacy choice", responses=LIMITED)
async def choose_consent(
    purpose: ConsentPurpose, body: ConsentRequest, user: CurrentUser, service: Consents
) -> ConsentResponse:
    return ConsentResponse.of(await service.choose(user.user_id, purpose, body.granted))


@me_router.post("/onboarding", summary="Save the answers of the welcome screen", responses=LIMITED)
async def finish_onboarding(
    body: OnboardingRequest, user: CurrentUser, service: Consents
) -> UserResponse:
    choices = {ConsentPurpose(name): granted for name, granted in body.consents}
    return UserResponse.of(await service.finish_onboarding(user.user_id, choices))
