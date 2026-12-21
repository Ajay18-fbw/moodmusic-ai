"""Dataset manifests: provenance, licence and checksums (ADR-009, ML_STRATEGY.md section 3.1).

A manifest is committed to git. The raw files it lists live under ``data/`` (git-ignored) and
are immutable once pinned: ``verify`` fails if a file is missing or its SHA-256 has changed.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator

_CHUNK = 1024 * 1024
_SHA256_HEX_LENGTH = 64


class ManifestFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    path: str = Field(description="Relative to the data root, e.g. raw/deam/DEAM_audio.zip")
    sha256: str | None = Field(default=None, description="Lowercase hex; null until pinned")
    bytes: int | None = Field(default=None, ge=0)

    @field_validator("path")
    @classmethod
    def _relative_path(cls, value: str) -> str:
        candidate = Path(value)
        if candidate.is_absolute() or ".." in candidate.parts:
            raise ValueError("manifest paths must be relative to the data root, without '..'")
        return value

    @field_validator("sha256")
    @classmethod
    def _hex_digest(cls, value: str | None) -> str | None:
        if value is None:
            return None
        lowered = value.lower()
        if len(lowered) != _SHA256_HEX_LENGTH or any(c not in "0123456789abcdef" for c in lowered):
            raise ValueError("sha256 must be 64 hex characters")
        return lowered


class Manifest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    version: str
    source_url: str
    license: str
    commercial_use: bool
    citation: str | None = None
    downloaded_at: date | None = None
    files: list[ManifestFile] = Field(min_length=1)
    notes: str | None = None


class FileStatus(StrEnum):
    OK = "ok"
    MISSING = "missing"
    MISMATCH = "mismatch"
    UNPINNED = "unpinned"  # present, but the manifest has no checksum yet


@dataclass(frozen=True, slots=True)
class FileCheck:
    path: str
    status: FileStatus
    actual_sha256: str | None = None


def load_manifest(path: Path) -> Manifest:
    with path.open(encoding="utf-8") as handle:
        return Manifest.model_validate(yaml.safe_load(handle))


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def verify_manifest(manifest: Manifest, data_root: Path) -> list[FileCheck]:
    checks: list[FileCheck] = []
    for entry in manifest.files:
        target = data_root / entry.path
        if not target.is_file():
            checks.append(FileCheck(entry.path, FileStatus.MISSING))
            continue
        actual = sha256_file(target)
        if entry.sha256 is None:
            checks.append(FileCheck(entry.path, FileStatus.UNPINNED, actual))
        elif actual != entry.sha256:
            checks.append(FileCheck(entry.path, FileStatus.MISMATCH, actual))
        else:
            checks.append(FileCheck(entry.path, FileStatus.OK, actual))
    return checks


def pin_manifest(manifest: Manifest, data_root: Path) -> Manifest:
    """Fill in checksums and sizes for unpinned files that are present.

    Never overwrites an existing checksum: a changed raw file is an error, not an update.
    """
    pinned: list[ManifestFile] = []
    for entry in manifest.files:
        target = data_root / entry.path
        if entry.sha256 is None and target.is_file():
            entry = entry.model_copy(
                update={"sha256": sha256_file(target), "bytes": target.stat().st_size}
            )
        pinned.append(entry)
    return manifest.model_copy(update={"files": pinned})


_UNPINNED_ENTRY = re.compile(
    r"^(?P<head>(?P<lead>[ \t]*)- path: (?P<path>\S+)[ \t]*\r?\n)"
    r"(?P<indent>[ \t]+)sha256: null[ \t]*\r?\n",
    re.MULTILINE,
)


def pin_manifest_file(path: Path, data_root: Path) -> Manifest:
    """Write checksums and sizes for present, unpinned files into the YAML text in place.

    Editing the text keeps comments and layout. The result is re-validated, and it must equal
    ``pin_manifest`` of the original, so the text edit can never diverge from the model.
    """
    original = load_manifest(path)
    expected = pin_manifest(original, data_root)
    sizes = {entry.path: entry for entry in expected.files}

    def fill(match: re.Match[str]) -> str:
        entry = sizes.get(match.group("path"))
        if entry is None or entry.sha256 is None:
            return match.group(0)
        indent = match.group("indent")
        return (
            f'{match.group("head")}{indent}sha256: "{entry.sha256}"\n{indent}bytes: {entry.bytes}\n'
        )

    text = _UNPINNED_ENTRY.sub(fill, path.read_text(encoding="utf-8"))
    updated = Manifest.model_validate(yaml.safe_load(text))
    if updated != expected:
        raise ValueError(f"{path}: could not pin in place; edit the manifest by hand")
    path.write_text(text, encoding="utf-8", newline="\n")
    return updated


def manifest_digest(manifest: Manifest) -> str:
    """A stable hash of the manifest content, recorded with every experiment run."""
    canonical = manifest.model_dump_json(exclude_none=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def dump_manifest(manifest: Manifest, path: Path) -> None:
    data = manifest.model_dump(mode="json")
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        yaml.safe_dump(data, handle, sort_keys=False, allow_unicode=True)
