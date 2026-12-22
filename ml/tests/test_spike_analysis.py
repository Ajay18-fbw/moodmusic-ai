from pathlib import Path

import numpy as np
import pytest

from moodmusic_ml.audio.key import KK_MAJOR, KK_MINOR, PITCH_CLASSES, estimate_key
from moodmusic_ml.spikes.analysis import TrackAnalysis, analyse_file, throughput_summary


@pytest.mark.parametrize("tonic", range(12))
@pytest.mark.parametrize(("mode", "profile"), [("major", KK_MAJOR), ("minor", KK_MINOR)])
def test_each_rotated_profile_is_recognised(tonic: int, mode: str, profile: np.ndarray) -> None:
    estimate = estimate_key(np.roll(profile, tonic))
    assert (estimate.tonic, estimate.mode) == (PITCH_CLASSES[tonic], mode)
    assert 0.0 < estimate.confidence <= 1.0


@pytest.mark.parametrize("bad", [np.ones(12), np.zeros(12), np.ones(11), np.array([np.nan] * 12)])
def test_undefined_key_inputs_raise(bad: np.ndarray) -> None:
    with pytest.raises(ValueError, match="chroma"):
        estimate_key(bad)


def _synthetic_track(
    path: Path, *, bpm: float = 120.0, seconds: float = 12.0, sr: int = 22050
) -> Path:
    """A C major triad under a click every beat: known tempo and key."""
    import soundfile

    t = np.arange(int(sr * seconds)) / sr
    tone = sum(0.15 * np.sin(2 * np.pi * f * t) for f in (261.63, 329.63, 392.00, 130.81))
    clicks = np.zeros_like(t)
    click_len = int(0.02 * sr)
    envelope = np.exp(-np.linspace(0, 8, click_len))
    burst = envelope * np.sin(2 * np.pi * 1500 * np.arange(click_len) / sr)
    for start in np.arange(0, seconds, 60.0 / bpm):
        i = int(start * sr)
        clicks[i : i + click_len] += 0.8 * burst[: len(clicks[i : i + click_len])]
    signal = tone + clicks
    soundfile.write(path, 0.9 * signal / np.max(np.abs(signal)), sr)
    return path


def test_synthetic_track_has_expected_tempo_key_and_loudness(tmp_path: Path) -> None:
    result = analyse_file(_synthetic_track(tmp_path / "click_c_major.wav"))
    assert result.tempo_bpm == pytest.approx(120, rel=0.04)
    assert result.key == "C major"
    assert result.loudness_lufs is not None
    assert -30 < result.loudness_lufs < 0
    assert result.duration_s == pytest.approx(12.0, abs=0.05)
    assert result.total_s >= result.decode_s > 0


def test_too_short_audio_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="too short"):
        analyse_file(_synthetic_track(tmp_path / "short.wav", seconds=1.0))


def test_throughput_projection() -> None:
    results = [
        TrackAnalysis(f"{i}.mp3", 200.0, 120.0, "C major", 0.1, -14.0, 0.5, float(s))
        for i, s in enumerate([2.0, 4.0, 6.0])
    ]
    summary = throughput_summary(results, catalogue_size=3600)
    assert summary["seconds_per_track"]["mean"] == 4.0
    assert summary["projected_hours_single_process"] == 4.0
    assert summary["audio_seconds_per_wall_second"] == 50.0
    assert throughput_summary([], catalogue_size=10) == {"tracks": 0}
