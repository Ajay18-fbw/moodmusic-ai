"""Application factory.

Run locally:  uv run uvicorn moodmusic_api.main:create_app --factory --reload
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI

from moodmusic_api.core.access_tokens import AccessTokens, Pseudonyms
from moodmusic_api.core.config import Settings, get_settings
from moodmusic_api.core.db import create_engine
from moodmusic_api.core.encryption import FieldCipher
from moodmusic_api.core.errors import register_exception_handlers
from moodmusic_api.core.logging import configure_logging, get_logger
from moodmusic_api.core.middleware import RequestContextMiddleware
from moodmusic_api.core.ratelimit import FailureBackoff, RateLimiter
from moodmusic_api.modules.catalog.queries import CatalogQueries
from moodmusic_api.modules.catalog.router import router as catalog_router
from moodmusic_api.modules.feedback.items import ItemDirectory
from moodmusic_api.modules.feedback.likes import LikesService
from moodmusic_api.modules.feedback.router import router as feedback_router
from moodmusic_api.modules.feedback.service import SongMoodService
from moodmusic_api.modules.identity.consents import ConsentService
from moodmusic_api.modules.identity.passwords import Passwords
from moodmusic_api.modules.identity.router import auth_router, me_router
from moodmusic_api.modules.identity.service import IdentityService
from moodmusic_api.modules.library.router import router as library_router
from moodmusic_api.modules.library.service import LibraryService
from moodmusic_api.modules.mood.router import router as mood_router
from moodmusic_api.modules.mood.service import MoodService
from moodmusic_api.modules.ops.router import router as ops_router
from moodmusic_api.modules.playback.history import HistoryService
from moodmusic_api.modules.playback.history_router import router as history_router
from moodmusic_api.modules.playback.router import router as playback_router
from moodmusic_api.modules.playback.service import PlaybackService
from moodmusic_api.modules.privacy.audit import AuditLog
from moodmusic_api.modules.privacy.router import router as privacy_router
from moodmusic_api.modules.privacy.service import PrivacyService
from moodmusic_api.modules.privacy.withdrawal import CheckinWithdrawal
from moodmusic_api.modules.songs.repository import SongRepository
from moodmusic_api.modules.songs.router import router as songs_router
from moodmusic_api.modules.songs.service import SongService
from moodmusic_api.modules.songs.videos import VideoService
from moodmusic_api.providers.base import PlaybackProvider
from moodmusic_api.providers.jamendo import JamendoPlaybackProvider
from moodmusic_api.providers.musicbrainz import MusicBrainzClient
from moodmusic_api.providers.song_index import LocalSongSearch
from moodmusic_api.providers.youtube import YouTubeClient

API_PREFIX = "/api/v1"


def create_app(
    settings: Settings | None = None,
    *,
    musicbrainz_transport: httpx.AsyncBaseTransport | None = None,
    jamendo_transport: httpx.AsyncBaseTransport | None = None,
    youtube_transport: httpx.AsyncBaseTransport | None = None,
    passwords: Passwords | None = None,
) -> FastAPI:
    """Build the app. Tests replace the networks and use cheaper password hashing."""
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
        song_repository = SongRepository(app.state.engine)
        app.state.songs = SongService(
            repository=song_repository, search=local_search or musicbrainz, lookup=musicbrainz
        )
        youtube_client = httpx.AsyncClient(transport=youtube_transport)
        if settings.youtube_api_key is None:
            log.warning("youtube.not_configured", missing="MM_YOUTUBE_API_KEY")
        app.state.videos = VideoService(
            repository=song_repository,
            songs=app.state.songs,
            youtube=YouTubeClient(youtube_client, settings.youtube_api_key)
            if settings.youtube_api_key
            else None,
        )
        limiter = RateLimiter()
        app.state.song_moods = SongMoodService(
            engine=app.state.engine, songs=app.state.songs, limiter=limiter
        )
        pseudonyms = Pseudonyms.from_settings(settings)
        audit = AuditLog(pseudonyms)
        app.state.identity = IdentityService(
            engine=app.state.engine,
            passwords=passwords or Passwords(),
            access_tokens=app.state.access_tokens,
            audit=audit,
            limiter=limiter,
            backoff=FailureBackoff(),
        )
        app.state.consents = ConsentService(
            engine=app.state.engine,
            audit=audit,
            withdrawal=CheckinWithdrawal(pseudonyms),
            limiter=limiter,
        )
        if settings.notes_key is None:
            log.warning("notes.not_configured", missing="MM_NOTES_KEY")
        app.state.mood = MoodService(
            engine=app.state.engine,
            consents=app.state.consents,
            cipher=FieldCipher.from_settings(settings),
            limiter=limiter,
        )
        app.state.catalog = CatalogQueries(app.state.engine)
        app.state.history = HistoryService(
            engine=app.state.engine,
            catalog=app.state.catalog,
            songs=app.state.songs,
            limiter=limiter,
        )
        items = ItemDirectory(catalog=app.state.catalog, songs=app.state.songs)
        app.state.likes = LikesService(engine=app.state.engine, items=items, limiter=limiter)
        app.state.library = LibraryService(
            engine=app.state.engine, items=items, likes=app.state.likes, limiter=limiter
        )
        app.state.privacy = PrivacyService(
            engine=app.state.engine,
            identity=app.state.identity,
            consents=app.state.consents,
            ratings=app.state.song_moods,
            plays=app.state.history,
            library=app.state.library,
            checkins=app.state.mood,
            audit=audit,
            pseudonyms=pseudonyms,
            limiter=limiter,
        )
        jamendo_client = httpx.AsyncClient(
            transport=jamendo_transport, headers={"User-Agent": f"moodmusic/{settings.version}"}
        )
        playback_providers: dict[str, PlaybackProvider] = {}
        if settings.jamendo_client_id is None:
            log.warning("jamendo.not_configured", missing="MM_JAMENDO_CLIENT_ID")
        else:
            playback_providers["jamendo"] = JamendoPlaybackProvider(
                jamendo_client, settings.jamendo_client_id
            )
        app.state.playback = PlaybackService(app.state.catalog, playback_providers)
        if settings.musicbrainz_contact is None:
            log.warning("musicbrainz.not_configured", missing="MM_MUSICBRAINZ_CONTACT")
        log.info("app.started", environment=settings.environment.value, version=settings.version)
        purging = asyncio.create_task(app.state.privacy.keep_purging())
        try:
            yield
        finally:
            purging.cancel()
            await asyncio.gather(purging, return_exceptions=True)
            if local_search is not None:
                local_search.close()
            await musicbrainz.aclose()
            await jamendo_client.aclose()
            await youtube_client.aclose()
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
    app.state.access_tokens = AccessTokens.from_settings(settings)

    register_exception_handlers(app)
    app.add_middleware(RequestContextMiddleware, max_body_bytes=settings.max_body_bytes)
    app.include_router(ops_router, prefix=API_PREFIX)
    for router in (
        auth_router,
        me_router,
        privacy_router,
        songs_router,
        feedback_router,
        catalog_router,
        playback_router,
        history_router,
        mood_router,
        library_router,
    ):
        app.include_router(router, prefix=API_PREFIX)
    return app
