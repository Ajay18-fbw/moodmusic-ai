import json
from pathlib import Path

import httpx
import pytest

from moodmusic_ml.spikes import song_listens
from moodmusic_ml.spikes.song_index import read_listens
from moodmusic_ml.spikes.song_listens import ListenBrainz, collect


def mbid(number: int) -> str:
    return f"{number:08x}-0000-4000-8000-000000000000"


STAR, SMALL, UNHEARD = mbid(1), mbid(2), mbid(3)
HIT, HIT_AGAIN, DUET, SMALL_SONG, UNHEARD_SONG = (mbid(n) for n in range(10, 15))
LISTENS = {STAR: 1000, SMALL: 5, HIT: 7, HIT_AGAIN: 900, DUET: 30, SMALL_SONG: 5}


class FakeListenBrainz:
    def __init__(self) -> None:
        self.asked: list[str] = []
        self.failures: list[httpx.Response | Exception] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if self.failures:
            failure = self.failures.pop()
            if isinstance(failure, Exception):
                raise failure
            return failure
        kind = request.url.path.rsplit("/", 1)[1]
        wanted = json.loads(request.content)[f"{kind}_mbids"]
        self.asked += wanted
        return httpx.Response(
            200,
            json=[{f"{kind}_mbid": m, "total_listen_count": LISTENS.get(m)} for m in wanted],
        )


@pytest.fixture
def files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path, Path]:
    monkeypatch.setattr(song_listens, "BATCH", 2)
    canonical, redirects = tmp_path / "canonical.csv", tmp_path / "redirects.csv"
    canonical.write_text(
        "recording_mbid,artist_mbids\n"
        f'{HIT},{STAR}\n{DUET},"{{{SMALL},{STAR}}}"\n{SMALL_SONG},{SMALL}\n{UNHEARD_SONG},{UNHEARD}\n',
        encoding="utf-8",
    )
    redirects.write_text(
        f"recording_mbid,canonical_recording_mbid\n{HIT_AGAIN},{HIT}\n{mbid(99)},{UNHEARD_SONG}\n",
        encoding="utf-8",
    )
    return canonical, redirects, tmp_path / "listens.csv"


def test_collects_played_artists_and_adds_up_recordings(files: tuple[Path, Path, Path]) -> None:
    server = FakeListenBrainz()
    source = ListenBrainz(transport=httpx.MockTransport(server), sleep=lambda _: None)
    report = collect(*files, source=source, progress=lambda _: None)
    assert dict(read_listens(files[2])) == {HIT: 907, DUET: 30, SMALL_SONG: 5}
    assert (report.artists, report.songs_asked, report.songs_with_listens) == (3, 3, 3)
    assert UNHEARD_SONG not in server.asked

    server.asked.clear()
    collect(*files, source=source, progress=lambda _: None)
    assert server.asked == []  # everything was stored


def test_stops_at_the_song_limit(files: tuple[Path, Path, Path]) -> None:
    source = ListenBrainz(transport=httpx.MockTransport(FakeListenBrainz()), sleep=lambda _: None)
    report = collect(*files, source=source, max_songs=2, progress=lambda _: None)
    # The small artist has 5 listens for 2 songs, so the song that was not asked for gets 2.
    assert dict(read_listens(files[2])) == {HIT: 907, DUET: 30, SMALL_SONG: 2}
    assert (report.least_played_artist, report.songs_estimated) == (1000, 1)


def test_estimates_follow_the_number_of_recordings(files: tuple[Path, Path, Path]) -> None:
    source = ListenBrainz(transport=httpx.MockTransport(FakeListenBrainz()), sleep=lambda _: None)
    collect(*files, source=source, max_songs=0, progress=lambda _: None)
    # 1000 listens over three recordings: two of the hit, one of the duet.
    assert dict(read_listens(files[2])) == {HIT: 667, DUET: 333, SMALL_SONG: 2}


def test_waits_and_tries_again() -> None:
    server, slept = FakeListenBrainz(), []
    server.failures = [
        httpx.Response(429, headers={"X-RateLimit-Reset-In": "9"}),
        httpx.ConnectError("wrong certificate"),
        httpx.Response(503),
    ]
    source = ListenBrainz(transport=httpx.MockTransport(server), sleep=slept.append)
    assert source.counts("artist", [STAR, UNHEARD]) == {STAR: 1000, UNHEARD: 0}
    assert 9 in slept

    server.failures = [httpx.ConnectError("wrong certificate") for _ in range(20)]
    assert source.counts("artist", [STAR]) == {STAR: 1000}

    server.failures = [httpx.Response(503) for _ in range(50)]
    with pytest.raises(RuntimeError, match="HTTP 503"):
        source.counts("artist", [STAR])
