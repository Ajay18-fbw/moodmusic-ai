"""Resolves a Jamendo track to the stream URL the browser plays (API terms: stream, never store)."""

from __future__ import annotations

from collections.abc import Mapping
from urllib.parse import urlsplit

import httpx
from pydantic import SecretStr

from moodmusic_api.providers.base import PlayableStream, ProviderError
from moodmusic_api.providers.jamendo.api import JamendoApi

# A listener is waiting. One-track requests took 0.5 to 1.3 s when measured (2026-12-23).
TIMEOUT = httpx.Timeout(20.0, connect=10.0)


class JamendoPlaybackProvider:
    name = "jamendo"

    def __init__(self, client: httpx.AsyncClient, client_id: SecretStr) -> None:
        self._api = JamendoApi(client, client_id)

    async def resolve(self, external_ref: str) -> PlayableStream | None:
        # mp32 is Jamendo's name for variable-bitrate MP3, which every browser plays.
        records = await self._api.get_tracks(
            {"id": external_ref, "audioformat": "mp32"}, limits=TIMEOUT
        )
        if not records:
            return None
        url = records[0].get("audio") if isinstance(records[0], Mapping) else None
        if not url:
            return None
        if not _is_jamendo_https(url):
            raise ProviderError("Jamendo sent a stream address we do not trust")
        return PlayableStream(url=url, mime="audio/mpeg")


def _is_jamendo_https(url: object) -> bool:
    try:
        parts = urlsplit(url) if isinstance(url, str) else None
        host = parts.hostname if parts else None
    except ValueError:
        return False
    return bool(parts and parts.scheme == "https" and host and host.endswith(".jamendo.com"))
