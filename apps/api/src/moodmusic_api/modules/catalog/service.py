"""Catalogue use cases: import from a provider, and remove everything from one."""

from __future__ import annotations

import contextlib
from collections import Counter
from collections.abc import AsyncIterator, Callable
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any, Literal

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from moodmusic_api.modules.catalog.repository import CatalogRepository
from moodmusic_api.modules.catalog.rules import CatalogTrack, Rejection, evaluate
from moodmusic_api.providers.base import CatalogProvider, ProviderError, ProviderTrack

_MAX_REPORTED_LICENCE_URLS = 50
_LICENCE_REJECTIONS = {Rejection.UNRECOGNISED_LICENCE, Rejection.LICENCE_NOT_SEEDED}


class ProviderBusyError(RuntimeError):
    """Another import or removal for the same provider is running."""


@dataclass
class ImportReport:
    """What one run did. Each fetched track is counted in exactly one of the first five totals."""

    created: int = 0
    updated: int = 0
    unchanged: int = 0
    rejected: int = 0
    duplicates: int = 0  # the same track again, because paging shifted during the run
    deactivated: int = 0  # rejected tracks we already had, now unavailable
    pages: int = 0
    rejections: Counter[str] = field(default_factory=Counter)  # a track can have several reasons
    licences: Counter[str] = field(default_factory=Counter)  # accepted tracks
    rejected_licence_urls: Counter[str] = field(default_factory=Counter)
    status: Literal["succeeded", "partial", "failed"] = "failed"
    error: str | None = None

    @property
    def fetched(self) -> int:
        return self.created + self.updated + self.unchanged + self.rejected + self.duplicates

    def stats(self) -> dict[str, Any]:
        stats: dict[str, Any] = {
            "fetched": self.fetched,
            "created": self.created,
            "updated": self.updated,
            "unchanged": self.unchanged,
            "rejected": self.rejected,
            "duplicates": self.duplicates,
            "deactivated": self.deactivated,
            "pages": self.pages,
            "rejections": dict(self.rejections.most_common()),
            "licences": dict(self.licences.most_common()),
            "rejected_licence_urls": dict(
                self.rejected_licence_urls.most_common(_MAX_REPORTED_LICENCE_URLS)
            ),
        }
        if self.error:
            stats["error"] = self.error
        return stats


@contextlib.asynccontextmanager
async def _locked(engine: AsyncEngine, provider: str) -> AsyncIterator[AsyncConnection]:
    """One connection for the whole job, holding the provider's advisory lock."""
    async with engine.connect() as conn:
        repo = CatalogRepository(conn, provider)
        async with conn.begin():
            if not await repo.try_lock():
                raise ProviderBusyError(f"another job for {provider} is already running")
        try:
            yield conn
        except BaseException:
            # The connection may be unusable. Closing it for real also releases the lock.
            await conn.invalidate()
            raise
        async with conn.begin():
            await repo.unlock()


async def import_catalog(
    engine: AsyncEngine,
    provider: CatalogProvider,
    *,
    max_tracks: int,
    on_page: Callable[[ImportReport], None] = lambda _: None,
) -> ImportReport:
    """Import up to `max_tracks`. Safe to repeat: unchanged tracks are not rewritten.

    Each page is one transaction, opened only after the provider has answered. If the provider
    fails, the pages before it are kept and the run is reported as partial.
    """
    report = ImportReport()
    async with _locked(engine, provider.name) as conn:
        repo = CatalogRepository(conn, provider.name)
        async with conn.begin():
            run_id = await repo.start_run("import")
            known_licences = await repo.known_licences()

        seen: set[str] = set()
        try:
            async for page in provider.iter_pages(max_tracks=max_tracks):
                # Count on a copy, so a page that rolls back is not reported as imported.
                after_page = deepcopy(report)
                async with conn.begin():
                    for track in page:
                        await _import_track(repo, provider, track, known_licences, seen, after_page)
                report = after_page
                report.pages += 1
                on_page(report)
            report.status = "succeeded"
        except ProviderError as error:
            report.status = "partial" if report.pages else "failed"
            report.error = str(error)
        except Exception as error:
            report.status = "partial" if report.pages else "failed"
            report.error = type(error).__name__
            with contextlib.suppress(SQLAlchemyError):
                async with conn.begin():
                    await repo.finish_run(run_id, report.status, report.stats())
            raise
        async with conn.begin():
            await repo.finish_run(run_id, report.status, report.stats())
    return report


async def _import_track(
    repo: CatalogRepository,
    provider: CatalogProvider,
    track: ProviderTrack,
    known_licences: dict[str, bool],
    seen: set[str],
    report: ImportReport,
) -> None:
    if track.external_id:
        if track.external_id in seen:
            report.duplicates += 1
            return
        seen.add(track.external_id)

    result = evaluate(
        track,
        provider_display_name=provider.display_name,
        analysis_permitted=provider.analysis_permitted,
        known_licences=known_licences,
    )
    if isinstance(result, CatalogTrack):
        outcome = await repo.upsert_track(result)
        setattr(report, outcome, getattr(report, outcome) + 1)
        report.licences[result.license_code] += 1
        return

    report.rejected += 1
    report.rejections.update(reason.value for reason in result)
    if track.license_url and _LICENCE_REJECTIONS.intersection(result):
        report.rejected_licence_urls[track.license_url[:200]] += 1
    if track.external_id and await repo.deactivate_source(track.external_id):
        report.deactivated += 1


async def remove_provider(
    engine: AsyncEngine, provider: str, *, dry_run: bool = False
) -> dict[str, int]:
    """Delete all content from one provider in one transaction and return the row counts.

    With `dry_run` the same deletes run and are rolled back, so the counts are exact.
    """
    async with _locked(engine, provider) as conn:
        repo = CatalogRepository(conn, provider)
        if dry_run:
            async with conn.begin() as transaction:
                counts = await repo.remove_provider_content()
                await transaction.rollback()
            return counts
        async with conn.begin():
            run_id = await repo.start_run("removal")
            counts = await repo.remove_provider_content()
            await repo.finish_run(run_id, "succeeded", counts)
    return counts
