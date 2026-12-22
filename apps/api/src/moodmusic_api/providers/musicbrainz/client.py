"""HTTP client for the MusicBrainz web service.

One instance is shared by the whole app, so all requests go through one pacer. MusicBrainz
answers 503 when it wants fewer requests; every caller then waits, and after a few failed
attempts the caller gets ProviderUnavailableError instead of a long hang.
"""

from __future__ import annotations

import asyncio
import time
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import httpx

from moodmusic_api.core.logging import get_logger
from moodmusic_api.providers.musicbrainz.parsing import (
    UnexpectedResponseError,
    build_search_query,
    has_all_releases,
    parse_recording,
    parse_search,
)
from moodmusic_api.providers.resilience import (
    CircuitBreaker,
    Clock,
    QueueFullError,
    RequestPacer,
    Sleep,
)
from moodmusic_api.providers.songs import (
    ProviderUnavailableError,
    SongLookupResult,
    SongSearchResult,
    UnavailableReason,
)

BASE_URL = "https://musicbrainz.org/ws/2/"
SEARCH_PAGE_SIZE = 50
MAX_ATTEMPTS = 3
TOTAL_BUDGET_SECONDS = 8.0  # queueing, attempts and back-off together
REQUEST_TIMEOUT_SECONDS = 5.0
BACKOFF_SECONDS = 1.5  # doubles after each refused attempt
MAX_PUSH_BACK_SECONDS = 60.0
DEFAULT_RETRY_AFTER_SECONDS = 30
_RETRYABLE_STATUS = {429, 500, 502, 503, 504}

log = get_logger(__name__)


class MusicBrainzClient:
    """Implements SongSearchProvider and SongLookupProvider."""

    search_name = "musicbrainz_api"
    cache_searches = True

    def __init__(
        self,
        *,
        contact: str | None,
        app_version: str,
        min_interval_seconds: float,
        transport: httpx.AsyncBaseTransport | None = None,
        clock: Clock = time.monotonic,
        sleep: Sleep = asyncio.sleep,
    ) -> None:
        self._configured = contact is not None
        self._clock = clock
        self._pacer = RequestPacer(min_interval_seconds, clock=clock, sleep=sleep)
        self._breaker = CircuitBreaker(clock=clock)
        self._http = httpx.AsyncClient(
            base_url=BASE_URL,
            headers={
                "User-Agent": f"MoodMusicAI/{app_version} ( {contact} )",
                "Accept": "application/json",
            },
            follow_redirects=False,  # only musicbrainz.org is allow-listed
            transport=transport,
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    async def search_songs(self, terms: str) -> SongSearchResult:
        params = {"query": build_search_query(terms), "limit": str(SEARCH_PAGE_SIZE)}
        payload = await self._get_json("recording", params)
        try:
            songs = parse_search(payload)
        except UnexpectedResponseError as exc:
            raise self._unexpected("search") from exc
        return SongSearchResult(songs=songs, retrieved_at=datetime.now(UTC), complete=True)

    async def get_song(self, mbid: UUID) -> SongLookupResult | None:
        params = {"inc": "artist-credits+releases+release-groups"}
        payload = await self._get_json(f"recording/{mbid}", params)
        if payload is None:
            return None
        try:
            song = parse_recording(payload)
        except UnexpectedResponseError as exc:
            raise self._unexpected("lookup") from exc
        return SongLookupResult(
            song=song,
            retrieved_at=datetime.now(UTC),
            album_uncertain=not has_all_releases(payload),
        )

    async def _get_json(self, path: str, params: dict[str, str]) -> Any:
        """The decoded body, or None for 404."""
        if not self._configured:
            raise ProviderUnavailableError(UnavailableReason.NOT_CONFIGURED)
        if cooldown := self._breaker.seconds_until_closed():
            raise ProviderUnavailableError(UnavailableReason.UNAVAILABLE, retry_after=cooldown)

        deadline = self._clock() + TOTAL_BUDGET_SECONDS
        # "+" separates values in `inc`, so it must not be percent-encoded there.
        url = httpx.URL(path, params=params) if "query" in params else f"{path}?inc={params['inc']}"
        for attempt in range(MAX_ATTEMPTS):
            try:
                await self._pacer.wait_turn(max_wait=deadline - self._clock())
            except QueueFullError as exc:
                if attempt == 0:
                    raise ProviderUnavailableError(
                        UnavailableReason.BUSY, retry_after=exc.retry_after
                    ) from None
                break  # the provider already refused us in this call

            back_off = BACKOFF_SECONDS * 2**attempt
            try:
                remaining = max(1.0, deadline - self._clock())
                response = await self._http.get(
                    url, timeout=min(REQUEST_TIMEOUT_SECONDS, remaining)
                )
            except httpx.RequestError as exc:
                log.warning("musicbrainz.request_failed", error_type=type(exc).__name__)
                self._pacer.push_back(back_off)
                continue
            if response.status_code == 404:
                self._breaker.record_success()
                return None
            if response.status_code == 200:
                try:
                    payload = response.json()
                except ValueError:
                    log.warning("musicbrainz.invalid_json")
                    break
                self._breaker.record_success()
                return payload
            log.warning("musicbrainz.refused", status=response.status_code)
            if response.status_code not in _RETRYABLE_STATUS:
                break
            self._pacer.push_back(min(max(back_off, _retry_after(response)), MAX_PUSH_BACK_SECONDS))

        self._breaker.record_failure()
        raise ProviderUnavailableError(
            UnavailableReason.UNAVAILABLE, retry_after=DEFAULT_RETRY_AFTER_SECONDS
        )

    @staticmethod
    def _unexpected(operation: str) -> ProviderUnavailableError:
        log.error("musicbrainz.unexpected_response", operation=operation)
        return ProviderUnavailableError(
            UnavailableReason.UNAVAILABLE, retry_after=DEFAULT_RETRY_AFTER_SECONDS
        )


def _retry_after(response: httpx.Response) -> float:
    value = response.headers.get("retry-after", "")
    return float(value) if value.isascii() and value.isdigit() else 0.0
