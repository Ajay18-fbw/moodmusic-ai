"""Catalogue search, browse and playback endpoints, from HTTP to PostgreSQL, Jamendo replaced."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from typing import Any
from uuid import uuid4

import httpx
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from moodmusic_api.core.config import Environment, Settings
from moodmusic_api.core.db import MIGRATIONS_DIR
from moodmusic_api.main import create_app
from moodmusic_api.modules.catalog.queries import CatalogQueries
from moodmusic_api.modules.catalog.service import import_catalog
from moodmusic_api.modules.playback.service import PlaybackService, UnavailableReason
from moodmusic_api.providers.base import PlayableStream, ProviderError
from moodmusic_api.providers.jamendo import JamendoCatalogProvider, JamendoPlaybackProvider

CLIENT_ID = SecretStr("test-client-id-0001")
UNREACHABLE = "postgresql+asyncpg://nobody:nothing@127.0.0.1:9/none"


def raw_track(
    track_id: int, name: str, artist: tuple[int, str], **overrides: Any
) -> dict[str, Any]:
    return {
        "id": str(track_id),
        "name": name,
        "duration": 200,
        "artist_id": str(artist[0]),
        "artist_name": artist[1],
        "album_id": "21",
        "album_name": "First Album",
        "album_image": f"https://usercontent.jamendo.com?type=album&id=21&width=300&trackid={track_id}",
        "releasedate": "2020-05-01",
        "license_ccurl": "http://creativecommons.org/licenses/by-sa/2.5/",
        "shareurl": f"https://www.jamendo.com/track/{track_id}",
        "audio": f"https://prod-1.storage.jamendo.com/?trackid={track_id}&format=mp32&from=x",
        "musicinfo": {"tags": {"genres": ["rock"], "instruments": [], "vartags": ["calm"]}},
        **overrides,
    }


TRACKS = [
    raw_track(1, "Night Drive", (11, "Beyoncé Example")),
    raw_track(2, "Slow Harbour", (12, "Lumen Fields"), album_id="22", album_name="Night Songs"),
    raw_track(
        3,
        "Don't Stop",
        (12, "Lumen Fields"),
        album_id="",
        musicinfo={"tags": {"genres": ["ambient"], "instruments": ["piano"]}},
    ),
    raw_track(4, "रात का सफ़र", (13, "Example Singer"), album_id=""),
]


class FakeJamendo:
    """Answers `/tracks` for the import (paged) and for playback (by ID)."""

    def __init__(self) -> None:
        self.tracks = {str(t["id"]): t for t in TRACKS}
        self.status = 200
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.status != 200:
            return httpx.Response(self.status)
        wanted = request.url.params.get("id")
        found = [t for key, t in self.tracks.items() if wanted in (None, key)]
        return httpx.Response(200, json={"headers": {"code": 0}, "results": found})


@pytest.fixture
def jamendo() -> FakeJamendo:
    return FakeJamendo()


def load(url: str, jamendo: FakeJamendo) -> None:
    async def run() -> None:
        engine = create_async_engine(url)
        async with httpx.AsyncClient(transport=httpx.MockTransport(jamendo)) as client:
            await import_catalog(engine, JamendoCatalogProvider(client, CLIENT_ID), max_tracks=100)
        await engine.dispose()

    asyncio.run(run())


def execute(url: str, sql: str) -> None:
    async def run() -> None:
        engine = create_async_engine(url)
        async with engine.begin() as conn:
            await conn.execute(text(sql))
        await engine.dispose()

    asyncio.run(run())


@pytest.fixture
def db(test_database_url: str, jamendo: FakeJamendo) -> Iterator[str]:
    config = Config(str(MIGRATIONS_DIR.parent / "alembic.ini"))
    config.set_main_option("script_location", str(MIGRATIONS_DIR))
    config.attributes["skip_logging_config"] = True
    config.attributes["database_url"] = test_database_url
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    load(test_database_url, jamendo)
    jamendo.requests.clear()
    yield test_database_url
    command.downgrade(config, "base")


def make_client(url: str, jamendo: FakeJamendo, **overrides: Any) -> TestClient:
    values: dict[str, Any] = {
        "database_url": SecretStr(url),
        "environment": Environment.TEST,
        "dev_open_catalogue": True,
        "jamendo_client_id": CLIENT_ID,
        "db_connect_timeout_seconds": 1.0,
    }
    settings = Settings(**(values | overrides), _env_file=None)
    return TestClient(create_app(settings, jamendo_transport=httpx.MockTransport(jamendo)))


@pytest.fixture
def api(db: str, jamendo: FakeJamendo) -> Iterator[TestClient]:
    with make_client(db, jamendo) as client:
        yield client


def titles(client: TestClient, path: str) -> list[str]:
    response = client.get(f"/api/v1{path}")
    assert response.status_code == 200, response.text
    return [item["title"] for item in response.json()["items"]]


def track_id(client: TestClient, title: str) -> str:
    items = client.get("/api/v1/browse/tracks").json()["items"]
    return str(next(item["id"] for item in items if item["title"] == title))


@pytest.mark.db
@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("slow harbour", ["Slow Harbour"]),
        ("harb", ["Slow Harbour"]),
        ("nigth drive", ["Night Drive"]),  # a spelling mistake
        ("beyonce", ["Night Drive"]),  # without the accent
        ("BEYONCÉ night", ["Night Drive"]),  # artist and title together
        ("don't stop", ["Don't Stop"]),
        ("dont stop", ["Don't Stop"]),
        ("piano", ["Don't Stop"]),  # a tag
        ("ambeint piano", ["Don't Stop"]),  # a misspelt genre (PRD 10.2)
        ("ambient pianno", ["Don't Stop"]),
        ("ambient paxno", []),  # two mistakes in one word are not corrected
        ("रात", ["रात का सफ़र"]),
        ("!!!", []),
        ("' | & :* \\", []),
        ("zzzzqqqq", []),
    ],
)
def test_search(api: TestClient, query: str, expected: list[str]) -> None:
    response = api.get("/api/v1/search", params={"q": query})
    assert response.status_code == 200
    assert [item["title"] for item in response.json()["items"]] == expected


@pytest.mark.db
def test_a_title_match_ranks_above_an_album_match(api: TestClient) -> None:
    assert titles(api, "/search?q=night") == ["Night Drive", "Slow Harbour"]


@pytest.mark.db
def test_search_results_come_in_pages(api: TestClient) -> None:
    first = api.get("/api/v1/search?q=night&limit=1").json()
    second = api.get(f"/api/v1/search?q=night&limit=1&cursor={first['next_cursor']}").json()
    assert [t["title"] for t in first["items"] + second["items"]] == ["Night Drive", "Slow Harbour"]
    assert second["next_cursor"] is None


@pytest.mark.db
def test_every_listed_track_carries_licence_credit_and_source(api: TestClient) -> None:
    items = api.get("/api/v1/browse/tracks").json()["items"]
    assert len(items) == 4
    for item in items:
        credit = item["attribution"]
        assert item["playable"] is True
        assert item["artists"][0]["name"] in credit["text"]
        assert credit["provider"] == "Jamendo"
        assert credit["source_page_url"].startswith("https://www.jamendo.com/track/")
        assert credit["license"] == {
            "code": "CC-BY-SA-2.5",
            "label": "CC BY-SA 2.5",
            "url": "https://creativecommons.org/licenses/by-sa/2.5/",
        }
    assert items[0]["image_url"] == "https://usercontent.jamendo.com?type=album&id=21&width=300"


@pytest.mark.db
def test_browse_pages_and_filters(api: TestClient) -> None:
    first = api.get("/api/v1/browse/tracks?limit=3").json()
    assert [t["title"] for t in first["items"]] == ["Night Drive", "Slow Harbour", "Don't Stop"]
    second = api.get(f"/api/v1/browse/tracks?limit=3&cursor={first['next_cursor']}").json()
    assert ([t["title"] for t in second["items"]], second["next_cursor"]) == (["रात का सफ़र"], None)

    assert titles(api, "/browse/tracks?genre=ambient") == ["Don't Stop"]
    assert titles(api, "/browse/tracks?tag=calm&genre=rock&limit=1") == ["Night Drive"]
    assert titles(api, "/browse/tracks?genre=unknown") == []
    assert api.get("/api/v1/browse/genres").json()["items"] == [
        {"slug": "rock", "name": "rock", "track_count": 3},
        {"slug": "ambient", "name": "ambient", "track_count": 1},
    ]
    tags = api.get("/api/v1/browse/tags?category=instrument").json()["items"]
    assert [tag["slug"] for tag in tags] == ["piano"]


@pytest.mark.db
def test_artist_and_album_pages(api: TestClient) -> None:
    track = api.get(f"/api/v1/tracks/{track_id(api, 'Slow Harbour')}").json()
    artist, album = track["artists"][0]["id"], track["album"]["id"]
    assert api.get(f"/api/v1/artists/{artist}").json() == {"id": artist, "name": "Lumen Fields"}
    assert titles(api, f"/artists/{artist}/tracks") == ["Slow Harbour", "Don't Stop"]
    assert api.get(f"/api/v1/albums/{album}").json() == {
        "id": album,
        "title": "Night Songs",
        "artist": {"id": artist, "name": "Lumen Fields"},
        "image_url": "https://usercontent.jamendo.com?type=album&id=21&width=300",
    }
    assert titles(api, f"/albums/{album}/tracks") == ["Slow Harbour"]
    for path in ("tracks", "artists", "albums"):
        assert api.get(f"/api/v1/{path}/{uuid4()}").status_code == 404


@pytest.mark.db
def test_hidden_and_unavailable_tracks_are_not_listed(db: str, api: TestClient) -> None:
    hidden, gone = track_id(api, "Night Drive"), track_id(api, "Slow Harbour")
    execute(db, f"UPDATE catalog.tracks SET status = 'hidden' WHERE id = '{hidden}'")  # noqa: S608
    execute(
        db,
        f"UPDATE catalog.track_sources SET status = 'unavailable' WHERE track_id = '{gone}'",  # noqa: S608
    )
    assert titles(api, "/search?q=night") == []
    assert len(titles(api, "/browse/tracks")) == 2
    assert api.get(f"/api/v1/tracks/{hidden}").status_code == 404
    assert api.get(f"/api/v1/tracks/{hidden}/playback").status_code == 404
    assert api.get(f"/api/v1/tracks/{gone}").json()["playable"] is False
    assert api.get(f"/api/v1/tracks/{gone}/playback").json() == {
        "kind": "unavailable",
        "reason": "source_removed",
    }


@pytest.mark.db
def test_a_renamed_artist_is_found_on_all_their_tracks(
    db: str, api: TestClient, jamendo: FakeJamendo
) -> None:
    jamendo.tracks = {"2": {**jamendo.tracks["2"], "artist_name": "Renamed Person"}}
    load(db, jamendo)
    assert titles(api, "/search?q=renamed") == ["Slow Harbour", "Don't Stop"]
    assert titles(api, "/search?q=lumen") == []


@pytest.mark.db
def test_playback_asks_jamendo_once_then_reuses_the_address(
    api: TestClient, jamendo: FakeJamendo
) -> None:
    path = f"/api/v1/tracks/{track_id(api, 'Night Drive')}/playback"
    response = api.get(path)
    body = response.json()
    assert (body["kind"], body["mime"]) == ("stream", "audio/mpeg")
    assert body["url"] == "https://prod-1.storage.jamendo.com/?trackid=1&format=mp32&from=x"
    assert body["attribution"]["text"] == (
        '"Night Drive" by Beyoncé Example, licensed CC BY-SA 2.5, via Jamendo'
    )
    assert response.headers["cache-control"] == "no-store"
    assert api.get(path).json() == body
    assert len(jamendo.requests) == 1
    assert jamendo.requests[0].url.params["audioformat"] == "mp32"
    api.get(f"{path}?refresh=true")
    assert len(jamendo.requests) == 2


@pytest.mark.db
def test_playback_when_jamendo_drops_a_track(api: TestClient, jamendo: FakeJamendo) -> None:
    path = f"/api/v1/tracks/{track_id(api, 'Night Drive')}/playback"
    del jamendo.tracks["1"]
    assert api.get(path).json() == {"kind": "unavailable", "reason": "source_removed"}
    assert "Night Drive" not in titles(api, "/browse/tracks")


@pytest.mark.db
def test_playback_when_jamendo_is_down(api: TestClient, jamendo: FakeJamendo) -> None:
    path = f"/api/v1/tracks/{track_id(api, 'Night Drive')}/playback"
    jamendo.status = 503
    for _ in range(6):
        assert api.get(path).json() == {"kind": "unavailable", "reason": "provider_down"}
    assert len(jamendo.requests) == 5  # then the circuit breaker stops asking
    assert "Night Drive" in titles(api, "/browse/tracks")


@pytest.mark.db
def test_playback_without_a_client_id(db: str, jamendo: FakeJamendo) -> None:
    with make_client(db, jamendo, jamendo_client_id=None) as client:
        path = f"/api/v1/tracks/{track_id(client, 'Night Drive')}/playback"
        assert client.get(path).json() == {"kind": "unavailable", "reason": "not_configured"}


@pytest.mark.db
def test_the_migration_indexes_tracks_that_were_already_imported(db: str, api: TestClient) -> None:
    config = Config(str(MIGRATIONS_DIR.parent / "alembic.ini"))
    config.set_main_option("script_location", str(MIGRATIONS_DIR))
    config.attributes.update(skip_logging_config=True, database_url=db)
    command.downgrade(config, "0003_catalog")
    command.upgrade(config, "head")
    assert titles(api, "/search?q=harbour") == ["Slow Harbour"]


@pytest.mark.db
def test_concurrent_listeners_share_one_request(db: str, jamendo: FakeJamendo) -> None:
    calls = 0

    class SlowProvider:
        name = "jamendo"

        async def resolve(self, external_ref: str) -> PlayableStream | None:
            nonlocal calls
            calls += 1
            await asyncio.sleep(0.05)
            return PlayableStream("https://x.jamendo.com/", "audio/mpeg")

    async def run(engine: AsyncEngine) -> None:
        queries = CatalogQueries(engine)
        service = PlaybackService(queries, {"jamendo": SlowProvider()})
        [track, *_] = (await queries.browse(genre=None, tag=None, limit=1, offset=0)).tracks
        first = asyncio.create_task(service.resolve(track.id))
        others = [asyncio.create_task(service.resolve(track.id)) for _ in range(3)]
        await asyncio.sleep(0.03)
        first.cancel()  # one listener leaving does not affect the rest
        results = await asyncio.gather(*others)
        assert not any(isinstance(r.result, UnavailableReason) for r in results)

    async def main() -> None:
        engine = create_async_engine(db)
        await run(engine)
        await engine.dispose()

    asyncio.run(main())
    assert calls == 1


@pytest.mark.parametrize("path", ["/search?q=x", "/browse/tracks", f"/tracks/{uuid4()}/playback"])
def test_endpoints_need_sign_in_outside_local_development(path: str) -> None:
    with make_client(UNREACHABLE, FakeJamendo(), dev_open_catalogue=False) as client:
        assert client.get(f"/api/v1{path}").status_code == 401


def test_an_unreachable_database_is_reported() -> None:
    with make_client(UNREACHABLE, FakeJamendo()) as client:
        response = client.get("/api/v1/browse/tracks")
    assert response.status_code == 503
    assert response.json()["type"].endswith("/service-unavailable")


@pytest.mark.parametrize("cursor", ["x", "bzk5OTk5OTk5", "b-1", "é"])
def test_bad_cursors_are_refused(cursor: str) -> None:
    with make_client(UNREACHABLE, FakeJamendo()) as client:
        response = client.get("/api/v1/browse/tracks", params={"cursor": cursor})
    assert response.status_code == 422


@pytest.mark.parametrize(
    "audio",
    [
        "http://prod-1.storage.jamendo.com/?trackid=1",
        "https://jamendo.com.evil.example/x",
        "javascript:alert(1)",
        5,
    ],
)
def test_only_jamendo_https_streams_are_passed_on(audio: object) -> None:
    async def run() -> None:
        def handler(_: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"headers": {"code": 0}, "results": [{"audio": audio}]})

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            await JamendoPlaybackProvider(client, CLIENT_ID).resolve("1")

    with pytest.raises(ProviderError, match="do not trust"):
        asyncio.run(run())
