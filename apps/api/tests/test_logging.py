"""The log-scrubbing guarantee (SECURITY_AND_PRIVACY.md section 10)."""

from __future__ import annotations

import json

import pytest
from hypothesis import given
from hypothesis import strategies as st

from moodmusic_api.core.logging import (
    EMAIL_PLACEHOLDER,
    REDACTED,
    SENSITIVE_KEYS,
    configure_logging,
    get_logger,
    scrub_text,
    scrub_value,
)

JWT = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjMifQ.c2lnbmF0dXJlLXZhbHVl"


def test_sensitive_keys_are_redacted_at_any_depth() -> None:
    payload = {
        "route": "/api/v1/mood-checkins",
        "body": {"valence": 0.4242, "note": "a private note"},
        "items": [{"refresh_token": "abc"}, {"track_id": "t1"}],
        "X-Refresh-Token": "abc",
    }
    scrubbed = scrub_value(payload)
    assert scrubbed["route"] == "/api/v1/mood-checkins"
    assert scrubbed["body"] == REDACTED
    assert scrubbed["items"] == [{"refresh_token": REDACTED}, {"track_id": "t1"}]
    assert scrubbed["X-Refresh-Token"] == REDACTED


@pytest.mark.parametrize(
    ("raw", "must_not_contain"),
    [
        ("contact sam.example+tag@example.co.uk please", "sam.example+tag@example.co.uk"),
        ("Authorization: Bearer abc.def-ghi", "abc.def-ghi"),
        (f"token was {JWT}", JWT),
        ("postgresql+asyncpg://moodmusic:s3cret@db:5432/app", "s3cret"),
    ],
)
def test_sensitive_patterns_in_text_are_removed(raw: str, must_not_contain: str) -> None:
    assert must_not_contain not in scrub_text(raw)


def test_email_is_replaced_with_placeholder() -> None:
    assert scrub_text("from a@b.io") == f"from {EMAIL_PLACEHOLDER}"


@given(
    key=st.sampled_from(sorted(SENSITIVE_KEYS)),
    value=st.one_of(st.text(min_size=1), st.floats(allow_nan=False), st.integers()),
)
def test_any_sensitive_key_is_always_redacted(key: str, value: object) -> None:
    assert scrub_value({"outer": {key: value}}) == {"outer": {key: REDACTED}}
    assert scrub_value({key.upper(): value}) == {key.upper(): REDACTED}


def test_rendered_log_lines_never_contain_sensitive_values(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging(level="INFO", json=True)
    log = get_logger("test")

    log.info(
        "checkin.saved for sam@example.com",
        email="sam@example.com",
        payload={"valence": 0.4242, "arousal": -0.1717, "note": "my-private-note"},
        headers={"authorization": f"Bearer {JWT}"},
        track_id="track-123",
    )

    output = capsys.readouterr().out
    line = json.loads(output.strip().splitlines()[-1])
    for secret in ("sam@example.com", "0.4242", "-0.1717", "my-private-note", JWT):
        assert secret not in output
    assert line["track_id"] == "track-123"  # non-sensitive context survives
    assert line["level"] == "info"
    assert "ts" in line
