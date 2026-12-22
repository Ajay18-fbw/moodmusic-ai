"""Who may call the catalogue and song endpoints before accounts exist (M2)."""

from __future__ import annotations

from fastapi import Request

from moodmusic_api.core.config import Settings
from moodmusic_api.core.errors import UnauthenticatedError


async def require_catalogue_access(request: Request) -> None:
    """Allow only the local development flag for now. M2 replaces this with a signed-in user."""
    settings: Settings = request.app.state.settings
    if not settings.dev_open_catalogue:
        raise UnauthenticatedError("Sign-in is required for this endpoint.")
