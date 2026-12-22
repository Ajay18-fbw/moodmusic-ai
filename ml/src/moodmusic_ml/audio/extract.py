"""Extract F1 for a folder of recordings, in parallel, into a content-addressed cache."""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from moodmusic_ml.audio import features as f1


@dataclass(frozen=True, slots=True)
class Extraction:
    song_id: int
    features: dict[str, float] | None
    seconds: float
    error: str | None = None


def cache_key(manifest_digest: str | None) -> str:
    """Changes with the raw data, the feature definitions or the analysis settings."""
    settings = {
        "feature_set": f1.FEATURE_SET,
        "sample_rate": f1.SAMPLE_RATE,
        "n_fft": f1.N_FFT,
        "hop": f1.HOP,
        "trim_db": f1.TRIM_DB,
        "max_seconds": f1.MAX_SECONDS,
        "manifest": manifest_digest,
    }
    return hashlib.sha256(json.dumps(settings, sort_keys=True).encode()).hexdigest()[:12]


def songs_in(folder: Path) -> dict[int, Path]:
    """DEAM names each recording ``<song id>.mp3``."""
    songs = {int(p.stem): p for p in folder.rglob("*.mp3") if p.stem.isdigit()}
    if not songs:
        raise FileNotFoundError(f"no <song id>.mp3 files under {folder}")
    return dict(sorted(songs.items()))


def extract_one(song_id: int, path: Path) -> Extraction:
    started = time.perf_counter()
    try:
        features = f1.extract_f1(f1.load_audio(path))
    except Exception as error:  # one unreadable file must not stop the run; it is reported
        reason = f"{type(error).__name__}: {error}"
        return Extraction(song_id, None, time.perf_counter() - started, reason)
    return Extraction(song_id, features, time.perf_counter() - started)


def extract_all(songs: dict[int, Path], *, workers: int) -> list[Extraction]:
    from joblib import Parallel, delayed

    # joblib limits each worker to its share of threads, so BLAS does not oversubscribe the CPU.
    results: list[Extraction] = Parallel(n_jobs=workers, verbose=1)(
        delayed(extract_one)(song_id, path) for song_id, path in songs.items()
    )
    return results


def to_frame(results: Sequence[Extraction]) -> pd.DataFrame:
    rows = [{"song_id": r.song_id, **r.features} for r in results if r.features is not None]
    return pd.DataFrame(rows).sort_values("song_id").reset_index(drop=True)
