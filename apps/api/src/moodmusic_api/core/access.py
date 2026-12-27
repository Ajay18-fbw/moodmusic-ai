"""Who is calling, and who may call the catalogue and song endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from moodmusic_api.core.access_tokens import AccessTokens, Principal
from moodmusic_api.core.config import Settings
from moodmusic_api.core.errors import UnauthenticatedError

_bearer = HTTPBearer(auto_error=False, description="Access token from sign-in or refresh")


async def optional_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> Principal | None:
    """The signed-in user, or None without a token. A bad token is an error, never a guest."""
    if credentials is None:
        return None
    tokens: AccessTokens = request.app.state.access_tokens
    return tokens.verify(credentials.credentials)


OptionalUser = Annotated[Principal | None, Depends(optional_user)]


async def current_user(user: OptionalUser) -> Principal:
    if user is None:
        raise UnauthenticatedError("Sign-in is required for this endpoint.")
    return user


CurrentUser = Annotated[Principal, Depends(current_user)]


async def require_catalogue_access(request: Request, user: OptionalUser) -> None:
    """A signed-in user, or anyone on a local copy with the development flag on."""
    settings: Settings = request.app.state.settings
    if user is None and not settings.dev_open_catalogue:
        raise UnauthenticatedError("Sign-in is required for this endpoint.")
