"""Un long coup de sifflet (exclusion ~1,2 s) reste UN candidat (P2-71)."""
import numpy as np

from services import audio_whistle


def _tone(sr, seconds, hz, amp=0.3):
    t = np.arange(int(sr * seconds)) / sr
    return (amp * np.sin(2 * np.pi * hz * t)).astype(np.float32)


def test_long_whistle_is_one_candidate_and_two_whistles_are_two(monkeypatch):
    sr = 16000
    silence = np.zeros(sr * 2, dtype=np.float32)
    # Amplitude décroissante : la meilleure fenêtre est au début du sifflet.
    long_whistle = _tone(sr, 1.2, 3500) * np.linspace(1.0, 0.5, int(sr * 1.2)).astype(np.float32)
    audio = np.concatenate([silence, long_whistle, silence, _tone(sr, 0.3, 3500), silence])
    monkeypatch.setattr(audio_whistle, "_pcm_from_video", lambda path, sample_rate=16000: audio)
    found = audio_whistle.detect_whistle_candidates("unused.mp4", sample_rate=sr)
    assert len(found) == 2
    assert 1.8 <= found[0].second <= 3.3
    assert found[0].duration_hint >= 1.0
    assert 5.0 <= found[1].second <= 5.6
