from pathlib import Path
from typing import Any

import httpx
import pytest

from moodmusic_ml.spikes import coverage
from moodmusic_ml.spikes.coverage import PoliteClient, Song, facts, matches, read_songs

SONG = Song("Hindi", "Tum Hi Ho", "Arijit Singh", 2013)


def _recording(title: str, artist: str, *, aliases: tuple[str, ...] = ()) -> dict[str, Any]:
    known = {"name": artist, "aliases": [{"name": a} for a in aliases]}
    return {"id": title, "title": title, "artist-credit": [{"name": artist, "artist": known}]}


@pytest.mark.parametrize(
    ("song", "recording", "expected"),
    [
        (SONG, _recording("Tum Hi Ho", "Arijit Singh"), True),
        (SONG, _recording("Tum Hi Ho (From “Aashiqui 2”)", "ARIJIT SINGH"), True),
        (SONG, _recording("Tum Hi Ho Bandhu", "Neeraj Shridhar"), False),
        (SONG, _recording("Hum Tum Hi Ho", "Arijit Singh"), False),
        (Song("P", "295", "Sidhu Moose Wala", 2021), _recording("295", "Sidhu Moosewala"), True),
        (
            Song("H", "Kun Faya Kun", "A.R. Rahman", 2011),
            _recording("Kun Faya Kun", "A. R. Rahman"),
            True,
        ),
        (SONG, _recording("Tum Hi Ho", "अरिजीत सिंह", aliases=("Arijit Singh",)), True),
        (Song("E", "Don't Look", "X", 2019), _recording("Don\u2019t Look", "X"), True),
    ],
)
def test_matching(song: Song, recording: dict[str, Any], expected: bool) -> None:
    assert matches(song, recording) is expected


def test_facts_use_the_earliest_year_and_do_not_invent_one() -> None:
    dated = [{"first-release-date": "2019"}, {"first-release-date": "2013-04-08", "releases": [1]}]
    assert facts(SONG, dated) == {
        "recordings": 2, "has_album": True, "year": 2013, "year_right": True,
    }  # fmt: skip
    assert facts(SONG, [{"first-release-date": ""}])["year"] is None
    assert facts(SONG, [{"first-release-date": "2017"}])["year_right"] is False


def _client(handler: Any) -> tuple[PoliteClient, list[float]]:
    waits: list[float] = []
    http = httpx.Client(transport=httpx.MockTransport(handler))
    return PoliteClient(http, sleep=waits.append, clock=lambda: 0.0), waits


def test_a_busy_server_is_retried_patiently_and_other_errors_are_not() -> None:
    answers = [
        httpx.Response(503, headers={"Retry-After": "7"}),
        httpx.Response(200, json={"a": 1}),
    ]
    client, waits = _client(lambda _: answers.pop(0))
    assert client.get("https://example.test/x", {}) == {"a": 1}
    assert waits == [7.0, pytest.approx(coverage.MIN_INTERVAL_SECONDS)]
    assert client.statuses == {"example.test 503": 1, "example.test 200": 1}

    client, _ = _client(lambda _: httpx.Response(404))
    with pytest.raises(httpx.HTTPStatusError):
        client.get("https://example.test/x", {})
    client, _ = _client(lambda _: httpx.Response(503))
    with pytest.raises(RuntimeError, match="stayed busy"):
        client.get("https://example.test/x", {})


def test_run_end_to_end_and_resume(tmp_path: Path) -> None:
    unknown = Song("Punjabi", "No Such Song", "Nobody", 2020)
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        query = request.url.params.get("query", "")
        if request.url.host == "musicbrainz.org":
            hit = {**_recording("Tum Hi Ho", "Arijit Singh"), "id": "m1", "releases": [{}]}
            hit["first-release-date"] = "2013"
            return httpx.Response(200, json={"recordings": [hit] if "Tum Hi Ho" in query else []})
        if request.url.path.endswith("/count"):
            return httpx.Response(200, json={"m1": {"count": 3}, "mbid_mapping": {}})
        if request.url.path.endswith("/low-level"):
            low = {"rhythm": {"bpm": 94.02}, "tonal": {"key_key": "C", "key_scale": "minor"}}
            return httpx.Response(200, json={"m1": {"0": low}})
        moods = {m: {"all": {m.removeprefix("mood_"): 0.251}} for m in coverage.MOODS}
        return httpx.Response(200, json={"m1": {"0": {"highlevel": moods}}})

    client, _ = _client(handler)
    cache = tmp_path / "lookups.json"
    rows = coverage.run(client, [SONG, unknown], cache, lambda _: None)
    assert rows[0]["features"] == {
        "bpm": 94.0, "key": "C minor", "happy": 0.25, "sad": 0.25, "relaxed": 0.25, "aggressive": 0.25,
    }  # fmt: skip
    assert rows[1]["route"] is None
    assert rows[1]["features"] == {}
    summary = coverage.summarise(rows)
    assert summary["All"]["found"] == 1
    assert summary["Punjabi"] == {
        "songs": 1, "found": 0, "with_album": 0, "with_year": 0, "year_right": 0,
        "with_tempo_and_key": 0, "with_mood": 0,
    }  # fmt: skip

    calls.clear()
    assert coverage.run(client, [SONG, unknown], cache, lambda _: None) == rows
    assert not any("ws/2" in path for path in calls)


def test_the_song_list_is_balanced() -> None:
    songs = read_songs(Path(__file__).parents[1] / "configs" / "coverage_songs.csv")
    languages = [s.language for s in songs]
    assert {name: languages.count(name) for name in set(languages)} == {
        "Hindi": 17, "Punjabi": 17, "English": 17,
    }  # fmt: skip
    assert len({(s.title, s.artist) for s in songs}) == len(songs)


def test_songs_a_busy_server_never_answered_are_not_counted_as_missing(tmp_path: Path) -> None:
    other = Song("Punjabi", "Lahore", "Guru Randhawa", 2017)

    def handler(request: httpx.Request) -> httpx.Response:
        if "Lahore" in request.url.params.get("query", ""):
            return httpx.Response(503)
        return httpx.Response(200, json={"recordings": [_recording("Tum Hi Ho", "Arijit Singh")]})

    client, _ = _client(handler)
    cache = tmp_path / "lookups.json"
    with pytest.raises(coverage.ServerBusyError, match="1 of 2 songs"):
        coverage.run(client, [other, SONG], cache, lambda _: None)
    assert "Tum Hi Ho" in cache.read_text(encoding="utf-8")
    assert "Lahore" not in cache.read_text(encoding="utf-8")


def test_facts_ignore_remixes_and_other_songs_when_the_song_itself_is_there() -> None:
    song = Song("English", "Happy", "Pharrell Williams", 2013)
    other = {"title": "Happy Gru", "first-release-date": "2010"}
    live = {"title": "Happy (live)", "first-release-date": "2012"}
    plain = {"title": "Happy", "first-release-date": "2013-06-18"}
    assert facts(song, [other, live, plain])["year"] == 2013
    assert facts(song, [other, live])["year"] == 2012
    assert facts(song, [other])["year"] == 2010


def test_an_artist_spelled_differently_is_found_by_title() -> None:
    song = Song("Hindi", "Kun Faya Kun", "A.R. Rahman", 2011)

    def handler(request: httpx.Request) -> httpx.Response:
        by_title = "artist:" not in request.url.params["query"]
        found = [_recording("Kun Faya Kun", "A. R. Rahman"), _recording("Kun Faya Kun", "Someone")]
        return httpx.Response(200, json={"recordings": found if by_title else []})

    client, _ = _client(handler)
    answer = coverage.look_up(client, song)
    assert answer["route"] == "title"
    assert len(answer["recordings"]) == 1
