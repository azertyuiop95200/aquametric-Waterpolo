"""P1-387 : parties vidéo de même encodage image mais de fréquence d'échantillonnage du son différente.

La copie de flux garde un seul format son pour tout le fichier : la partie à 44,1 kHz jointe à une partie à 48 kHz
était relue trop vite (son raccourci, sifflets de la partie 2 décalés dans le temps). Elle doit être réencodée.
"""
import shutil
import subprocess

import pytest

from services.video_parts import _audio_duration, _audio_format, concat_parts

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="ffmpeg requis")


def _clip(path, seconds, rate):
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                    f"testsrc=size=320x180:rate=15:duration={seconds}", "-f", "lavfi", "-i",
                    f"sine=frequency=1000:sample_rate={rate}:duration={seconds}", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", "-ar", str(rate), "-shortest", str(path)], check=True)
    return path


def test_audio_format_is_read(tmp_path):
    a = _clip(tmp_path / "a.mp4", 1, 44100)
    assert _audio_format(a)[:2] == ("aac", "44100")
    assert _audio_format(tmp_path / "absent.mp4") == ()


def test_part_with_other_sample_rate_is_reencoded_with_full_sound(tmp_path):
    a = _clip(tmp_path / "q1.mp4", 10, 48000)
    b = _clip(tmp_path / "q2.mp4", 10, 44100)
    out = tmp_path / "match.mp4"
    manifest = concat_parts([a, b], out, names=["Q1.mp4", "Q2.mp4"])
    assert manifest["method"] == "reencode"
    sound = _audio_duration(out.with_name(manifest["file"]))
    assert sound is not None and abs(sound - 20.0) < 0.3, sound


def test_same_sound_format_is_still_copied(tmp_path):
    a = _clip(tmp_path / "q1.mp4", 3, 48000)
    b = _clip(tmp_path / "q2.mp4", 3, 48000)
    manifest = concat_parts([a, b], tmp_path / "match.mp4", names=["Q1.mp4", "Q2.mp4"])
    assert manifest["method"] == "copy"
