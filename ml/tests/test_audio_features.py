"""F1 on synthetic signals whose answers are known (ML_STRATEGY.md section 4.7)."""

import math

import numpy as np
import pytest

from moodmusic_ml.audio.features import SAMPLE_RATE, extract_f1, load_audio

SECONDS = 8
TIME = np.arange(SECONDS * SAMPLE_RATE) / SAMPLE_RATE


def _sine(frequency: float, amplitude: float = 0.5) -> np.ndarray:
    return (amplitude * np.sin(2 * np.pi * frequency * TIME)).astype(np.float32)


def _clicks(bpm: float) -> np.ndarray:
    y = np.zeros_like(TIME, dtype=np.float32)
    burst = np.exp(-np.linspace(0, 8, 441)) * np.sin(2 * np.pi * 1500 * TIME[:441])
    for start in np.arange(0.1, SECONDS - 0.1, 60 / bpm):
        i = int(start * SAMPLE_RATE)
        y[i : i + 441] += 0.8 * burst
    return y


@pytest.fixture(scope="module")
def noise() -> dict[str, float]:
    return extract_f1(np.random.default_rng(1).normal(0, 0.1, len(TIME)).astype(np.float32))


@pytest.fixture(scope="module")
def tone() -> dict[str, float]:
    return extract_f1(_sine(440))


def test_layout_is_complete_and_stable(tone: dict[str, float], noise: dict[str, float]) -> None:
    # MFCC 40, delta 40, chroma 24, contrast 14, six single descriptors plus flux 14, scalars 4
    assert len(tone) == 40 + 40 + 24 + 14 + 14 + 4
    assert list(tone) == list(noise)


def test_pure_tone(tone: dict[str, float]) -> None:
    assert tone["centroid_mean"] == pytest.approx(440, rel=0.1)
    assert tone["flatness_mean"] < 0.01
    assert tone["zcr_mean"] == pytest.approx(2 * 440 / SAMPLE_RATE, rel=0.05)
    assert tone["rms_mean"] == pytest.approx(0.5 / math.sqrt(2), rel=0.1)
    strongest = max(range(1, 13), key=lambda i: tone[f"chroma_{i:02d}_mean"])
    assert strongest == 10  # C = 1, so A = 10


def test_noise_is_flatter_and_brighter_than_a_tone(
    tone: dict[str, float], noise: dict[str, float]
) -> None:
    assert noise["flatness_mean"] > 0.4 > tone["flatness_mean"]
    assert noise["centroid_mean"] == pytest.approx(SAMPLE_RATE / 4, rel=0.1)


@pytest.mark.parametrize("bpm", [90, 120])
def test_clicks_give_tempo_and_onset_rate(bpm: int) -> None:
    features = extract_f1(_clicks(bpm))
    assert features["tempo_bpm"] == pytest.approx(bpm, rel=0.04)
    assert features["onset_rate"] == pytest.approx(bpm / 60, rel=0.15)


def test_halving_the_amplitude_lowers_loudness_by_6_db() -> None:
    loud, quiet = extract_f1(_sine(440, 0.5)), extract_f1(_sine(440, 0.25))
    assert loud["loudness_lufs"] - quiet["loudness_lufs"] == pytest.approx(6.02, abs=0.05)


def test_mode_sign_separates_major_from_minor() -> None:
    major = sum(_sine(f, 0.15) for f in (130.81, 261.63, 329.63, 392.00))
    minor = sum(_sine(f, 0.15) for f in (110.00, 220.00, 261.63, 329.63))
    assert (
        extract_f1(np.asarray(major))["mode_signed"]
        > 0
        > extract_f1(np.asarray(minor))["mode_signed"]
    )


def test_silence_is_undefined_not_zero_loudness() -> None:
    silent = extract_f1(np.zeros(5 * SAMPLE_RATE, dtype=np.float32))
    assert math.isnan(silent["loudness_lufs"])
    assert silent["mode_signed"] == 0.0
    with pytest.raises(ValueError, match="too short"):
        extract_f1(np.zeros(SAMPLE_RATE, dtype=np.float32))


def test_loading_resamples_downmixes_and_trims(tmp_path) -> None:  # type: ignore[no-untyped-def]
    import soundfile

    rate = 44100
    t = np.arange(4 * rate) / rate
    sound = 0.5 * np.sin(2 * np.pi * 440 * t)
    padded = np.concatenate([np.zeros(2 * rate), sound, np.zeros(rate)])
    path = tmp_path / "stereo.wav"
    soundfile.write(path, np.column_stack([padded, padded]), rate)
    y = load_audio(path)
    assert y.ndim == 1
    assert len(y) / SAMPLE_RATE == pytest.approx(4.0, abs=0.15)
