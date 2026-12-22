"""Catalogue jobs. Run from the repository root, where `.env` is read:

uv run python -m moodmusic_api.modules.catalog.cli import --max-tracks 500
uv run python -m moodmusic_api.modules.catalog.cli remove --provider jamendo
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections.abc import Sequence
from typing import Any

import httpx

from moodmusic_api import __version__
from moodmusic_api.core.config import Settings
from moodmusic_api.core.db import create_engine
from moodmusic_api.modules.catalog.service import (
    ImportReport,
    ProviderBusyError,
    import_catalog,
    remove_provider,
)
from moodmusic_api.providers.jamendo import JamendoCatalogProvider

PROVIDERS = ("jamendo", "local_file")  # track_sources_provider_ck


def _print_json(data: dict[str, Any]) -> None:
    print(json.dumps(data, indent=2))


def _progress(report: ImportReport) -> None:
    print(f"page {report.pages}: {report.fetched} tracks so far", file=sys.stderr)


async def _import(settings: Settings, max_tracks: int) -> int:
    if settings.jamendo_client_id is None:
        print("Set MM_JAMENDO_CLIENT_ID in .env first.", file=sys.stderr)
        return 2
    engine = create_engine(settings)
    try:
        async with httpx.AsyncClient(headers={"User-Agent": f"moodmusic/{__version__}"}) as client:
            provider = JamendoCatalogProvider(client, settings.jamendo_client_id)
            print("Asking Jamendo. It can take over a minute to answer.", file=sys.stderr)
            report = await import_catalog(
                engine, provider, max_tracks=max_tracks, on_page=_progress
            )
    finally:
        await engine.dispose()
    _print_json({"status": report.status, **report.stats()})
    return 0 if report.status == "succeeded" else 1


async def _remove(settings: Settings, provider: str, *, confirmed: bool) -> int:
    engine = create_engine(settings)
    try:
        counts = await remove_provider(engine, provider, dry_run=not confirmed)
    finally:
        await engine.dispose()
    _print_json({"provider": provider, "removed": confirmed, "rows": counts})
    if not confirmed:
        print("Nothing was deleted. Add --yes to delete these rows.", file=sys.stderr)
    return 0


def _positive_int(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return number


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="moodmusic_api.modules.catalog.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    import_parser = commands.add_parser("import", help="import Jamendo track metadata")
    import_parser.add_argument("--max-tracks", type=_positive_int, default=500)
    remove_parser = commands.add_parser("remove", help="delete all content from one provider")
    remove_parser.add_argument("--provider", choices=PROVIDERS, required=True)
    remove_parser.add_argument("--yes", action="store_true", help="really delete")
    args = parser.parse_args(argv)

    settings = Settings()  # values come from the environment
    try:
        if args.command == "import":
            return asyncio.run(_import(settings, args.max_tracks))
        return asyncio.run(_remove(settings, args.provider, confirmed=args.yes))
    except ProviderBusyError as error:
        print(f"Not started: {error}.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
