"""Contract snapshot: any change to the public API must be reviewed (API_SPECIFICATION.md section 8).

If this fails after an intended change, regenerate the snapshot and the web types:
    uv run python -m moodmusic_api.openapi_export apps/api/openapi.json
    pnpm --dir apps/web gen:api
"""

from __future__ import annotations

from pathlib import Path

from moodmusic_api.openapi_export import render_openapi

SNAPSHOT = Path(__file__).resolve().parents[1] / "openapi.json"


def test_openapi_matches_committed_snapshot() -> None:
    assert SNAPSHOT.exists(), "apps/api/openapi.json is missing; generate it (see module docstring)"
    assert render_openapi() == SNAPSHOT.read_text(encoding="utf-8"), (
        "The API contract changed. Review the change, then regenerate the snapshot and web types."
    )
