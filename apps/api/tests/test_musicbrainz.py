"""MusicBrainz adapter: queries, parsing, pacing and failure handling.

Responses are synthetic, shaped like the documented web service JSON. No test uses the network.
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import Callable
from typing import Any
from uuid import UUID

import httpx
import pytest
from hypothesis import given
from hypothesis import strategies as st

from moodmusic_api.providers.musicbrainz import MusicBrainzClient
from moodmusic_api.providers.musicbrainz.parsing import (
    UnexpectedResponseError,
    build_search_query,
    parse_recording,
    parse_search,
)
from moodmusic_api.providers.resilience import CircuitBreaker, QueueFullError, RequestPacer
from moodmusic_api.providers.songs import ProviderUnavailableError, UnavailableReason

SONG = "11111111-1111-4111-8111-111111111111"
ARTIST = "22222222-2222-4222-8222-222222222222"


class FakeTime:
    def __init__(self) -> None:
        self.now = 100.0

    def clock(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.now += seconds


def release(
    title: str, date: str, *, number: int, kind: str = "Album", **overrides: Any
) -> dict[str, Any]:
    group = {
        "id": f"33333333-3333-4333-8333-{number:012d}",
        "title": title,
        "primary-type": kind,
        "secondary-types": overrides.pop("secondary", []),
    }
    return {
        "id": f"44444444-4444-4444-8444-{number:012d}",
        "title": title,
        "status": "Official",
        "date": date,
        "release-group": group,
    } | overrides


def recording(**overrides: Any) -> dict[str, Any]:
    return {
        "id": SONG,
        "title": "Example Song",
        "length": 261000,
        "artist-credit": [{"name": "Example Singer", "artist": {"id": ARTIST, "name": "E. S."}}],
        "first-release-date": "2013-04-08",
        "releases": [release("Example Album", "2013", number=1)],
    } | overrides


# ------------------------------------------------------------------ query building
def test_query_requires_every_word_in_title_or_artist() -> None:
    assert build_search_query("Hi Arijit") == (
        '(recording:"hi" OR alias:"hi" OR artist:"hi") AND '
        '(recording:"arijit" OR alias:"arijit" OR artist:"arijit") AND NOT video:true'
    )


def test_query_quotes_every_word_and_drops_bare_punctuation() -> None:
    query = build_search_query('AC/DC & x") OR artist:* तुम')
    for word in ('"ac/dc"', '"x\\")"', '"or"', '"artist:*"', '"तुम"'):
        assert f"recording:{word} OR" in query
    assert "&" not in query


@given(st.text(max_size=60))
def test_query_text_cannot_leave_its_quotes(text: str) -> None:
    try:
        query = build_search_query(text)
    except ValueError:
        assert not any(char.isalnum() for char in text.lower())
        return
    outside = re.sub(r'"(?:[^"\\]|\\.)*"', "W", query, flags=re.DOTALL)
    clause = r"\(recording:W OR alias:W OR artist:W\)"
    assert re.fullmatch(rf"{clause}( AND {clause})* AND NOT video:true", outside)


# ------------------------------------------------------------------ parsing
def test_recording_facts() -> None:
    song = parse_recording(recording(disambiguation="live"))
    assert (song.title, song.artist_credit, song.disambiguation) == (
        "Example Song",
        "Example Singer",
        "live",
    )
    assert song.artists[0].name == "E. S."
    assert song.album is not None
    assert song.album.title == "Example Album"
    assert (song.first_release_date, song.duration_ms) == ("2013-04-08", 261000)


def test_missing_or_malformed_optional_values_become_unknown() -> None:
    bare = recording(length=None, releases=[], **{"first-release-date": ""})
    song = parse_recording(bare)
    assert (song.album, song.first_release_date, song.duration_ms) == (None, None, None)
    assert parse_recording(recording(**{"first-release-date": "20??"})).first_release_date is None


def test_joined_artist_credit() -> None:
    credit = [
        {"name": "A", "joinphrase": " feat. ", "artist": {"id": ARTIST, "name": "A"}},
        {"name": "B", "artist": {"id": SONG, "name": "B"}},
    ]
    assert parse_recording(recording(**{"artist-credit": credit})).artist_credit == "A feat. B"


def test_album_is_the_earliest_official_album_and_never_a_collection() -> None:
    releases = [
        release("Greatest Hits", "2001", number=1, secondary=["Compilation"]),
        release("Bootleg", "2002", number=2, status="Bootleg"),
        release("The Single", "2003", number=3, kind="Single"),
        release("Undated", "", number=4),
        release("Reissue", "2010", number=5),
        release("Film Soundtrack", "2005-06", number=6, secondary=["Soundtrack"]),
    ]
    album = parse_recording(recording(releases=releases)).album
    assert album is not None
    assert album.title == "Film Soundtrack"
    assert parse_recording(recording(releases=releases[:3])).album is None


def test_search_collapses_copies_keeps_versions_and_skips_malformed_entries() -> None:
    other = "55555555-5555-4555-8555-555555555555"
    live = "66666666-6666-4666-8666-666666666666"
    songs = parse_search(
        {
            "recordings": [
                recording(**{"first-release-date": "2019"}),
                {"id": "not-a-recording"},
                recording(id=live, disambiguation="live"),
                recording(id=other, title="EXAMPLE song", **{"first-release-date": "2013"}),
            ]
        }
    )
    assert [str(song.mbid) for song in songs] == [other, live]


def test_a_copy_on_an_album_beats_a_stray_entry_with_an_earlier_year() -> None:
    other = "55555555-5555-4555-8555-555555555555"
    stray = recording(id=other, releases=[], **{"first-release-date": "1978"})
    (song,) = parse_search({"recordings": [stray, recording()]})
    assert str(song.mbid) == SONG


def test_unexpected_shapes_are_rejected() -> None:
    with pytest.raises(UnexpectedResponseError):
        parse_search({"error": "nope"})
    with pytest.raises(UnexpectedResponseError):
        parse_recording(recording(title=" "))


# ------------------------------------------------------------------ pacing and breaker
def test_pacer_spaces_concurrent_callers_and_refuses_long_waits() -> None:
    async def run() -> None:
        time = FakeTime()
        waits: list[float] = []

        async def record(seconds: float) -> None:
            waits.append(seconds)

        pacer = RequestPacer(1.1, clock=time.clock, sleep=record)
        await asyncio.gather(*(pacer.wait_turn(max_wait=5) for _ in range(4)))
        assert waits == pytest.approx([1.1, 2.2, 3.3])
        with pytest.raises(QueueFullError) as caught:
            await pacer.wait_turn(max_wait=2)
        assert caught.value.retry_after == 5
        await pacer.wait_turn(max_wait=5)  # the refused caller took no slot
        assert waits[-1] == pytest.approx(4.4)

    asyncio.run(run())


def test_breaker_opens_after_repeated_failures_and_closes_again() -> None:
    time = FakeTime()
    breaker = CircuitBreaker(threshold=2, window=60, cooldown=30, clock=time.clock)
    breaker.record_failure()
    time.now += 61
    breaker.record_failure()  # too far apart
    assert breaker.seconds_until_closed() == 0
    breaker.record_failure()
    assert breaker.seconds_until_closed() == 30
    time.now += 30
    assert breaker.seconds_until_closed() == 0


# ------------------------------------------------------------------ client
def call(
    handler: Callable[[httpx.Request], httpx.Response],
    action: Callable[[MusicBrainzClient], Any],
    *,
    time: FakeTime | None = None,
    contact: str | None = "https://example.org/contact",
) -> Any:
    time = time or FakeTime()

    async def run() -> Any:
        client = MusicBrainzClient(
            contact=contact,
            app_version="0.1.0",
            min_interval_seconds=1.1,
            transport=httpx.MockTransport(handler),
            clock=time.clock,
            sleep=time.sleep,
        )
        try:
            return await action(client)
        finally:
            await client.aclose()

    return asyncio.run(run())


def test_requests_carry_the_configured_contact_and_expected_parameters() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        body = {"recordings": [recording()]} if "query" in request.url.params else recording()
        return httpx.Response(200, json=body)

    async def both(client: MusicBrainzClient) -> None:
        assert (await client.search_songs("example")).complete
        assert await client.get_song(UUID(SONG)) is not None

    call(handler, both)
    search, lookup = seen
    assert search.headers["user-agent"] == "MoodMusicAI/0.1.0 ( https://example.org/contact )"
    assert search.url.host == "musicbrainz.org"
    assert search.url.path == "/ws/2/recording"
    assert search.url.params["query"].startswith('(recording:"example"')
    assert lookup.url.path == f"/ws/2/recording/{SONG}"
    assert lookup.url.query == b"inc=artist-credits+releases+release-groups"


def test_a_refused_request_is_retried_after_backing_off() -> None:
    time = FakeTime()
    times: list[float] = []

    def handler(_: httpx.Request) -> httpx.Response:
        times.append(time.now)
        if len(times) == 1:
            return httpx.Response(503, headers={"Retry-After": "3"})
        return httpx.Response(200, json=recording())

    assert call(handler, lambda c: c.get_song(UUID(SONG)), time=time) is not None
    assert times[1] - times[0] == pytest.approx(3)


@pytest.mark.parametrize("failure", ["refused", "timeout", "html", "redirect", "shape"])
def test_failures_become_unavailable(failure: str) -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if failure == "refused":
            return httpx.Response(503)
        if failure == "timeout":
            raise httpx.ReadTimeout("slow", request=request)
        if failure == "html":
            return httpx.Response(200, text="<html>")
        if failure == "redirect":
            return httpx.Response(302, headers={"Location": "https://elsewhere.example/"})
        return httpx.Response(200, json=["unexpected"])

    with pytest.raises(ProviderUnavailableError) as caught:
        call(handler, lambda c: c.get_song(UUID(SONG)))
    assert caught.value.reason is UnavailableReason.UNAVAILABLE
    assert calls == (3 if failure in {"refused", "timeout"} else 1)


def test_repeated_failures_stop_requests_for_a_while() -> None:
    calls = 0

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(400)

    async def hammer(client: MusicBrainzClient) -> None:
        for _ in range(8):
            with pytest.raises(ProviderUnavailableError):
                await client.get_song(UUID(SONG))

    call(handler, hammer)
    assert calls == 5


def test_a_full_queue_says_busy() -> None:
    async def crowd(client: MusicBrainzClient) -> list[Any]:
        return await asyncio.gather(
            *(client.get_song(UUID(SONG)) for _ in range(12)), return_exceptions=True
        )

    class Frozen(FakeTime):
        async def sleep(self, seconds: float) -> None:
            return None

    results = call(lambda _: httpx.Response(200, json=recording()), crowd, time=Frozen())
    refused = [r for r in results if isinstance(r, ProviderUnavailableError)]
    assert len(refused) == 4  # 8 slots fit into the 8 second budget
    assert {r.reason for r in refused} == {UnavailableReason.BUSY}


def test_unknown_song_is_none_and_no_contact_means_no_request() -> None:
    assert call(lambda _: httpx.Response(404), lambda c: c.get_song(UUID(SONG))) is None

    def forbidden(_: httpx.Request) -> httpx.Response:
        raise AssertionError("a request was sent without a contact")

    with pytest.raises(ProviderUnavailableError) as caught:
        call(forbidden, lambda c: c.get_song(UUID(SONG)), contact=None)
    assert caught.value.reason is UnavailableReason.NOT_CONFIGURED
