"""Request pacing and circuit breaking for remote providers.

State is per process, like the other MVP rate limits (API_SPECIFICATION.md section 6): the
API runs as a single instance until these move to a shared store.
"""

from __future__ import annotations

import asyncio
import math
import time
from collections import deque
from collections.abc import Awaitable, Callable

Clock = Callable[[], float]
Sleep = Callable[[float], Awaitable[None]]


class QueueFullError(Exception):
    """The next free slot is further away than the caller can wait."""

    def __init__(self, wait_seconds: float) -> None:
        super().__init__("no free slot in time")
        self.retry_after = max(1, math.ceil(wait_seconds))


class RequestPacer:
    """Hands out request slots at least `min_interval` seconds apart, first come first served."""

    def __init__(
        self, min_interval: float, *, clock: Clock = time.monotonic, sleep: Sleep = asyncio.sleep
    ) -> None:
        self._min_interval = min_interval
        self._clock = clock
        self._sleep = sleep
        self._next_slot = clock()

    async def wait_turn(self, max_wait: float) -> None:
        # There is no await between reading and reserving the slot, so callers cannot share one.
        now = self._clock()
        slot = max(now, self._next_slot)
        if slot - now > max_wait:
            raise QueueFullError(slot - now)
        self._next_slot = slot + self._min_interval
        if slot > now:
            await self._sleep(slot - now)

    def push_back(self, seconds: float) -> None:
        """Give no new slot for `seconds`, for every caller (the provider asked us to slow down)."""
        self._next_slot = max(self._next_slot, self._clock() + seconds)


class CircuitBreaker:
    """Stops calling a failing provider: `threshold` failures in `window` open it for `cooldown`."""

    def __init__(
        self,
        *,
        threshold: int = 5,
        window: float = 60.0,
        cooldown: float = 30.0,
        clock: Clock = time.monotonic,
    ) -> None:
        self._threshold = threshold
        self._window = window
        self._cooldown = cooldown
        self._clock = clock
        self._failures: deque[float] = deque(maxlen=threshold)
        self._open_until = 0.0

    def seconds_until_closed(self) -> int:
        """0 when calls are allowed."""
        return max(0, math.ceil(self._open_until - self._clock()))

    def record_success(self) -> None:
        self._failures.clear()

    def record_failure(self) -> None:
        now = self._clock()
        self._failures.append(now)
        if len(self._failures) == self._threshold and now - self._failures[0] <= self._window:
            self._open_until = now + self._cooldown
