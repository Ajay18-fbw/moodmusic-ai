"""Finds a song's videos on YouTube. The browser plays them in YouTube's own player.

One lookup is one search, of which Google allows 100 a day, and one cheap request for details.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

import httpx
from pydantic import SecretStr

from moodmusic_api.providers.base import ProviderError

API_URL = "https://www.googleapis.com/youtube/v3"
MAX_VIDEOS = 5
_MUSIC_CATEGORY = "10"
_TIMEOUT = httpx.Timeout(10.0, connect=4.0)
_CONNECT_ATTEMPTS = 2
_QUOTA_REASONS = {"quotaExceeded", "dailyLimitExceeded", "rateLimitExceeded"}
_VIDEO_ID_RE = re.compile(r"[A-Za-z0-9_-]{6,20}")
_DURATION_RE = re.compile(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?")


class QuotaUsedUpError(ProviderError):
    """No more searches until the quota resets at midnight Pacific time."""


@dataclass(frozen=True, slots=True)
class Video:
    video_id: str
    title: str
    channel: str
    duration_ms: int | None


class YouTubeClient:
    def __init__(self, client: httpx.AsyncClient, api_key: SecretStr) -> None:
        self._client = client
        self._api_key = api_key

    async def find_videos(self, query: str) -> tuple[Video, ...]:
        """Music videos that may be embedded, in YouTube's order."""
        found = await self._get(
            "search",
            {
                "part": "snippet",
                "type": "video",
                "q": query,
                "maxResults": MAX_VIDEOS,
                "videoCategoryId": _MUSIC_CATEGORY,
                "videoEmbeddable": "true",
                "videoSyndicated": "true",
            },
        )
        ids = [
            video_id
            for item in found
            if _VIDEO_ID_RE.fullmatch(video_id := str(_dig(item, "id", "videoId") or ""))
        ]
        if not ids:
            return ()
        # Search results have no length, and escape their titles as HTML. The details have neither
        # problem.
        details = await self._get(
            "videos", {"part": "snippet,contentDetails,status", "id": ",".join(ids)}
        )
        videos = {video.video_id: video for item in details if (video := _to_video(item))}
        return tuple(videos[video_id] for video_id in ids if video_id in videos)

    async def _get(self, path: str, params: Mapping[str, str | int]) -> list[Any]:
        response = await self._send(path, params)
        try:
            payload = response.json()
        except ValueError:
            payload = None
        if response.status_code != httpx.codes.OK:
            errors = _dig(payload, "error", "errors")
            reasons = [_dig(item, "reason") for item in errors] if isinstance(errors, list) else []
            message = f"YouTube answered HTTP {response.status_code} ({reasons})"
            is_quota = response.status_code == httpx.codes.TOO_MANY_REQUESTS or any(
                reason in _QUOTA_REASONS for reason in reasons
            )
            raise QuotaUsedUpError(message) if is_quota else ProviderError(message)
        items = _dig(payload, "items")
        if not isinstance(items, list):
            raise ProviderError("YouTube sent a response we could not read")
        return items

    async def _send(self, path: str, params: Mapping[str, str | int]) -> httpx.Response:
        for attempt in range(1, _CONNECT_ATTEMPTS + 1):
            try:
                return await self._client.get(
                    f"{API_URL}/{path}",
                    params=params,
                    # A header, so the key cannot end up in a logged address.
                    headers={"X-Goog-Api-Key": self._api_key.get_secret_value()},
                    timeout=_TIMEOUT,
                )
            except httpx.HTTPError as error:
                # Without a connection nothing was sent, so trying again cannot cost a second search.
                never_sent = isinstance(error, httpx.ConnectError | httpx.ConnectTimeout)
                if not never_sent or attempt == _CONNECT_ATTEMPTS:
                    message = f"YouTube request failed: {type(error).__name__}"
                    raise ProviderError(message) from None
        raise AssertionError("unreachable")


def _to_video(item: Any) -> Video | None:
    video_id, title = _dig(item, "id"), _dig(item, "snippet", "title")
    if not isinstance(video_id, str) or not isinstance(title, str):
        return None
    if _dig(item, "status", "embeddable") is not True:
        return None
    return Video(
        video_id=video_id,
        title=title,
        channel=str(_dig(item, "snippet", "channelTitle") or ""),
        duration_ms=_milliseconds(_dig(item, "contentDetails", "duration")),
    )


def _milliseconds(iso_duration: Any) -> int | None:
    match = _DURATION_RE.fullmatch(iso_duration) if isinstance(iso_duration, str) else None
    if match is None:
        return None
    days, hours, minutes, seconds = (int(part or 0) for part in match.groups())
    length = timedelta(days=days, hours=hours, minutes=minutes, seconds=seconds)
    return int(length.total_seconds() * 1000) or None  # live streams have no length


def _dig(value: Any, *keys: str) -> Any:
    for key in keys:
        if not isinstance(value, dict):
            return None
        value = value.get(key)
    return value
