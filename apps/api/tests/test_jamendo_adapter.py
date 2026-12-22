"""Jamendo adapter against synthetic responses. Nothing here contacts Jamendo."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from datetime import date
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from moodmusic_api.core.logging import scrub_text
from moodmusic_api.providers.base import ProviderError, ProviderTrack
from moodmusic_api.providers.jamendo import JamendoCatalogProvider
from moodmusic_api.providers.jamendo.adapter import parse_track

CLIENT_ID = "test-client-id-0001"
Handler = Callable[[httpx.Request], httpx.Response]


def raw_track(track_id: int = 101, **overrides: Any) -> dict[str, Any]:
    return {
        "id": str(track_id),
        "name": "Night Drive",
        "duration": 214,
        "artist_id": "11",
        "artist_name": "Example Artist",
        "album_id": "21",
        "album_name": "Example Album",
        "album_image": "https://usercontent.jamendo.com/?type=album&id=21",
        "releasedate": "2020-05-01",
        "license_ccurl": "http://creativecommons.org/licenses/by-nc-sa/3.0/",
        "shareurl": f"https://www.jamendo.com/track/{track_id}",
        "shorturl": f"https://jamen.do/t/{track_id}",
        "audio": f"https://prod-1.storage.jamendo.com/?trackid={track_id}&client_id={CLIENT_ID}",
        "audiodownload_allowed": True,
        "musicinfo": {
            "tags": {"genres": ["electronic"], "instruments": ["synthesizer"], "vartags": ["calm"]}
        },
        **overrides,
    }


def ok(*tracks: Any) -> httpx.Response:
    return httpx.Response(200, json={"headers": {"code": 0}, "results": list(tracks)})


def failure(code: int, message: str = "") -> httpx.Response:
    headers = {"status": "failed", "code": code, "error_message": message}
    return httpx.Response(200, json={"headers": headers, "results": []})


def fetch_all(
    handler: Handler, *, max_tracks: int = 10, page_size: int = 2
) -> tuple[list[ProviderTrack], list[float]]:
    waits: list[float] = []

    async def sleep(seconds: float) -> None:
        waits.append(seconds)

    async def run() -> list[ProviderTrack]:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            provider = JamendoCatalogProvider(
                client, SecretStr(CLIENT_ID), page_size=page_size, sleep=sleep
            )
            return [t async for page in provider.iter_pages(max_tracks=max_tracks) for t in page]

    return asyncio.run(run()), waits


def test_parses_a_complete_record() -> None:
    track = parse_track(raw_track())
    assert track == ProviderTrack(
        external_id="101",
        title="Night Drive",
        artist_external_id="11",
        artist_name="Example Artist",
        album_external_id="21",
        album_title="Example Album",
        album_image_url="https://usercontent.jamendo.com/?type=album&id=21",
        duration_ms=214_000,
        release_date=date(2020, 5, 1),
        license_url="http://creativecommons.org/licenses/by-nc-sa/3.0/",
        source_page_url="https://www.jamendo.com/track/101",
        source_kind="stream",
        has_audio=True,
        download_allowed=True,
        genres=("electronic",),
        instruments=("synthesizer",),
        other_tags=("calm",),
    )
    assert CLIENT_ID not in repr(track)


@pytest.mark.parametrize(
    ("field", "value", "attribute"),
    [
        ("id", "12; DROP", "external_id"),
        ("id", None, "external_id"),
        ("name", " \x00 ", "title"),
        ("artist_name", "", "artist_name"),
        ("album_id", "", "album_external_id"),
        ("duration", "soon", "duration_ms"),
        ("duration", 0, "duration_ms"),
        ("releasedate", "0000-00-00", "release_date"),
        ("audiodownload_allowed", "yes", "download_allowed"),
    ],
)
def test_bad_values_become_none(field: str, value: Any, attribute: str) -> None:
    assert getattr(parse_track(raw_track(**{field: value})), attribute) is None


@pytest.mark.parametrize("raw", [None, "text", [], {}, {"musicinfo": {"tags": []}}])
def test_malformed_records_do_not_raise(raw: object) -> None:
    track = parse_track(raw)
    assert track.external_id is None
    assert track.has_audio is False


def test_source_page_must_be_a_jamendo_link() -> None:
    def page(**urls: Any) -> str | None:
        return parse_track(raw_track(**urls)).source_page_url

    assert page(shareurl="javascript:alert(1)") == "https://jamen.do/t/101"
    assert page(shareurl="https://evil.example/?jamendo.com", shorturl=None) is None
    assert page(shareurl="https://notjamendo.com/track/1", shorturl="") is None


def test_pages_until_the_limit() -> None:
    seen: list[httpx.QueryParams] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.params)
        start, count = int(request.url.params["offset"]), int(request.url.params["limit"])
        return ok(*(raw_track(i + 1) for i in range(start, start + count)))

    tracks, waits = fetch_all(handler, max_tracks=3)
    assert [t.external_id for t in tracks] == ["1", "2", "3"]
    assert [(p["offset"], p["limit"]) for p in seen] == [("0", "2"), ("2", "1")]
    assert waits == [1.0]
    assert seen[0]["type"] == "single albumtrack"


def test_stops_at_a_short_page() -> None:
    tracks, _ = fetch_all(lambda _: ok(raw_track()))
    assert len(tracks) == 1


def test_get_track() -> None:
    async def run(handler: Handler) -> ProviderTrack | None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await JamendoCatalogProvider(client, SecretStr(CLIENT_ID)).get_track("101")

    found = asyncio.run(run(lambda _: ok(raw_track())))
    assert found is not None
    assert found.external_id == "101"
    assert asyncio.run(run(lambda _: ok())) is None


@pytest.mark.parametrize(
    "first", [httpx.Response(503), httpx.Response(429), failure(6), httpx.ReadTimeout("slow")]
)
def test_temporary_failures_are_retried(first: httpx.Response | Exception) -> None:
    calls = 0

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls > 1:
            return ok(raw_track())
        if isinstance(first, Exception):
            raise first
        return first

    tracks, waits = fetch_all(handler)
    assert len(tracks) == 1
    assert waits == [5.0]


def test_gives_up_after_three_attempts() -> None:
    calls = 0

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(503)

    with pytest.raises(ProviderError, match="HTTP 503"):
        fetch_all(handler)
    assert calls == 3


@pytest.mark.parametrize(
    "response",
    [
        failure(5, f"client_id {CLIENT_ID} is unknown"),
        httpx.Response(403),
        httpx.Response(200, text="<html>"),
        httpx.Response(200, json=[]),
        httpx.Response(200, json={"headers": {"code": 0}, "results": "x"}),
    ],
)
def test_permanent_failures_are_not_retried(response: httpx.Response) -> None:
    calls = 0

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return response

    with pytest.raises(ProviderError) as caught:
        fetch_all(handler)
    assert calls == 1
    assert CLIENT_ID not in str(caught.value)


def test_the_client_id_is_never_logged(caplog: pytest.LogCaptureFixture) -> None:
    logging.getLogger("httpx").setLevel(logging.NOTSET)
    with caplog.at_level(logging.INFO):
        fetch_all(lambda _: ok(raw_track()))
    assert CLIENT_ID not in caplog.text
    assert CLIENT_ID not in scrub_text(f"GET https://api.jamendo.com/?client_id={CLIENT_ID}&x=1")
