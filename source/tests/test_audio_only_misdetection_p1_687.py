"""P1-687 : octets quelconques que ffmpeg « devine » comme du son avec un score faible.

Constaté passage 376/377 : `test_tracking_unreadable_video_p1_350` échouait parfois dans la suite complète, car un
fichier de 4 096 octets aléatoires (environ 1 sur 4 000) est lu par ffmpeg comme « ea_cdata » (son ADPCM) avec
l'avertissement « detected only with low score of 12, misdetection possible! ». L'import était alors refusé avec
« ne contient que du son », message faux pour un fichier simplement illisible.
"""
import subprocess
from pathlib import Path

import services.video_parts as video_parts

MISDETECTED = (
    "[ea_cdata @ 0x55] Format ea_cdata detected only with low score of 12, misdetection possible!\n"
    "[aist#0:0/adpcm_ea_xas @ 0x55] Guessed Channel Layout: mono\n"
    "Input #0, ea_cdata, from 'f.mp4':\n"
    "  Duration: N/A, start: 0.000000, bitrate: N/A\n"
    "  Stream #0:0: Audio: adpcm_ea_xas, 3366 Hz, 1 channels, s16p\n"
)
REAL_AUDIO = (
    "Input #0, mp3, from 'a.mp3':\n"
    "  Duration: 00:00:02.04, start: 0.025057, bitrate: 32 kb/s\n"
    "  Stream #0:0: Audio: mp3 (mp3float), 44100 Hz, mono, fltp, 32 kb/s\n"
)


def _fake(stderr):
    def run(cmd, **kw):
        return subprocess.CompletedProcess(cmd, 1, stdout="", stderr=stderr)
    return run


def test_low_score_guess_is_not_audio_only(monkeypatch, tmp_path):
    monkeypatch.setattr(video_parts, "_ffmpeg", lambda: "ffmpeg")
    monkeypatch.setattr(video_parts.subprocess, "run", _fake(MISDETECTED))
    assert video_parts.audio_only(tmp_path / "f.mp4") is False


def test_real_audio_still_detected(monkeypatch, tmp_path):
    monkeypatch.setattr(video_parts, "_ffmpeg", lambda: "ffmpeg")
    monkeypatch.setattr(video_parts.subprocess, "run", _fake(REAL_AUDIO))
    assert video_parts.audio_only(tmp_path / "a.mp3") is True
