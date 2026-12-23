import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from moodmusic_ml.spikes import song_listens
from moodmusic_ml.spikes.song_index import read_listens
from moodmusic_ml.spikes.song_listens import ListenBrainz, ListensReport, collect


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


def run(
    files: tuple[Path, Path, Path], server: FakeListenBrainz, **options: Any
) -> ListensReport | None:
    source = ListenBrainz(transport=httpx.MockTransport(server), sleep=lambda _: None)
    return collect(*files, source=source, progress=lambda _: None, **options)


def test_collects_played_artists_and_adds_up_recordings(files: tuple[Path, Path, Path]) -> None:
    server = FakeListenBrainz()
    assert run(files, server, min_listens=1) == ListensReport(
        artists=3, songs_asked=3, songs_with_listens=3, songs_estimated=0
    )
    assert dict(read_listens(files[2])) == {HIT: 907, DUET: 30, SMALL_SONG: 5}
    assert UNHEARD_SONG not in server.asked

    server.asked.clear()
    run(files, server, min_listens=1)
    assert server.asked == []  # everything was stored


def test_other_songs_get_an_estimate(files: tuple[Path, Path, Path]) -> None:
    server = FakeListenBrainz()
    report = run(files, server, min_listens=1000)
    # The small artist has 5 listens for 2 songs.
    assert dict(read_listens(files[2])) == {HIT: 907, DUET: 30, SMALL_SONG: 2}
    assert report is not None
    assert report.songs_estimated == 1
    assert SMALL_SONG not in server.asked


def test_only_the_most_recorded_songs_of_a_large_catalogue(files: tuple[Path, Path, Path]) -> None:
    server = FakeListenBrainz()
    run(files, server, min_listens=1000, cap=1)
    assert {HIT, HIT_AGAIN} <= set(server.asked)
    assert DUET not in server.asked
    # 1000 listens over three recordings: two of the hit, one of the duet.
    assert dict(read_listens(files[2])) == {HIT: 907, DUET: 333, SMALL_SONG: 2}


def test_dry_run_asks_for_no_songs(files: tuple[Path, Path, Path]) -> None:
    server = FakeListenBrainz()
    assert run(files, server, dry_run=True) is None
    assert set(server.asked) == {STAR, SMALL, UNHEARD}
    assert not files[2].exists()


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
