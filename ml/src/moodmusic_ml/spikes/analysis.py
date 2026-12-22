"""Spike B: audio analysis sanity and throughput (DEVELOPMENT_ROADMAP.md item 0.9).

Analyses local audio files that we are permitted to analyse (CC-licensed demo files, or research
audio under its terms). It measures seconds per track and sanity-checks tempo, key and loudness
against the ML_STRATEGY.md section 4 definitions. It is not the M3 feature pipeline.
"""

from __future__ import annotations

import statistics
import time
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np

from moodmusic_ml.audio.key import estimate_key

AUDIO_SUFFIXES = frozenset({".mp3", ".wav", ".flac", ".ogg", ".oga", ".aiff", ".aif"})
DEFAULT_SAMPLE_RATE = 22050


@dataclass(frozen=True, slots=True)
class TrackAnalysis:
    file: str
    duration_s: float
    tempo_bpm: float
    key: str
    key_confidence: float
    loudness_lufs: float | None
    decode_s: float
    total_s: float


def analyse_file(path: Path, *, sample_rate: int = DEFAULT_SAMPLE_RATE) -> TrackAnalysis:
    import librosa  # heavy import, deferred so the CLI starts fast
    import pyloudnorm

    started = time.perf_counter()
    y, sr = librosa.load(path, sr=sample_rate, mono=True)
    decoded = time.perf_counter()
    duration = len(y) / sr
    if duration < 3.0:
        raise ValueError(f"{path.name}: too short to analyse ({duration:.1f} s)")

    onset_envelope = librosa.onset.onset_strength(y=y, sr=sr)
    tempo = float(np.atleast_1d(librosa.feature.tempo(onset_envelope=onset_envelope, sr=sr))[0])
    chroma = librosa.feature.chroma_cqt(y=y, sr=sr)
    key = estimate_key(chroma.mean(axis=1))
    loudness = float(pyloudnorm.Meter(sr).integrated_loudness(y.astype(np.float64)))

    return TrackAnalysis(
        file=path.name,
        duration_s=round(duration, 2),
        tempo_bpm=round(tempo, 1),
        key=key.label,
        key_confidence=key.confidence,
        loudness_lufs=round(loudness, 2) if np.isfinite(loudness) else None,
        decode_s=round(decoded - started, 3),
        total_s=round(time.perf_counter() - started, 3),
    )


def find_audio(root: Path, *, limit: int | None = None) -> list[Path]:
    files = sorted(p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in AUDIO_SUFFIXES)
    return files[:limit] if limit else files


def throughput_summary(results: Sequence[TrackAnalysis], *, catalogue_size: int) -> dict[str, Any]:
    """Seconds per track and the projected single-process hours for the catalogue seed."""
    if not results:
        return {"tracks": 0}
    totals = sorted(r.total_s for r in results)
    mean_s = statistics.fmean(totals)
    return {
        "tracks": len(results),
        "seconds_per_track": {
            "mean": round(mean_s, 3),
            "median": round(statistics.median(totals), 3),
            "p95": totals[min(len(totals) - 1, round(0.95 * (len(totals) - 1)))],
        },
        "audio_seconds_per_wall_second": round(sum(r.duration_s for r in results) / sum(totals), 1),
        "catalogue_size": catalogue_size,
        "projected_hours_single_process": round(mean_s * catalogue_size / 3600, 2),
        "tempo_bpm_range": [min(r.tempo_bpm for r in results), max(r.tempo_bpm for r in results)],
        "keys": dict(
            sorted(
                {k: sum(1 for r in results if r.key == k) for k in {r.key for r in results}}.items()
            )
        ),
    }


def as_rows(results: Sequence[TrackAnalysis]) -> list[dict[str, Any]]:
    return [asdict(r) for r in results]
