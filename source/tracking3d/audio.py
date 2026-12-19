"""R56 : piste son de la vidéo (coups de sifflet de l'arbitre).

Le sifflet d'arbitre est un son très aigu et presque pur (≈ 2,5 à 4,5 kHz, avec une modulation rapide due à la
bille), bien plus fort dans cette bande que le bruit du public ou de l'eau. On l'extrait de la vidéo avec le
ffmpeg fourni par imageio-ffmpeg (aucune installation)."""
from __future__ import annotations

import subprocess
import wave
from pathlib import Path

import numpy as np


def ffmpeg_exe():
    import shutil
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def extract_audio(video, out_wav, sr=16000):
    """Écrit la piste son en wav mono `sr` Hz ; renvoie le nombre d'échantillons."""
    cmd = [ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", "-i", str(video), "-vn", "-ac", "1",
           "-ar", str(int(sr)), "-acodec", "pcm_s16le", str(out_wav)]
    subprocess.run(cmd, check=True, timeout=600, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    with wave.open(str(out_wav), "rb") as w:
        return w.getnframes()


def read_wav(path):
    with wave.open(str(path), "rb") as w:
        sr = w.getframerate()
        x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
    return x, sr
