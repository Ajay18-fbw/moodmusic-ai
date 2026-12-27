"""`/songs/{mbid}/videos`, from HTTP down to PostgreSQL, with MusicBrainz and YouTube replaced."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from moodmusic_api.core.config import Environment, Settings
from moodmusic_api.core.db import MIGRATIONS_DIR
from moodmusic_api.main import create_app
from moodmusic_api.providers.youtube import _milliseconds

SONG = "11111111-1111-4111-8111-111111111111"
RECORDING = {
    "id": SONG,
    "title": "Example Song",
    "length": 261000,
    "artist-credit": [
        {
            "name": "Example Singer",
            "artist": {"id": "22222222-2222-4222-8222-222222222222", "name": "Example Singer"},
        }
    ],
}
pytestmark = pytest.mark.db

KEY = "test-youtube-key-0001"


def video(video_id: str, title: str, duration: str = "PT4M21S", **status: Any) -> dict[str, Any]:
    return {
        "id": video_id,
        "snippet": {"title": title, "channelTitle": "Example Label"},
        "contentDetails": {"duration": duration},
        "status": {"embeddable": True} | status,
    }


class FakeYouTube:
    def __init__(self) -> None:
        self.videos = [
            video("cover_0001", "Someone sings a tune"),
            video("long_00001", "Example Song (1 hour loop)", "PT1H"),
            video("official01", "Example Singer - Example Song | Official"),
            video("blocked001", "Example Song", embeddable=False),
        ]
        self.failure: httpx.Response | None = None
        self.errors: list[Exception] = []  # raised first, one for each request
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.errors:
            raise self.errors.pop(0)
        if self.failure is not None:
            return self.failure
        if request.url.path.endswith("/search"):
            found = [{"id": {"videoId": v["id"]}, "snippet": {}} for v in self.videos]
            return httpx.Response(200, json={"items": found})
        wanted = request.url.params["id"].split(",")
        # YouTube does not promise an order here.
        found = [v for v in reversed(self.videos) if v["id"] in wanted]
        return httpx.Response(200, json={"items": found})

    @property
    def searches(self) -> int:
        return sum(request.url.path.endswith("/search") for request in self.requests)


def execute(url: str, sql: str) -> list[Any]:
    async def run() -> list[Any]:
        engine = create_async_engine(url)
        async with engine.begin() as conn:
            result = await conn.execute(text(sql))
            rows = list(result.all()) if result.returns_rows else []
        await engine.dispose()
        return rows

    return asyncio.run(run())


@pytest.fixture
def database(test_database_url: str) -> Iterator[str]:
    config = Config(str(MIGRATIONS_DIR.parent / "alembic.ini"))
    config.set_main_option("script_location", str(MIGRATIONS_DIR))
    config.attributes["database_url"] = test_database_url
    config.attributes["skip_logging_config"] = True
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    yield test_database_url
    command.downgrade(config, "base")


@pytest.fixture
def youtube() -> FakeYouTube:
    return FakeYouTube()


def make_client(url: str, youtube: FakeYouTube, key: str | None = KEY) -> TestClient:
    settings = Settings(
        database_url=SecretStr(url),
        environment=Environment.TEST,
        dev_open_catalogue=True,
        musicbrainz_contact="https://example.org/contact",
        youtube_api_key=SecretStr(key) if key else None,
        _env_file=None,
    )
    app = create_app(
        settings,
        musicbrainz_transport=httpx.MockTransport(lambda _: httpx.Response(200, json=RECORDING)),
        youtube_transport=httpx.MockTransport(youtube),
    )
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def client(database: str, youtube: FakeYouTube) -> Iterator[TestClient]:
    with make_client(database, youtube) as test_client:
        yield test_client


def videos(client: TestClient) -> Any:
    response = client.get(f"/api/v1/songs/{SONG}/videos")
    assert response.status_code == 200, response.text
    return response.json()


def google_error(status: int, reason: str) -> httpx.Response:
    return httpx.Response(status, json={"error": {"errors": [{"reason": reason}]}})


def test_likeliest_video_comes_first_and_one_search_is_enough(
    client: TestClient, youtube: FakeYouTube
) -> None:
    body = videos(client)
    assert body["kind"] == "videos"
    # The matching title and length first; a video that may not be embedded is left out.
    assert [v["video_id"] for v in body["items"]] == ["official01", "long_00001", "cover_0001"]
    assert body["items"][0] == {
        "video_id": "official01",
        "title": "Example Singer - Example Song | Official",
        "channel": "Example Label",
        "duration_ms": 261_000,
    }
    search = youtube.requests[0]
    assert search.url.params["q"] == "Example Singer Example Song"
    assert search.url.params["videoEmbeddable"] == "true"

    assert videos(client) == body
    assert youtube.searches == 1


def test_the_key_is_sent_in_a_header_and_never_in_the_address(
    client: TestClient, youtube: FakeYouTube
) -> None:
    videos(client)
    for request in youtube.requests:
        assert request.headers["x-goog-api-key"] == KEY
        assert KEY not in str(request.url)


def test_stored_videos_are_searched_again_and_deleted_before_30_days(
    client: TestClient, youtube: FakeYouTube, database: str
) -> None:
    videos(client)
    execute(database, "UPDATE catalog.song_videos SET retrieved_at = now() - interval '29 days'")
    youtube.failure = google_error(500, "backendError")
    assert videos(client) == {"kind": "unavailable", "reason": "provider_down"}
    assert execute(database, "SELECT * FROM catalog.song_videos") == []


def test_no_result_is_remembered_for_a_day(
    client: TestClient, youtube: FakeYouTube, database: str
) -> None:
    youtube.videos = []
    for _ in range(2):
        assert videos(client) == {"kind": "unavailable", "reason": "not_found"}
    assert youtube.searches == 1
    execute(database, "UPDATE catalog.song_videos SET retrieved_at = now() - interval '25 hours'")
    videos(client)
    assert youtube.searches == 2


@pytest.mark.parametrize(
    ("failure", "reason"),
    [
        (google_error(403, "quotaExceeded"), "quota_used_up"),
        (google_error(429, "rateLimitExceeded"), "quota_used_up"),
        (google_error(400, "badRequest"), "provider_down"),
        (httpx.Response(200, text="<html>"), "provider_down"),
        (httpx.Response(200, content=json.dumps(["?"])), "provider_down"),
    ],
)
def test_failures_are_told_apart_and_not_stored(
    client: TestClient, youtube: FakeYouTube, failure: httpx.Response, reason: str
) -> None:
    youtube.failure = failure
    assert videos(client) == {"kind": "unavailable", "reason": reason}
    youtube.failure = None
    assert videos(client)["kind"] == "videos"


@pytest.mark.parametrize("error", [httpx.ConnectTimeout("slow"), httpx.ConnectError("refused")])
def test_a_failed_connection_is_tried_once_more(
    client: TestClient, youtube: FakeYouTube, database: str, error: Exception
) -> None:
    youtube.errors = [error]
    assert videos(client)["kind"] == "videos"

    execute(database, "TRUNCATE catalog.song_videos")
    youtube.requests.clear()
    youtube.errors = [error, error]
    assert videos(client) == {"kind": "unavailable", "reason": "provider_down"}
    assert len(youtube.requests) == 2


def test_a_search_that_may_have_been_counted_is_not_repeated(
    client: TestClient, youtube: FakeYouTube
) -> None:
    youtube.errors = [httpx.ReadTimeout("slow")]
    assert videos(client) == {"kind": "unavailable", "reason": "provider_down"}
    assert len(youtube.requests) == 1


def test_without_a_key_nothing_is_sent(database: str, youtube: FakeYouTube) -> None:
    with make_client(database, youtube, key=None) as client:
        assert videos(client) == {"kind": "unavailable", "reason": "not_configured"}
    assert youtube.requests == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [("PT4M21S", 261_000), ("PT1H", 3_600_000), ("P1DT1S", 86_401_000), ("P0D", None), (7, None)],
)
def test_video_lengths(text: Any, expected: int | None) -> None:
    assert _milliseconds(text) == expected
