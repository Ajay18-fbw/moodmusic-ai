"""Song search and report endpoints, from HTTP down to PostgreSQL, with MusicBrainz replaced."""

from __future__ import annotations

import asyncio
import os
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import httpx
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from moodmusic_api.core.config import Environment, Settings
from moodmusic_api.core.db import MIGRATIONS_DIR
from moodmusic_api.main import create_app
from moodmusic_api.modules.songs.repository import SongRepository
from moodmusic_api.providers.songs import AlbumRef, ArtistRef, SongFacts

SONG = "11111111-1111-4111-8111-111111111111"
MERGED = "77777777-7777-4777-8777-777777777777"
ARTIST = "22222222-2222-4222-8222-222222222222"
GROUP = "33333333-3333-4333-8333-333333333333"
UNREACHABLE = "postgresql+asyncpg://nobody:nothing@127.0.0.1:9/none"


def recording(**overrides: Any) -> dict[str, Any]:
    group = {"id": GROUP, "title": "Example Album", "primary-type": "Album"}
    return {
        "id": SONG,
        "title": "Example Song",
        "length": 261000,
        "artist-credit": [{"name": "Example Singer", "artist": {"id": ARTIST, "name": "Singer"}}],
        "first-release-date": "2013-04-08",
        "releases": [{"title": "x", "status": "Official", "date": "2013", "release-group": group}],
    } | overrides


class FakeMusicBrainz:
    def __init__(self) -> None:
        self.recording: dict[str, Any] | None = recording()
        self.up = True
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if not self.up:
            return httpx.Response(400)  # a failure that is not retried, to keep tests fast
        if self.recording is None:
            return httpx.Response(404, json={"error": "Not Found"})
        if "query" in request.url.params:
            return httpx.Response(200, json={"recordings": [self.recording]})
        return httpx.Response(200, json=self.recording)


def settings_for(url: str, **overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "database_url": SecretStr(url),
        "environment": Environment.TEST,
        "dev_open_catalogue": True,
        "musicbrainz_contact": "https://example.org/contact",
        "db_connect_timeout_seconds": 1.0,
    }
    return Settings(**(values | overrides), _env_file=None)


def execute(url: str, sql: str) -> list[Any]:
    async def run() -> list[Any]:
        engine = create_async_engine(url)
        try:
            async with engine.begin() as conn:
                result = await conn.execute(text(sql))
                return list(result.all()) if result.returns_rows else []
        finally:
            await engine.dispose()

    return asyncio.run(run())


@pytest.fixture(scope="module")
def database() -> Iterator[str]:
    url = os.environ.get("MM_TEST_DATABASE_URL", "").strip()
    if not url:
        pytest.skip("MM_TEST_DATABASE_URL is not set")
    config = Config(str(MIGRATIONS_DIR.parent / "alembic.ini"))
    config.set_main_option("script_location", str(MIGRATIONS_DIR))
    config.attributes["database_url"] = url
    config.attributes["skip_logging_config"] = True
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    yield url
    command.downgrade(config, "base")


@pytest.fixture
def musicbrainz() -> FakeMusicBrainz:
    return FakeMusicBrainz()


@pytest.fixture
def client(database: str, musicbrainz: FakeMusicBrainz) -> Iterator[TestClient]:
    execute(database, "TRUNCATE catalog.report_songs, catalog.song_search_cache CASCADE")
    app = create_app(settings_for(database), musicbrainz_transport=httpx.MockTransport(musicbrainz))
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


def search(client: TestClient, q: str = "example singer", **params: Any) -> httpx.Response:
    return client.get("/api/v1/songs/search", params={"q": q, **params})


def report(client: TestClient, mbid: str = SONG) -> httpx.Response:
    return client.get(f"/api/v1/songs/{mbid}/report")


# ------------------------------------------------------------------ no database needed
def test_endpoints_need_sign_in_unless_the_local_flag_is_on() -> None:
    app = create_app(settings_for(UNREACHABLE, dev_open_catalogue=False))
    with TestClient(app) as client:
        for response in (search(client), report(client)):
            assert response.status_code == 401
            assert response.json()["type"].endswith("/unauthenticated")


@pytest.mark.parametrize("environment", [Environment.STAGING, Environment.PRODUCTION])
def test_the_local_flag_is_refused_outside_development(environment: Environment) -> None:
    with pytest.raises(ValidationError, match="MM_DEV_OPEN_CATALOGUE"):
        settings_for(UNREACHABLE, environment=environment)


@pytest.mark.parametrize("contact", ["me", "a@b.io)\r\nX-Evil: 1", "https://x.example/ (hi)"])
def test_contact_must_be_a_url_or_an_email(contact: str) -> None:
    with pytest.raises(ValidationError, match="MM_MUSICBRAINZ_CONTACT"):
        settings_for(UNREACHABLE, musicbrainz_contact=contact)


def test_blank_contact_counts_as_missing() -> None:
    assert settings_for(UNREACHABLE, musicbrainz_contact=" ").musicbrainz_contact is None


def test_unreachable_database_is_a_problem_response() -> None:
    with TestClient(create_app(settings_for(UNREACHABLE))) as client:
        response = search(client)
    assert response.status_code == 503
    assert response.json()["type"].endswith("/service-unavailable")


def test_invalid_searches_are_rejected() -> None:
    with TestClient(create_app(settings_for(UNREACHABLE))) as client:
        for params in ({"q": ""}, {"q": "x" * 121}, {"q": "?!"}, {"q": "x", "limit": 26}):
            response = client.get("/api/v1/songs/search", params=params)
            assert response.status_code == 422, params
            assert response.json()["errors"]
        assert report(client, "not-an-id").status_code == 422


# ------------------------------------------------------------------ search
@pytest.mark.db
def test_search_is_live_then_cached(client: TestClient, musicbrainz: FakeMusicBrainz) -> None:
    first = search(client).json()
    assert first["freshness"] == "live"
    assert first["notice"] is None
    item = first["items"][0]
    assert (item["mbid"], item["title"], item["artist"]) == (SONG, "Example Song", "Example Singer")
    assert (item["album"], item["first_release_year"]) == ("Example Album", 2013)
    assert item["source"]["url"] == f"https://musicbrainz.org/recording/{SONG}"

    second = search(client, "  EXAMPLE   Singer ").json()
    assert second["freshness"] == "cached"
    assert second["items"] == first["items"]
    assert len(musicbrainz.requests) == 1


@pytest.mark.db
def test_empty_results_are_cached_for_a_shorter_time(
    client: TestClient, musicbrainz: FakeMusicBrainz, database: str
) -> None:
    musicbrainz.recording = {"id": "malformed"}
    assert search(client).json()["items"] == []
    assert search(client).json()["freshness"] == "cached"
    execute(
        database, "UPDATE catalog.song_search_cache SET retrieved_at = now() - interval '2 days'"
    )
    musicbrainz.recording = recording()
    assert len(search(client).json()["items"]) == 1


@pytest.mark.db
def test_old_search_is_served_with_a_notice_when_musicbrainz_is_down(
    client: TestClient, musicbrainz: FakeMusicBrainz, database: str
) -> None:
    search(client)
    execute(
        database, "UPDATE catalog.song_search_cache SET retrieved_at = now() - interval '8 days'"
    )
    musicbrainz.up = False
    body = search(client).json()
    assert body["freshness"] == "stale"
    assert body["notice"]["code"] == "provider_unavailable"
    assert body["items"][0]["title"] == "Example Song"


@pytest.mark.db
def test_new_search_says_what_is_wrong_when_musicbrainz_is_down(
    client: TestClient, musicbrainz: FakeMusicBrainz
) -> None:
    musicbrainz.up = False
    response = search(client)
    assert response.status_code == 503
    assert response.headers["retry-after"] == "30"
    body = response.json()
    assert body["type"].endswith("/provider-unavailable")
    assert (body["provider"], body["reason"]) == ("musicbrainz", "unavailable")
    assert "MusicBrainz" in body["detail"]


@pytest.mark.db
def test_search_text_is_neither_stored_nor_logged(
    client: TestClient, database: str, capsys: pytest.CaptureFixture[str]
) -> None:
    search(client, "zyzzyva private words")
    stored = execute(database, "SELECT c::text FROM catalog.song_search_cache c")
    assert len(stored) == 1
    assert "zyzzyva" not in stored[0][0]
    assert "zyzzyva" not in capsys.readouterr().out


@pytest.mark.db
def test_searches_older_than_thirty_days_are_deleted(client: TestClient, database: str) -> None:
    search(client, "first")
    execute(
        database, "UPDATE catalog.song_search_cache SET retrieved_at = now() - interval '31 days'"
    )
    search(client, "second")
    assert execute(database, "SELECT count(*) FROM catalog.song_search_cache") == [(1,)]


# ------------------------------------------------------------------ report
@pytest.mark.db
def test_every_known_fact_names_its_source(client: TestClient) -> None:
    body = report(client).json()
    values = {name: fact["value"] for name, fact in body["facts"].items()}
    assert values == {
        "title": "Example Song",
        "artist": "Example Singer",
        "album": "Example Album",
        "first_release_year": 2013,
        "duration_ms": 261000,
    }
    for fact in body["facts"].values():
        assert fact["status"] == "known"
        assert fact["source"]["label"] == "MusicBrainz"
        assert fact["source"]["retrieved_at"]
    assert body["listener_mood"] == {
        "status": "not_enough_data",
        "message": "not enough data yet",
        "rating_count": 0,
        "min_ratings": 5,
        "moods": [],
    }
    assert body["your_mood_rating"] is None


@pytest.mark.db
def test_missing_facts_say_so_and_have_no_value(
    client: TestClient, musicbrainz: FakeMusicBrainz
) -> None:
    musicbrainz.recording = recording(length=None, releases=[], **{"first-release-date": ""})
    facts = report(client).json()["facts"]
    for name in ("album", "first_release_year", "duration_ms"):
        assert facts[name] == {
            "status": "not_enough_data",
            "value": None,
            "message": "not enough data yet",
            "source": None,
        }


@pytest.mark.db
def test_report_on_a_searched_song_works_while_musicbrainz_is_down(
    client: TestClient, musicbrainz: FakeMusicBrainz, database: str
) -> None:
    search(client)
    musicbrainz.up = False
    fresh = report(client).json()
    assert (fresh["freshness"], fresh["notice"]) == ("cached", None)

    execute(database, "UPDATE catalog.report_songs SET retrieved_at = now() - interval '31 days'")
    old = report(client).json()
    assert old["freshness"] == "stale"
    assert old["notice"]["message"]
    assert old["facts"]["title"]["value"] == "Example Song"


@pytest.mark.db
def test_unknown_song_is_404_and_unseen_song_is_503_when_down(
    client: TestClient, musicbrainz: FakeMusicBrainz
) -> None:
    musicbrainz.recording = None
    assert report(client).status_code == 404
    musicbrainz.up = False
    response = report(client)
    assert response.status_code == 503
    assert response.json()["type"].endswith("/provider-unavailable")


@pytest.mark.db
def test_merged_recording_leads_to_the_surviving_song(
    client: TestClient, musicbrainz: FakeMusicBrainz
) -> None:
    assert report(client, MERGED).json()["mbid"] == SONG
    again = report(client, MERGED).json()
    assert (again["mbid"], again["freshness"]) == (SONG, "cached")
    assert len(musicbrainz.requests) == 1


@pytest.mark.db
def test_truncated_lookup_keeps_the_album_found_by_search(
    client: TestClient, musicbrainz: FakeMusicBrainz, database: str
) -> None:
    search(client)
    execute(database, "UPDATE catalog.report_songs SET retrieved_at = now() - interval '31 days'")
    single = {"title": "x", "release-group": {"id": GROUP, "primary-type": "Single"}}
    musicbrainz.recording = recording(releases=[single] * 25)
    body = report(client).json()
    assert body["freshness"] == "live"
    assert body["facts"]["album"]["value"] == "Example Album"


# ------------------------------------------------------------------ suggestions
@pytest.mark.db
def test_suggestions_come_from_saved_songs_and_never_ask_musicbrainz(
    client: TestClient, musicbrainz: FakeMusicBrainz
) -> None:
    def suggest(q: str) -> list[dict[str, str]]:
        response = client.get("/api/v1/songs/suggestions", params={"q": q})
        assert response.status_code == 200, response.text
        items: list[dict[str, str]] = response.json()["items"]
        return items

    assert suggest("exam") == []
    search(client)
    asked = len(musicbrainz.requests)
    wanted = [{"mbid": SONG, "title": "Example Song", "artist": "Example Singer"}]
    assert suggest("Exam") == suggest("song sing") == wanted
    assert suggest("other") == suggest("100%") == suggest("ex_mple") == suggest("?!") == []
    assert len(musicbrainz.requests) == asked


# ------------------------------------------------------------------ sources without every field
@pytest.mark.db
def test_incomplete_source_is_completed_by_a_lookup_and_never_overwrites_it(
    client: TestClient, database: str
) -> None:
    """What a local index of the canonical dump does: it has no release year."""
    from_dump = SongFacts(
        mbid=UUID(SONG),
        title="Dump Title",
        artist_credit="Example Singer",
        artists=(ArtistRef(UUID(ARTIST), "Singer"),),
        album=AlbumRef(UUID(GROUP), "Dump Album"),
    )

    def store_from_dump() -> None:
        async def run() -> None:
            engine = create_async_engine(database)
            await SongRepository(engine).save_songs(
                [from_dump], retrieved_at=datetime.now(UTC), is_complete=False
            )
            await engine.dispose()

        asyncio.run(run())

    store_from_dump()
    completed = report(client).json()
    assert completed["freshness"] == "live"
    assert completed["facts"]["first_release_year"]["value"] == 2013

    store_from_dump()
    kept = report(client).json()
    assert kept["freshness"] == "cached"
    assert kept["facts"]["title"]["value"] == "Example Song"
