"""P1-831 : analyse d'une vidéo 1080p sous la mémoire de l'hébergement gratuit (512 Mo) : 559 -> 359 Mo mesurés."""
import os
import shutil
import subprocess

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")

import pytest

from services import media


@pytest.fixture(autouse=True)
def _neutral(monkeypatch):
    for name in ("AQUAMETRIC_SMALL_SERVER", "WEB_DEMO_MODE"):
        monkeypatch.delenv(name, raising=False)


@pytest.mark.parametrize("memory, demo, forced, expected", [
    (512, None, None, True),       # conteneur gratuit
    (8192, "1", None, False),      # grand serveur, même en démonstration
    (None, None, None, False),     # ordinateur : aucun changement
    (None, "1", None, True),       # en ligne, limite inconnue
    (None, "1", "0", False), (8192, None, "1", True)])
def test_small_server_detection(monkeypatch, memory, demo, forced, expected):
    monkeypatch.setattr(media, "server_memory_mb", lambda: memory)
    if demo:
        monkeypatch.setenv("WEB_DEMO_MODE", demo)
    if forced:
        monkeypatch.setenv("AQUAMETRIC_SMALL_SERVER", forced)
    assert media.small_server() is expected
    assert media.encoder_threads() == (["-threads", "2"] if expected else [])


@pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")), reason="ffmpeg absent")
def test_clip_is_reduced_only_on_a_small_server(monkeypatch, tmp_path):
    source = tmp_path / "hd.mp4"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=1920x1080:r=10:d=3", "-c:v",
                    "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(source)], check=True)

    def width(path):
        return subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                               "-of", "csv=p=0", str(path)], capture_output=True, text=True, check=True).stdout.strip()
    sizes = {}
    for forced in ("1", "0"):
        monkeypatch.setenv("AQUAMETRIC_SMALL_SERVER", forced)
        clip = media.create_clip(source, tmp_path, 1.5, before=1, after=1)
        sizes[forced] = width(tmp_path / clip.filename)
        assert clip.end_second - clip.start_second == pytest.approx(2.0, abs=0.2)
    assert sizes == {"1": "1280,720", "0": "1920,1080"}
    monkeypatch.setenv("AQUAMETRIC_SMALL_SERVER", "1")  # petite vidéo : jamais agrandie
    small = media.create_clip(tmp_path / clip.filename, tmp_path, 1, before=1, after=1)
    assert width(tmp_path / small.filename) == "1280,720"


def test_release_memory_never_fails(monkeypatch):
    media.release_memory()

    def absent(_name):
        raise OSError("pas de glibc")
    monkeypatch.setattr(media.ctypes, "CDLL", absent)
    media.release_memory()
