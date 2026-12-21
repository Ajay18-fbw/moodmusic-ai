"""Write the OpenAPI document to a file (used for the contract snapshot and web type generation).

Usage:  uv run python -m moodmusic_api.openapi_export apps/api/openapi.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from pydantic import SecretStr

from moodmusic_api.core.config import Environment, Settings
from moodmusic_api.main import create_app

# Generating the schema never connects to a database; this placeholder only satisfies validation.
_PLACEHOLDER_DB_URL = "postgresql+asyncpg://openapi:openapi@localhost:5432/openapi"


def build_openapi() -> dict[str, Any]:
    settings = Settings(
        database_url=SecretStr(_PLACEHOLDER_DB_URL),
        environment=Environment.DEVELOPMENT,
        log_json=False,
    )
    return create_app(settings).openapi()


def render_openapi() -> str:
    return json.dumps(build_openapi(), indent=2, sort_keys=True) + "\n"


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("usage: python -m moodmusic_api.openapi_export <output.json>", file=sys.stderr)
        return 2
    Path(argv[0]).write_text(render_openapi(), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
