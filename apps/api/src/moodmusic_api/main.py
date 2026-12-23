"""Application factory.

Run locally:  uv run uvicorn moodmusic_api.main:create_app --factory --reload
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI

from moodmusic_api.core.config import Settings, get_settings
from moodmusic_api.core.db import create_engine
from moodmusic_api.core.errors import register_exception_handlers
from moodmusic_api.core.logging import configure_logging, get_logger
from moodmusic_api.core.middleware import RequestContextMiddleware
from moodmusic_api.modules.ops.router import router as ops_router
from moodmusic_api.modules.songs.repository import SongRepository
from moodmusic_api.modules.songs.router import router as songs_router
from moodmusic_api.modules.songs.service import SongService
from moodmusic_api.providers.musicbrainz import MusicBrainzClient
from moodmusic_api.providers.song_index import LocalSongSearch

API_PREFIX = "/api/v1"


def create_app(
    settings: Settings | None = None,
    *,
    musicbrainz_transport: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    """Build the app. `musicbrainz_transport` lets tests replace the network."""
    settings = settings or get_settings()
    configure_logging(level=settings.log_level, json=settings.log_json)
    log = get_logger(__name__)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # First, so that a wrong path stops start-up before anything else is open.
        local_search = LocalSongSearch(settings.song_index) if settings.song_index else None
        app.state.engine = create_engine(settings)
        musicbrainz = MusicBrainzClient(
            contact=settings.musicbrainz_contact,
            app_version=settings.version,
            min_interval_seconds=settings.musicbrainz_min_interval_seconds,
            transport=musicbrainz_transport,
        )
        app.state.songs = SongService(
            repository=SongRepository(app.state.engine),
            search=local_search or musicbrainz,
            lookup=musicbrainz,
        )
        if settings.musicbrainz_contact is None:
            log.warning("musicbrainz.not_configured", missing="MM_MUSICBRAINZ_CONTACT")
        log.info("app.started", environment=settings.environment.value, version=settings.version)
        try:
            yield
        finally:
            if local_search is not None:
                local_search.close()
            await musicbrainz.aclose()
            await app.state.engine.dispose()
            log.info("app.stopped")

    app = FastAPI(
        title="MoodMusic AI API",
        version=settings.version,
        lifespan=lifespan,
        docs_url=f"{API_PREFIX}/docs" if settings.docs_enabled else None,
        openapi_url=f"{API_PREFIX}/openapi.json" if settings.docs_enabled else None,
        redoc_url=None,
    )
    app.state.settings = settings

    register_exception_handlers(app)
    app.add_middleware(RequestContextMiddleware, max_body_bytes=settings.max_body_bytes)
    app.include_router(ops_router, prefix=API_PREFIX)
    app.include_router(songs_router, prefix=API_PREFIX)
    return app
