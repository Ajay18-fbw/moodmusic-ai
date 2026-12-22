"""Grouped, approximately stratified splits (ML_STRATEGY.md section 5.6).

The hold-out test set groups songs by artist (no artist appears on both sides) and is
approximately stratified by quadrant. ``StratifiedGroupKFold`` with k = round(1 / fraction)
gives both properties; the first fold is the test set, so a 0.15 request yields 1/7, about 14.3%.
The test IDs are written once and then frozen: they are used once per model family, at the end.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.model_selection import GroupKFold, StratifiedGroupKFold

DEFAULT_SEED = 20261221
TEST_IDS_FILE = "test_ids.txt"
DEV_IDS_FILE = "dev_ids.txt"
SPLIT_INFO_FILE = "split.json"


@dataclass(frozen=True, slots=True)
class HoldoutSplit:
    dev_ids: tuple[int, ...]
    test_ids: tuple[int, ...]
    seed: int
    n_splits: int
    info: dict[str, Any] = field(default_factory=dict)


def grouped_holdout(
    ids: Sequence[int],
    groups: Sequence[str],
    strata: Sequence[str],
    *,
    test_fraction: float = 0.15,
    seed: int = DEFAULT_SEED,
) -> HoldoutSplit:
    if not 0.0 < test_fraction < 0.5:
        raise ValueError("test_fraction must be in (0, 0.5)")
    if not len(ids) == len(groups) == len(strata):
        raise ValueError("ids, groups and strata must have the same length")
    if len(set(ids)) != len(ids):
        raise ValueError("ids must be unique")

    n_splits = max(2, round(1.0 / test_fraction))
    splitter = StratifiedGroupKFold(n_splits=n_splits, shuffle=True, random_state=seed)
    dev_index, test_index = next(
        splitter.split(np.zeros(len(ids)), np.asarray(strata), np.asarray(groups))
    )
    id_array = np.asarray(ids)
    strata_array = np.asarray(strata)
    groups_array = np.asarray(groups)
    info = {
        "requested_test_fraction": test_fraction,
        "actual_test_fraction": round(len(test_index) / len(ids), 4),
        "dev_size": len(dev_index),
        "test_size": len(test_index),
        "dev_groups": len(set(groups_array[dev_index])),
        "test_groups": len(set(groups_array[test_index])),
        "dev_strata": dict(sorted(Counter(strata_array[dev_index].tolist()).items())),
        "test_strata": dict(sorted(Counter(strata_array[test_index].tolist()).items())),
    }
    return HoldoutSplit(
        dev_ids=tuple(sorted(int(i) for i in id_array[dev_index])),
        test_ids=tuple(sorted(int(i) for i in id_array[test_index])),
        seed=seed,
        n_splits=n_splits,
        info=info,
    )


def dev_folds(
    ids: Sequence[int], groups: Sequence[str], *, n_splits: int = 5, seed: int = DEFAULT_SEED
) -> list[tuple[list[int], list[int]]]:
    """Artist-grouped K folds over the development set, as (train_ids, validation_ids)."""
    splitter = GroupKFold(n_splits=n_splits, shuffle=True, random_state=seed)
    id_array = np.asarray(ids)
    return [
        (id_array[train].tolist(), id_array[validation].tolist())
        for train, validation in splitter.split(np.zeros(len(ids)), groups=np.asarray(groups))
    ]


def write_split(split: HoldoutSplit, out_dir: Path, *, extra: dict[str, Any], force: bool) -> None:
    test_path = out_dir / TEST_IDS_FILE
    if test_path.exists() and not force:
        raise FileExistsError(
            f"{test_path} exists. The test split is frozen; pass --force only for a new dataset version."
        )
    out_dir.mkdir(parents=True, exist_ok=True)
    test_path.write_text("".join(f"{i}\n" for i in split.test_ids), encoding="utf-8", newline="\n")
    (out_dir / DEV_IDS_FILE).write_text(
        "".join(f"{i}\n" for i in split.dev_ids), encoding="utf-8", newline="\n"
    )
    summary = {"seed": split.seed, "n_splits": split.n_splits, **split.info, **extra}
    (out_dir / SPLIT_INFO_FILE).write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n"
    )


def read_ids(path: Path) -> list[int]:
    return [int(line) for line in path.read_text(encoding="utf-8").split() if line.strip()]
