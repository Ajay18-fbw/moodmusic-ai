"""Jamendo catalogue metadata through the official v3.0 API (DATA_SOURCES.md section 3).

Metadata only: this adapter never requests audio. The client ID is a query parameter in every
request, so request URLs are never logged or put in error messages.
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping, Sequence
from datetime import date
from typing import Any
from urllib.parse import urlsplit

import httpx
from pydantic import SecretStr

from moodmusic_api.providers.base import ProviderError, ProviderTrack

API_URL = "https://api.jamendo.com/v3.0/tracks/"
MAX_PAGE_SIZE = 200
# Jamendo has been seen to take over a minute to answer.
TIMEOUT = httpx.Timeout(180.0, connect=15.0)
MAX_ATTEMPTS = 3
RETRY_WAITS_S = (5.0, 30.0)
PAUSE_BETWEEN_PAGES_S = 1.0

_CODE_SUCCESS = 0
_CODE_RATE_LIMITED = 6
_SOURCE_PAGE_HOSTS = ("jamendo.com", "jamen.do")
_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]+")
_MAX_DURATION_S = 24 * 60 * 60


class _RetryableError(ProviderError):
    pass


class JamendoCatalogProvider:
    name = "jamendo"
    display_name = "Jamendo"
    # Jamendo's terms do not mention audio analysis. This stays False until they agree in writing.
    analysis_permitted = False

    def __init__(
        self,
        client: httpx.AsyncClient,
        client_id: SecretStr,
        *,
        page_size: int = MAX_PAGE_SIZE,
        order: str = "popularity_total",
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        if not 1 <= page_size <= MAX_PAGE_SIZE:
            raise ValueError(f"page_size must be 1..{MAX_PAGE_SIZE}")
        self._client = client
        self._client_id = client_id
        self._page_size = page_size
        self._order = order
        self._sleep = sleep
        # httpx logs full request URLs at INFO, and ours carry the client ID.
        logging.getLogger("httpx").setLevel(logging.WARNING)

    async def iter_pages(self, *, max_tracks: int) -> AsyncIterator[Sequence[ProviderTrack]]:
        offset = 0
        while offset < max_tracks:
            if offset:
                await self._sleep(PAUSE_BETWEEN_PAGES_S)
            limit = min(self._page_size, max_tracks - offset)
            page = await self._fetch(
                {
                    "limit": limit,
                    "offset": offset,
                    "order": self._order,
                    # Without this, Jamendo leaves out singles.
                    "type": "single albumtrack",
                }
            )
            if page:
                yield page
            if len(page) < limit:
                return
            offset += limit

    async def get_track(self, external_id: str) -> ProviderTrack | None:
        page = await self._fetch({"id": external_id, "type": "single albumtrack"})
        return page[0] if page else None

    async def _fetch(self, params: Mapping[str, str | int]) -> list[ProviderTrack]:
        for wait in RETRY_WAITS_S[: MAX_ATTEMPTS - 1]:
            try:
                return await self._fetch_once(params)
            except _RetryableError:
                await self._sleep(wait)
        return await self._fetch_once(params)

    async def _fetch_once(self, params: Mapping[str, str | int]) -> list[ProviderTrack]:
        query = {
            **params,
            "client_id": self._client_id.get_secret_value(),
            "format": "json",
            "include": "musicinfo",
        }
        try:
            response = await self._client.get(API_URL, params=query, timeout=TIMEOUT)
        except httpx.HTTPError as error:
            # `from None`: the original error holds the request, and with it the client ID.
            raise _RetryableError(f"Jamendo request failed: {type(error).__name__}") from None

        status = response.status_code
        if status == httpx.codes.TOO_MANY_REQUESTS or status >= 500:
            raise _RetryableError(f"Jamendo answered HTTP {status}")
        if status != httpx.codes.OK:
            raise ProviderError(f"Jamendo answered HTTP {status}")
        try:
            payload = response.json()
            headers = payload["headers"]
            code = headers["code"]
            results = payload["results"] if code == _CODE_SUCCESS else []
        except (ValueError, KeyError, TypeError):
            raise ProviderError("Jamendo sent a response we could not read") from None
        if code == _CODE_RATE_LIMITED:
            raise _RetryableError("Jamendo rate limit reached (code 6)")
        if code != _CODE_SUCCESS:
            message = str(headers.get("error_message") or "").replace(
                self._client_id.get_secret_value(), "[REDACTED]"
            )
            raise ProviderError(f"Jamendo error {code}: {message}")
        if not isinstance(results, list):
            raise ProviderError("Jamendo sent a response we could not read")
        return [parse_track(item) for item in results]


def parse_track(raw: object) -> ProviderTrack:
    """Translate one API record. Bad values become None; the import rules decide what to reject."""
    item: Mapping[str, Any] = raw if isinstance(raw, Mapping) else {}
    info = item.get("musicinfo")
    tags = info.get("tags") if isinstance(info, Mapping) else None
    tags = tags if isinstance(tags, Mapping) else {}
    download = item.get("audiodownload_allowed")
    return ProviderTrack(
        external_id=_numeric_id(item.get("id")),
        title=_text(item.get("name")),
        artist_external_id=_numeric_id(item.get("artist_id")),
        artist_name=_text(item.get("artist_name")),
        album_external_id=_numeric_id(item.get("album_id")),
        album_title=_text(item.get("album_name")),
        album_image_url=_web_url(item.get("album_image")),
        duration_ms=_duration_ms(item.get("duration")),
        release_date=_date(item.get("releasedate")),
        license_url=_text(item.get("license_ccurl")),
        source_page_url=_source_page(item.get("shareurl")) or _source_page(item.get("shorturl")),
        source_kind="stream",
        has_audio=_web_url(item.get("audio")) is not None,
        download_allowed=download if isinstance(download, bool) else None,
        genres=_text_list(tags.get("genres")),
        instruments=_text_list(tags.get("instruments")),
        other_tags=_text_list(tags.get("vartags")),
    )


def _text(value: object) -> str | None:
    # Control characters include NUL, which PostgreSQL text cannot store.
    return _CONTROL_CHARS.sub(" ", value).strip() or None if isinstance(value, str) else None


def _text_list(value: object) -> tuple[str, ...]:
    if not isinstance(value, list):
        return ()
    return tuple(text for text in map(_text, value) if text)


def _numeric_id(value: object) -> str | None:
    text = str(value) if isinstance(value, int | str) else ""
    return text if re.fullmatch(r"[1-9][0-9]{0,17}", text) else None


def _duration_ms(value: object) -> int | None:
    try:
        seconds = int(value) if isinstance(value, int | str) else 0
    except ValueError:
        return None
    return seconds * 1000 if 0 < seconds <= _MAX_DURATION_S else None


def _date(value: object) -> date | None:
    try:
        return date.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:  # includes "0000-00-00"
        return None


def _host(url: str) -> str | None:
    try:
        parts = urlsplit(url)
        host = parts.hostname
    except ValueError:
        return None
    return host if parts.scheme in {"http", "https"} else None


def _web_url(value: object) -> str | None:
    text = _text(value)
    return text if text and _host(text) else None


def _source_page(value: object) -> str | None:
    """The link back must lead to Jamendo (API terms section 4.1)."""
    url = _web_url(value)
    host = _host(url) if url else None
    if host is None:
        return None
    return url if any(host == h or host.endswith(f".{h}") for h in _SOURCE_PAGE_HOSTS) else None
