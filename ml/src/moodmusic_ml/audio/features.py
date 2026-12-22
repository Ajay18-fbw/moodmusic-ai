"""Feature set F1: handcrafted descriptors of one recording (ML_STRATEGY.md sections 4.3-5.4).

Everything is computed at 22,050 Hz with a 2048-sample window and a hop of 512. Frame-level
descriptors are summarised by their mean and standard deviation over time.
"""

from __future__ import annotations

import math
import warnings
from pathlib import Path

import numpy as np

from moodmusic_ml.audio.key import estimate_key

FEATURE_SET = "f1-v1"
"""Changes whenever a definition below changes: cached features are keyed by it."""

SAMPLE_RATE = 22050
N_FFT = 2048
HOP = 512
N_MFCC = 20
TRIM_DB = 60
MAX_SECONDS = 300
MIN_SECONDS = 3.0


def load_audio(path: Path) -> np.ndarray:
    """Mono, 22,050 Hz, without leading and trailing silence, at most 300 seconds."""
    import librosa

    y, _ = librosa.load(path, sr=SAMPLE_RATE, mono=True)
    trimmed, _ = librosa.effects.trim(y, top_db=TRIM_DB, frame_length=N_FFT, hop_length=HOP)
    return np.asarray(trimmed[: MAX_SECONDS * SAMPLE_RATE])


def _integrated_loudness(y: np.ndarray) -> float:
    import pyloudnorm

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        loudness = float(pyloudnorm.Meter(SAMPLE_RATE).integrated_loudness(y.astype(np.float64)))
    return loudness if math.isfinite(loudness) else math.nan


def _signed_mode(chroma: np.ndarray) -> float:
    """+confidence for major, -confidence for minor, 0 when the key is undefined."""
    try:
        key = estimate_key(chroma.mean(axis=1))
    except ValueError:
        return 0.0
    return key.confidence if key.mode == "major" else -key.confidence


def extract_f1(y: np.ndarray) -> dict[str, float]:
    """All F1 descriptors of a signal at ``SAMPLE_RATE``. Undefined values are NaN, never 0."""
    import librosa

    if len(y) < MIN_SECONDS * SAMPLE_RATE:
        raise ValueError(f"too short to analyse ({len(y) / SAMPLE_RATE:.1f} s)")

    magnitude = np.abs(librosa.stft(y, n_fft=N_FFT, hop_length=HOP))
    power = magnitude**2
    log_mel = librosa.power_to_db(librosa.feature.melspectrogram(S=power, sr=SAMPLE_RATE))
    mfcc = librosa.feature.mfcc(S=log_mel, sr=SAMPLE_RATE, n_mfcc=N_MFCC)
    chroma = librosa.feature.chroma_cqt(y=y, sr=SAMPLE_RATE, hop_length=HOP)
    onset_envelope = librosa.onset.onset_strength(S=log_mel, sr=SAMPLE_RATE, hop_length=HOP)
    onsets = librosa.onset.onset_detect(
        onset_envelope=onset_envelope, sr=SAMPLE_RATE, hop_length=HOP
    )
    tempo = librosa.feature.tempo(onset_envelope=onset_envelope, sr=SAMPLE_RATE, hop_length=HOP)

    frames: dict[str, np.ndarray] = {
        "mfcc": mfcc,
        "mfcc_delta": librosa.feature.delta(mfcc),
        "chroma": chroma,
        "contrast": librosa.feature.spectral_contrast(S=magnitude, sr=SAMPLE_RATE),
        "centroid": librosa.feature.spectral_centroid(S=magnitude, sr=SAMPLE_RATE),
        "bandwidth": librosa.feature.spectral_bandwidth(S=magnitude, sr=SAMPLE_RATE),
        "rolloff": librosa.feature.spectral_rolloff(S=magnitude, sr=SAMPLE_RATE),
        "flatness": librosa.feature.spectral_flatness(S=magnitude),
        "zcr": librosa.feature.zero_crossing_rate(y, frame_length=N_FFT, hop_length=HOP),
        "rms": librosa.feature.rms(y=y, frame_length=N_FFT, hop_length=HOP),
        "flux": onset_envelope[np.newaxis, :],
    }
    features: dict[str, float] = {}
    for name, values in frames.items():
        for index, row in enumerate(values):
            label = f"{name}_{index + 1:02d}" if len(values) > 1 else name
            features[f"{label}_mean"] = float(row.mean())
            features[f"{label}_std"] = float(row.std())
    features["onset_rate"] = len(onsets) / (len(y) / SAMPLE_RATE)
    features["tempo_bpm"] = float(np.atleast_1d(tempo)[0])
    features["loudness_lufs"] = _integrated_loudness(y)
    features["mode_signed"] = _signed_mode(chroma)
    return {name: value if math.isfinite(value) else math.nan for name, value in features.items()}
