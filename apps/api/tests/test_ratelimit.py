from __future__ import annotations

import pytest

from moodmusic_api.core.errors import RateLimitedError
from moodmusic_api.core.ratelimit import FailureBackoff, Limit, RateLimiter


class Clock:
    now = 0.0

    def __call__(self) -> float:
        return self.now


def retry_after(error: pytest.ExceptionInfo[RateLimitedError]) -> str:
    assert error.value.headers is not None
    return error.value.headers["Retry-After"]


def test_window_slides_and_keys_are_separate() -> None:
    clock = Clock()
    limiter, limit = RateLimiter(clock), Limit("x", 2, 60)
    limiter.check(limit, "a")
    clock.now = 30
    limiter.check(limit, "a")
    with pytest.raises(RateLimitedError) as error:
        limiter.check(limit, "a")
    assert retry_after(error) == "30"
    limiter.check(limit, "b")
    clock.now = 60
    limiter.check(limit, "a")


def test_backoff_doubles_to_a_cap_and_resets_on_success() -> None:
    clock = Clock()
    backoff = FailureBackoff(free_failures=2, max_wait_seconds=4, clock=clock)
    waits = []
    for _ in range(6):
        backoff.failed("a")
        try:
            backoff.check("a")
            waits.append("0")
        except RateLimitedError as error:
            waits.append((error.headers or {})["Retry-After"])
    assert waits == ["0", "1", "2", "4", "4", "4"]
    clock.now += 4
    backoff.check("a")
    backoff.failed("a")
    backoff.succeeded("a")
    backoff.check("a")
