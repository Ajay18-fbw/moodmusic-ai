"""Run metadata recorded with every result (ML_STRATEGY.md section 3.3 checklist).

Plain JSON for M0 and R1 baselines; MLflow takes over with the first real training run (ADR-009).
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import platform
from datetime import UTC, datetime
from importlib import metadata
from pathlib import Path
from typing import Any

_PACKAGES = (
    "numpy",
    "scipy",
    "pandas",
    "scikit-learn",
    "librosa",
    "moodmusic-core",
    "moodmusic-ml",
)


def find_repo_root(start: Path | None = None) -> Path | None:
    current = (start or Path.cwd()).resolve()
    for candidate in (current, *current.parents):
        if (candidate / ".git").exists():
            return candidate
    return None


def git_sha(repo_root: Path | None = None) -> str:
    """MM_GIT_SHA if set, else read .git directly (no subprocess). 'unknown' before the first commit."""
    if env_sha := os.environ.get("MM_GIT_SHA", "").strip():
        return env_sha
    root = repo_root or find_repo_root()
    if root is None:
        return "unknown"
    git_dir = root / ".git"
    try:
        head = (git_dir / "HEAD").read_text(encoding="utf-8").strip()
        if not head.startswith("ref: "):
            return head
        ref = head.removeprefix("ref: ")
        ref_file = git_dir / ref
        if ref_file.is_file():
            return ref_file.read_text(encoding="utf-8").strip()
        packed = git_dir / "packed-refs"
        if packed.is_file():
            for line in packed.read_text(encoding="utf-8").splitlines():
                sha, _, name = line.partition(" ")
                if name == ref:
                    return sha
    except OSError:
        pass
    return "unknown"


def code_digest(package_dir: Path | None = None) -> str:
    """SHA-256 of this package's Python files. Unlike the commit, it also covers uncommitted edits."""
    root = package_dir or Path(__file__).parent
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*.py"), key=lambda p: p.relative_to(root).as_posix()):
        digest.update(path.relative_to(root).as_posix().encode() + b"\0")
        # Line endings differ between Windows and Linux checkouts of the same commit.
        digest.update(path.read_bytes().replace(b"\r\n", b"\n") + b"\0")
    return digest.hexdigest()


def _version(package: str) -> str | None:
    try:
        return metadata.version(package)
    except metadata.PackageNotFoundError:
        return None


def run_metadata(
    *, seed: int, config: dict[str, Any], manifest_digest: str | None
) -> dict[str, Any]:
    return {
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "git_sha": git_sha(),
        "code_digest": code_digest(),
        "seed": seed,
        "config": config,
        "manifest_digest": manifest_digest,
        "python": platform.python_version(),
        "packages": {name: _version(name) for name in _PACKAGES},
    }


def _json_safe(value: Any) -> Any:
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    return value


def write_json(data: Any, path: Path) -> None:
    """Strict JSON: NaN and infinities become null (they are undefined metrics, not numbers)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(_json_safe(data), indent=2, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf-8",
    )
