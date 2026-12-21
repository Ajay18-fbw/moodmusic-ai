import hashlib
from pathlib import Path

import pytest
from pydantic import ValidationError

from moodmusic_ml.manifests import (
    FileStatus,
    Manifest,
    dump_manifest,
    load_manifest,
    manifest_digest,
    pin_manifest,
    verify_manifest,
)

REPO_MANIFESTS = Path(__file__).resolve().parents[2] / "data" / "manifests"


def _manifest(files: list[dict[str, object]]) -> Manifest:
    return Manifest.model_validate(
        {
            "name": "demo",
            "version": "1",
            "source_url": "https://example.org/demo",
            "license": "CC BY 4.0",
            "commercial_use": True,
            "files": files,
        }
    )


def test_committed_manifests_are_valid() -> None:
    names = {load_manifest(path).name for path in REPO_MANIFESTS.glob("*.yaml")}
    assert {"deam", "mtg_jamendo"} <= names


def test_verify_reports_each_status(tmp_path: Path) -> None:
    (tmp_path / "raw").mkdir()
    (tmp_path / "raw" / "good.bin").write_bytes(b"good")
    (tmp_path / "raw" / "changed.bin").write_bytes(b"changed")
    (tmp_path / "raw" / "new.bin").write_bytes(b"new")
    manifest = _manifest(
        [
            {"path": "raw/good.bin", "sha256": hashlib.sha256(b"good").hexdigest()},
            {"path": "raw/changed.bin", "sha256": hashlib.sha256(b"original").hexdigest()},
            {"path": "raw/new.bin"},
            {"path": "raw/absent.bin", "sha256": "0" * 64},
        ]
    )
    statuses = {c.path: c.status for c in verify_manifest(manifest, tmp_path)}
    assert statuses == {
        "raw/good.bin": FileStatus.OK,
        "raw/changed.bin": FileStatus.MISMATCH,
        "raw/new.bin": FileStatus.UNPINNED,
        "raw/absent.bin": FileStatus.MISSING,
    }


def test_pin_fills_only_unpinned_files_and_round_trips(tmp_path: Path) -> None:
    (tmp_path / "a.bin").write_bytes(b"alpha")
    manifest = _manifest(
        [{"path": "a.bin"}, {"path": "b.bin"}, {"path": "c.bin", "sha256": "f" * 64}]
    )
    pinned = pin_manifest(manifest, tmp_path)
    assert pinned.files[0].sha256 == hashlib.sha256(b"alpha").hexdigest()
    assert pinned.files[0].bytes == 5
    assert pinned.files[1].sha256 is None  # not downloaded
    assert pinned.files[2].sha256 == "f" * 64  # never overwritten

    path = tmp_path / "demo.yaml"
    dump_manifest(pinned, path)
    assert load_manifest(path) == pinned
    assert manifest_digest(load_manifest(path)) == manifest_digest(pinned)
    assert manifest_digest(pinned) != manifest_digest(manifest)


@pytest.mark.parametrize(
    "entry",
    [
        {"path": "../outside.bin"},
        {"path": "C:/absolute.bin" if Path("C:/").is_absolute() else "/absolute.bin"},
        {"path": "raw/x.bin", "sha256": "not-a-digest"},
        {"path": "raw/x.bin", "unexpected": True},
    ],
)
def test_rejects_unsafe_or_malformed_entries(entry: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        _manifest([entry])


def test_pin_in_place_keeps_comments_and_existing_pins(tmp_path: Path) -> None:
    from moodmusic_ml.manifests import pin_manifest_file

    (tmp_path / "raw").mkdir()
    (tmp_path / "raw" / "a.bin").write_bytes(b"alpha")
    path = tmp_path / "demo.yaml"
    path.write_text(
        "name: demo  # inline comment\n"
        'version: "1"\n'
        "source_url: https://example.org/demo\n"
        "license: CC BY 4.0\n"
        "commercial_use: true\n"
        "files:\n"
        "  # explains file a\n"
        "  - path: raw/a.bin\n"
        "    sha256: null\n"
        "  - path: raw/not-downloaded.bin\n"
        "    sha256: null\n"
        "  - path: raw/already.bin\n"
        f'    sha256: "{"e" * 64}"\n',
        encoding="utf-8",
    )
    pinned = pin_manifest_file(path, tmp_path)
    text = path.read_text(encoding="utf-8")
    assert "# explains file a" in text
    assert "# inline comment" in text
    assert f'sha256: "{hashlib.sha256(b"alpha").hexdigest()}"' in text
    assert "bytes: 5" in text
    assert pinned.files[1].sha256 is None
    assert pinned.files[2].sha256 == "e" * 64
    assert load_manifest(path) == pinned
