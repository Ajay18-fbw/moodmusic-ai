"""Resolve a track to a stream, just in time. Stream URLs stay in memory, for minutes at most."""

from __future__ import annotations

import asyncio
import time
from collections import OrderedDict
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

from moodmusic_api.core.errors import NotFoundError
from moodmusic_api.core.logging import get_logger
from moodmusic_api.modules.catalog.queries import CatalogQueries, TrackRow
from moodmusic_api.providers.base import PlayableStream, PlaybackProvider, ProviderError
from moodmusic_api.providers.resilience import CircuitBreaker

# Jamendo does not say how long a stream URL lives. The player asks again if one stops working.
STREAM_REUSED_FOR_S = 10 * 60.0
MAX_REMEMBERED = 500

log = get_logger(__name__)


class UnavailableReason(StrEnum):
    SOURCE_REMOVED = "source_removed"  # this track is gone; another one may play
    PROVIDER_DOWN = "provider_down"  # no track from this provider plays right now
    NOT_CONFIGURED = "not_configured"


@dataclass(frozen=True, slots=True)
class Playback:
    track: TrackRow
    result: PlayableStream | UnavailableReason


class PlaybackService:
    def __init__(
        self,
        catalog: CatalogQueries,
        providers: Mapping[str, PlaybackProvider],
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._catalog = catalog
        self._providers = providers
        self._clock = clock
        self._streams: OrderedDict[tuple[str, str], tuple[float, PlayableStream]] = OrderedDict()
        self._running: dict[tuple[str, str], asyncio.Task[PlayableStream | None]] = {}
        self._breakers = {name: CircuitBreaker(clock=clock) for name in providers}

    async def resolve(self, track_id: UUID, *, refresh: bool = False) -> Playback:
        """`refresh` skips the remembered URL, for a player whose copy stopped working."""
        track = await self._catalog.track(track_id)
        if track is None:
            raise NotFoundError("There is no track with this ID.")
        if not track.playable:
            return Playback(track, UnavailableReason.SOURCE_REMOVED)
        provider = self._providers.get(track.provider)
        if provider is None:
            return Playback(track, UnavailableReason.NOT_CONFIGURED)

        key = (track.provider, track.external_ref)
        if not refresh and (remembered := self._remembered(key)) is not None:
            return Playback(track, remembered)

        breaker = self._breakers[track.provider]
        if breaker.seconds_until_closed():
            return Playback(track, UnavailableReason.PROVIDER_DOWN)
        try:
            stream = await self._ask_once(key, provider)
        except ProviderError as error:
            breaker.record_failure()
            log.warning("playback.provider_failed", provider=track.provider, reason=str(error))
            return Playback(track, UnavailableReason.PROVIDER_DOWN)
        breaker.record_success()
        if stream is None:
            # The provider answered and no longer offers it, so stop listing it. The next import
            # brings it back if that changes.
            await self._catalog.mark_source_unavailable(*key)
            return Playback(track, UnavailableReason.SOURCE_REMOVED)
        self._remember(key, stream)
        return Playback(track, stream)

    async def _ask_once(
        self, key: tuple[str, str], provider: PlaybackProvider
    ) -> PlayableStream | None:
        """Listeners who want the same track at the same time share one slow request."""
        task = self._running.get(key)
        if task is None:
            task = asyncio.create_task(provider.resolve(key[1]))
            self._running[key] = task
            task.add_done_callback(lambda _: self._running.pop(key, None))
        # Shielded: one listener giving up must not cancel the request for the others.
        return await asyncio.shield(task)

    def _remembered(self, key: tuple[str, str]) -> PlayableStream | None:
        entry = self._streams.get(key)
        if entry is None or entry[0] <= self._clock():
            self._streams.pop(key, None)
            return None
        return entry[1]

    def _remember(self, key: tuple[str, str], stream: PlayableStream) -> None:
        self._streams.pop(key, None)
        self._streams[key] = (self._clock() + STREAM_REUSED_FOR_S, stream)
        while len(self._streams) > MAX_REMEMBERED:
            self._streams.popitem(last=False)
