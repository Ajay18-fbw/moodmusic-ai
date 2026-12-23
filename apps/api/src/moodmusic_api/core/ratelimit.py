"""In-process rate limits (API_SPECIFICATION.md section 6). One API instance only."""

from __future__ import annotations

import math
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass

from moodmusic_api.core.errors import RateLimitedError

_SWEEP_ABOVE = 10_000


@dataclass(frozen=True, slots=True)
class Limit:
    name: str
    max_calls: int
    window_seconds: float


class RateLimiter:
    """Sliding window: at most `max_calls` per key in any `window_seconds`."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._calls: dict[tuple[str, str], deque[float]] = {}  # when each call stops counting

    def check(self, limit: Limit, key: str) -> None:
        """Count one call, or raise. A refused call does not count."""
        now = self._clock()
        if len(self._calls) > _SWEEP_ABOVE:
            self._calls = {k: ends for k, ends in self._calls.items() if ends[-1] > now}
        ends = self._calls.setdefault((limit.name, key), deque())
        while ends and ends[0] <= now:
            ends.popleft()
        if len(ends) >= limit.max_calls:
            raise RateLimitedError(retry_after=math.ceil(ends[0] - now))
        ends.append(now + limit.window_seconds)


class FailureBackoff:
    """Growing waits after repeated failures on one key. Never a lockout: the wait is capped."""

    def __init__(
        self,
        *,
        free_failures: int = 5,
        max_wait_seconds: float = 60,
        forget_after_seconds: float = 3600,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._free = free_failures
        self._max_wait = max_wait_seconds
        self._forget_after = forget_after_seconds
        self._clock = clock
        self._failures: dict[str, tuple[int, float]] = {}  # count, time of the last one

    def check(self, key: str) -> None:
        count, last = self._failures.get(key, (0, 0.0))
        if count < self._free:
            return
        wait = min(2.0 ** min(count - self._free, 30), self._max_wait)
        remaining = last + wait - self._clock()
        if remaining > 0:
            raise RateLimitedError(retry_after=math.ceil(remaining))

    def failed(self, key: str) -> None:
        now = self._clock()
        if len(self._failures) > _SWEEP_ABOVE:
            self._failures = {
                k: entry
                for k, entry in self._failures.items()
                if now - entry[1] < self._forget_after
            }
        count, last = self._failures.get(key, (0, now))
        self._failures[key] = (1 if now - last >= self._forget_after else count + 1, now)

    def succeeded(self, key: str) -> None:
        self._failures.pop(key, None)
