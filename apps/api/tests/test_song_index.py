"""Song search in a local index file: the provider alone, and behind the search endpoint."""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from moodmusic_api.core.config import Settings
from moodmusic_api.main import create_app
from moodmusic_api.providers.song_index import LocalSongSearch
from moodmusic_song_index import IndexFormatError, SourceSong, build

TUM_HI_HO = "11111111-1111-4111-8111-111111111111"
COVER = "22222222-2222-4222-8222-222222222222"


@pytest.fixture
def song_index(tmp_path: Path) -> Path:
    songs = [
        SourceSong(1, COVER, "Tum Hi Ho", "Cover Band"),
        SourceSong(2, TUM_HI_HO, "Tum Hi Ho", "Arijit Singh"),
    ]
    database = tmp_path / "songs.db"
    build(songs, database, source_date=date(2026, 12, 17), listens=[(TUM_HI_HO, 5000)])
    return database


def settings(url: str, song_index: object) -> Settings:
    values: dict[str, Any] = {
        "database_url": SecretStr(url),
        "environment": "test",
        "dev_open_catalogue": True,
        "song_index": song_index,
    }
    return Settings(**values, _env_file=None)


def test_searches_run_at_the_same_time_and_say_what_is_missing(song_index: Path) -> None:
    provider = LocalSongSearch(song_index)

    async def many() -> list[Any]:
        return await asyncio.gather(*(provider.search_songs("tum hi hoo") for _ in range(20)))

    results = asyncio.run(many())
    provider.close()
    assert all(result == results[0] for result in results)
    assert [str(song.mbid) for song in results[0].songs] == [TUM_HI_HO, COVER]
    assert results[0].songs[0].first_release_date is None
    assert not results[0].complete
    assert results[0].retrieved_at == datetime(2026, 12, 17, tzinfo=UTC)


def test_a_wrong_path_stops_start_up(tmp_path: Path) -> None:
    unreachable = "postgresql+asyncpg://nobody:nothing@127.0.0.1:9/none"
    app = create_app(settings(unreachable, tmp_path / "missing.db"))
    with pytest.raises(IndexFormatError), TestClient(app):
        pass


@pytest.mark.parametrize("value", ["", "  ", None])
def test_a_blank_path_is_unset(value: str | None) -> None:
    assert settings("postgresql+asyncpg://u:p@localhost/db", value).song_index is None


@pytest.mark.db
def test_search_endpoint_uses_the_index_and_not_musicbrainz(
    song_index: Path, test_database_url: str
) -> None:
    from alembic import command
    from alembic.config import Config

    from moodmusic_api.core.db import MIGRATIONS_DIR

    config = Config(str(MIGRATIONS_DIR.parent / "alembic.ini"))
    config.set_main_option("script_location", str(MIGRATIONS_DIR))
    config.attributes["database_url"] = test_database_url
    config.attributes["skip_logging_config"] = True
    command.downgrade(config, "base")
    command.upgrade(config, "head")

    def refuse(request: httpx.Request) -> httpx.Response:
        raise AssertionError(f"unexpected request to {request.url.host}")

    app = create_app(
        settings(test_database_url, song_index), musicbrainz_transport=httpx.MockTransport(refuse)
    )
    with TestClient(app) as client:
        response = client.get("/api/v1/songs/search", params={"q": "tum hi ho arjit"})
        suggested = client.get("/api/v1/songs/suggestions", params={"q": "tum hi h", "limit": 1})
    command.downgrade(config, "base")
    assert suggested.json()["items"] == [
        {"mbid": TUM_HI_HO, "title": "Tum Hi Ho", "artist": "Arijit Singh"}
    ]
    assert response.status_code == 200, response.text
    body = response.json()
    assert [song["artist"] for song in body["items"]] == ["Arijit Singh"]
    assert body["items"][0]["first_release_year"] is None
    assert body["retrieved_at"].startswith("2026-12-17")
