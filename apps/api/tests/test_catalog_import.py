"""Import and provider removal against a real PostgreSQL, with synthetic Jamendo responses."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Iterator, Sequence
from typing import Any

import httpx
import pytest
from alembic import command
from alembic.config import Config
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool

from moodmusic_api.core.db import MIGRATIONS_DIR
from moodmusic_api.modules.catalog import cli
from moodmusic_api.modules.catalog.repository import CatalogRepository
from moodmusic_api.modules.catalog.service import (
    ImportReport,
    ProviderBusyError,
    import_catalog,
    remove_provider,
)
from moodmusic_api.providers.base import ProviderError, ProviderTrack
from moodmusic_api.providers.jamendo import JamendoCatalogProvider

pytestmark = pytest.mark.db

CLIENT_ID = "test-client-id-0001"
CONTENT_TABLES = (
    "artists",
    "albums",
    "tracks",
    "track_artists",
    "track_genres",
    "track_tags",
    "external_ids",
    "track_sources",
)


def raw_track(track_id: int, **overrides: Any) -> dict[str, Any]:
    return {
        "id": str(track_id),
        "name": f"Track {track_id}",
        "duration": 200,
        "artist_id": "11",
        "artist_name": "Example Artist",
        "album_id": "21",
        "album_name": "Example Album",
        "album_image": "https://usercontent.jamendo.com/?type=album&id=21",
        "releasedate": "2020-05-01",
        "license_ccurl": "http://creativecommons.org/licenses/by-nc-sa/2.0/fr/",
        "shareurl": f"https://www.jamendo.com/track/{track_id}",
        "audio": f"https://prod-1.storage.jamendo.com/?trackid={track_id}&client_id={CLIENT_ID}",
        "audiodownload_allowed": True,
        "musicinfo": {
            "tags": {"genres": ["Hip Hop"], "instruments": ["piano"], "vartags": ["calm"]}
        },
        **overrides,
    }


class OtherProvider:
    """A second provider, to show that removal leaves other content alone."""

    name = "local_file"
    display_name = "Demo files"
    analysis_permitted = True

    async def iter_pages(self, *, max_tracks: int) -> AsyncIterator[Sequence[ProviderTrack]]:
        yield [
            ProviderTrack(
                external_id="101",
                title="Local Track",
                artist_external_id="11",
                artist_name="Local Artist",
                album_external_id=None,
                album_title=None,
                album_image_url=None,
                duration_ms=1000,
                release_date=None,
                license_url="https://creativecommons.org/publicdomain/zero/1.0/",
                source_page_url="https://example.org/101",
                source_kind="file",
                has_audio=True,
                download_allowed=True,
                genres=("Hip Hop",),
            )
        ]

    async def get_track(self, external_id: str) -> ProviderTrack | None:
        return None


@pytest.fixture(scope="module")
def _alembic() -> Config:
    config = Config(str(MIGRATIONS_DIR.parent / "alembic.ini"))
    config.set_main_option("script_location", str(MIGRATIONS_DIR))
    config.attributes["skip_logging_config"] = True
    return config


@pytest.fixture
def db(test_database_url: str, _alembic: Config) -> Iterator[str]:
    _alembic.attributes["database_url"] = test_database_url
    command.downgrade(_alembic, "base")
    command.upgrade(_alembic, "head")
    yield test_database_url
    command.downgrade(_alembic, "base")


def with_engine(url: str, use: Any) -> Any:
    async def run() -> Any:
        engine = create_async_engine(url, poolclass=NullPool)
        try:
            return await use(engine)
        finally:
            await engine.dispose()

    return asyncio.run(run())


def query(url: str, sql: str) -> list[tuple[Any, ...]]:
    async def use(engine: AsyncEngine) -> list[tuple[Any, ...]]:
        async with engine.begin() as conn:
            result = await conn.execute(text(sql))
            return [tuple(row) for row in result] if result.returns_rows else []

    rows: list[tuple[Any, ...]] = with_engine(url, use)
    return rows


def counts(url: str) -> dict[str, int]:
    return {t: query(url, f"SELECT count(*) FROM catalog.{t}")[0][0] for t in CONTENT_TABLES}  # noqa: S608


def run_import(url: str, *pages: Any, page_size: int = 10) -> ImportReport:
    """Import from a fake Jamendo that answers with `pages` in order; an int is an HTTP error."""
    answers = iter(pages)

    def handler(_: httpx.Request) -> httpx.Response:
        page = next(answers, [])
        if isinstance(page, int):
            return httpx.Response(page)
        return httpx.Response(200, json={"headers": {"code": 0}, "results": page})

    async def no_wait(_: float) -> None: ...

    async def use(engine: AsyncEngine) -> ImportReport:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            provider = JamendoCatalogProvider(
                client, SecretStr(CLIENT_ID), page_size=page_size, sleep=no_wait
            )
            return await import_catalog(engine, provider, max_tracks=1000)

    report: ImportReport = with_engine(url, use)
    return report


def test_import_stores_licence_attribution_and_source(db: str) -> None:
    report = run_import(db, [raw_track(101)])
    assert (report.status, report.created) == ("succeeded", 1)
    assert query(
        db,
        "SELECT s.provider, s.kind, s.license_code, s.license_url, s.attribution_text, "
        "s.source_page_url, s.commercial_use_allowed, s.provider_download_allowed, "
        "s.analysis_allowed, s.status, t.title, t.duration_ms, al.title, ar.name "
        "FROM catalog.track_sources s JOIN catalog.tracks t ON t.id = s.track_id "
        "JOIN catalog.albums al ON al.id = t.album_id "
        "JOIN catalog.track_artists ta ON ta.track_id = t.id "
        "JOIN catalog.artists ar ON ar.id = ta.artist_id",
    ) == [
        (
            "jamendo",
            "stream",
            "CC-BY-NC-SA-2.0",
            "https://creativecommons.org/licenses/by-nc-sa/2.0/fr/",
            '"Track 101" by Example Artist, licensed CC BY-NC-SA 2.0 FR, via Jamendo',
            "https://www.jamendo.com/track/101",
            False,
            True,
            False,  # the artist allows downloads, but Jamendo has not agreed to analysis
            "active",
            "Track 101",
            200_000,
            "Example Album",
            "Example Artist",
        )
    ]
    assert query(db, "SELECT slug, name FROM catalog.genres") == [("hip-hop", "Hip Hop")]
    assert query(db, "SELECT slug, category FROM catalog.tags ORDER BY slug") == [
        ("calm", "other"),
        ("piano", "instrument"),
    ]


def test_the_client_id_is_not_stored(db: str) -> None:
    run_import(db, [raw_track(101)])
    for table in (*CONTENT_TABLES, "ingestion_runs"):
        rows = query(db, f"SELECT x::text FROM catalog.{table} x")  # noqa: S608
        assert rows
        assert CLIENT_ID not in str(rows)


def test_importing_twice_changes_nothing(db: str) -> None:
    # As in real responses, the image address of one album names a different track each time.
    image = "https://usercontent.jamendo.com?type=album&id=21&width=300&trackid="
    tracks = [raw_track(i, album_image=f"{image}{i}") for i in (101, 102)]
    run_import(db, tracks)
    before = counts(db)
    stamps = query(db, "SELECT id, updated_at FROM catalog.tracks ORDER BY id")

    report = run_import(db, tracks)
    assert (report.created, report.updated, report.unchanged) == (0, 0, 2)
    assert counts(db) == before
    assert query(db, "SELECT id, updated_at FROM catalog.tracks ORDER BY id") == stamps


def test_changes_are_applied_to_the_same_rows(db: str) -> None:
    run_import(db, [raw_track(101), raw_track(102)])
    before = counts(db)
    query(db, "UPDATE catalog.tracks SET status = 'hidden'")
    query(db, "UPDATE catalog.tags SET category = 'mood' WHERE slug = 'calm'")

    changed = raw_track(
        101,
        name="New Title",
        musicinfo={"tags": {"genres": ["rock"], "instruments": ["piano"], "vartags": ["calm"]}},
    )
    report = run_import(db, [changed, raw_track(102)])
    assert (report.updated, report.unchanged) == (1, 1)
    assert counts(db) == before
    assert query(
        db,
        "SELECT t.title, t.status, g.slug FROM catalog.tracks t "
        "JOIN catalog.track_genres tg ON tg.track_id = t.id "
        "JOIN catalog.genres g ON g.id = tg.genre_id ORDER BY t.title",
    ) == [("New Title", "hidden", "rock"), ("Track 102", "hidden", "hip-hop")]
    assert query(db, "SELECT category FROM catalog.tags WHERE slug = 'calm'") == [("mood",)]


def test_repeated_imports_do_not_use_up_genre_ids(db: str) -> None:
    for _ in range(3):
        run_import(db, [raw_track(101)])
    run_import(db, [raw_track(102, musicinfo={"tags": {"genres": ["rock"]}})])
    assert query(db, "SELECT max(id) FROM catalog.genres") == [(2,)]


def test_run_report_counts_rejections_and_is_stored(db: str) -> None:
    free_art = "http://artlibre.org/licence/lal/en/"
    report = run_import(
        db,
        [
            raw_track(1),
            raw_track(2, license_ccurl=free_art),
            raw_track(3, license_ccurl=""),
            raw_track(4, shareurl=None, artist_name=""),
            raw_track(1),
            "not a track",
        ],
    )
    expected = {
        "fetched": 6,
        "created": 1,
        "updated": 0,
        "unchanged": 0,
        "rejected": 4,
        "duplicates": 1,
        "deactivated": 0,
        "pages": 1,
        "licences": {"CC-BY-NC-SA-2.0": 1},
        "rejected_licence_urls": {free_art: 1},
    }
    stats = report.stats()
    assert {key: stats[key] for key in expected} == expected
    assert stats["rejections"]["unrecognised_licence"] == 1
    assert stats["rejections"]["missing_licence"] == 2
    assert stats["rejections"]["missing_source_page"] == 2
    assert query(
        db,
        "SELECT provider, kind, status, stats, finished_at IS NOT NULL FROM catalog.ingestion_runs",
    ) == [("jamendo", "import", "succeeded", stats, True)]
    assert counts(db)["tracks"] == 1


def test_a_track_that_loses_its_licence_becomes_unavailable_and_can_return(db: str) -> None:
    def status() -> str:
        return str(query(db, "SELECT status FROM catalog.track_sources")[0][0])

    run_import(db, [raw_track(101)])
    lost = raw_track(101, license_ccurl="http://artlibre.org/licence/lal/en/")
    assert run_import(db, [lost]).deactivated == 1
    assert status() == "unavailable"
    assert run_import(db, [lost]).deactivated == 0
    assert run_import(db, [raw_track(101)]).updated == 1
    assert status() == "active"


def test_provider_failure_keeps_earlier_pages(db: str) -> None:
    report = run_import(db, [raw_track(1), raw_track(2)], 403, page_size=2)
    assert (report.status, report.created, report.error) == (
        "partial",
        2,
        "Jamendo answered HTTP 403",
    )
    assert counts(db)["tracks"] == 2

    assert run_import(db, 403).status == "failed"
    assert query(db, "SELECT status FROM catalog.ingestion_runs ORDER BY started_at") == [
        ("partial",),
        ("failed",),
    ]


def test_database_failure_rolls_back_its_page_and_is_reported(
    db: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = CatalogRepository.upsert_track

    async def fail_on_three(self: CatalogRepository, track: Any) -> Any:
        outcome = await original(self, track)
        if track.external_id == "4":
            raise RuntimeError("boom")
        return outcome

    monkeypatch.setattr(CatalogRepository, "upsert_track", fail_on_three)
    pages = ([raw_track(1), raw_track(2)], [raw_track(3), raw_track(4)])
    with pytest.raises(RuntimeError, match="boom"):
        run_import(db, *pages, page_size=2)
    assert counts(db)["tracks"] == 2
    [(status, stats)] = query(db, "SELECT status, stats FROM catalog.ingestion_runs")
    assert (status, stats["created"], stats["error"]) == ("partial", 2, "RuntimeError")

    # The lock was released, so the next run works.
    monkeypatch.undo()
    assert run_import(db, *pages, page_size=2).created == 2


def test_only_one_job_per_provider_and_crashed_runs_are_closed(db: str) -> None:
    async def use(engine: AsyncEngine) -> None:
        async with engine.connect() as conn:
            repo = CatalogRepository(conn, "jamendo")
            async with conn.begin():
                assert await repo.try_lock()
                await repo.start_run("import")
            with pytest.raises(ProviderBusyError):
                await remove_provider(engine, "jamendo")

    with_engine(db, use)  # closing the connection without finishing simulates a crash
    run_import(db, [raw_track(1)])
    assert query(
        db, "SELECT status, stats->>'error' FROM catalog.ingestion_runs ORDER BY started_at"
    ) == [("failed", "interrupted"), ("succeeded", None)]


def test_removal_deletes_one_provider_only(db: str) -> None:
    with_engine(db, lambda engine: import_catalog(engine, OtherProvider(), max_tracks=10))
    other_only = counts(db)
    run_import(db, [raw_track(101), raw_track(102, artist_id="12", album_id="22")])
    # An enrichment link on a Jamendo track must go with it.
    query(
        db,
        "INSERT INTO catalog.external_ids (entity_type, entity_id, provider, external_id) "
        "SELECT 'track', track_id, 'musicbrainz', 'mb-1' FROM catalog.track_sources "
        "WHERE provider = 'jamendo' LIMIT 1",
    )
    everything = counts(db)
    expected = {"sources": 2, "tracks": 2, "albums": 2, "artists": 2}

    preview = with_engine(db, lambda e: remove_provider(e, "jamendo", dry_run=True))
    assert preview == expected
    assert counts(db) == everything

    assert with_engine(db, lambda e: remove_provider(e, "jamendo")) == expected
    assert counts(db) == other_only
    assert query(db, "SELECT provider, analysis_allowed FROM catalog.track_sources") == [
        ("local_file", True)
    ]
    assert query(db, "SELECT status, stats FROM catalog.ingestion_runs WHERE kind = 'removal'") == [
        ("succeeded", expected)
    ]

    # Repeating it is harmless, and the provider can be imported again.
    assert set(with_engine(db, lambda e: remove_provider(e, "jamendo")).values()) == {0}
    assert run_import(db, [raw_track(101)]).created == 1


def test_removal_keeps_a_track_that_another_provider_also_offers(db: str) -> None:
    run_import(db, [raw_track(101)])
    query(
        db,
        "INSERT INTO catalog.track_sources (id, track_id, provider, kind, external_ref, "
        "license_code, license_url, attribution_text, source_page_url, commercial_use_allowed, "
        "analysis_allowed) SELECT gen_random_uuid(), track_id, 'local_file', 'file', 'demo.mp3', "
        "license_code, license_url, attribution_text, source_page_url, false, false "
        "FROM catalog.track_sources",
    )
    removed = with_engine(db, lambda e: remove_provider(e, "jamendo"))
    assert removed == {"sources": 1, "tracks": 0, "albums": 0, "artists": 0}
    assert query(db, "SELECT provider FROM catalog.track_sources") == [("local_file",)]
    assert counts(db)["track_genres"] == 0


def test_cli_import_and_removal(
    db: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("MM_DATABASE_URL", db)
    monkeypatch.setenv("MM_JAMENDO_CLIENT_ID", "")
    assert cli.main(["import"]) == 2
    assert "MM_JAMENDO_CLIENT_ID" in capsys.readouterr().err

    monkeypatch.setenv("MM_JAMENDO_CLIENT_ID", CLIENT_ID)

    async def one_page(self: Any, *, max_tracks: int) -> AsyncIterator[Sequence[ProviderTrack]]:
        async for page in OtherProvider().iter_pages(max_tracks=max_tracks):
            yield page
        raise ProviderError("stopped")

    monkeypatch.setattr(JamendoCatalogProvider, "iter_pages", one_page)
    assert cli.main(["import", "--max-tracks", "1"]) == 1
    output = json.loads(capsys.readouterr().out)
    assert (output["status"], output["created"], output["error"]) == ("partial", 1, "stopped")

    assert cli.main(["remove", "--provider", "jamendo"]) == 0
    assert "Nothing was deleted" in capsys.readouterr().err
    assert counts(db)["tracks"] == 1
    assert cli.main(["remove", "--provider", "jamendo", "--yes"]) == 0
    assert counts(db)["tracks"] == 0
