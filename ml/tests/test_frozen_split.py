"""The committed DEAM split must never change: results are only comparable on the same songs.

If this fails, restore ``data/splits/deam`` from git. Update the hashes only together with a new
dataset version, and record it in docs/experiments/EXP-B1.md.
"""

import hashlib
import json
from pathlib import Path

import pytest

from moodmusic_ml.mer.splits import read_ids

SPLIT_DIR = Path(__file__).parents[2] / "data" / "splits" / "deam"


def _digest(ids: list[int]) -> str:
    return hashlib.sha256(",".join(map(str, ids)).encode()).hexdigest()


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("test_ids.txt", "fc030361585979d2e54a71b7d57d48a4311e5b465debd7a515043d913f6908e9"),
        ("dev_ids.txt", "0b3850e2f28f7309f95bfc2cfab20c093780fd7f0aff3247725665488300dffc"),
    ],
)
def test_ids_are_unchanged(name: str, expected: str) -> None:
    assert _digest(read_ids(SPLIT_DIR / name)) == expected


def test_split_is_complete_and_disjoint() -> None:
    test_ids, dev_ids = (read_ids(SPLIT_DIR / f"{part}_ids.txt") for part in ("test", "dev"))
    info = json.loads((SPLIT_DIR / "split.json").read_text(encoding="utf-8"))
    assert not set(test_ids) & set(dev_ids)
    assert len(set(test_ids)) == info["test_size"] == 258
    assert len(set(dev_ids)) == info["dev_size"] == 1544
