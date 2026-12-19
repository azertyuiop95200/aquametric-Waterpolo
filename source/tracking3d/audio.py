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


def whistles(x, sr, tonal_min=25.0, f_lo=3300.0, f_hi=5000.0, min_s=0.1, merge_s=1.0):
    """Coups de sifflet : son quasi pur et fort entre 3,3 et 5 kHz (≈ 4,2 kHz sur GWP–CNM).
    Renvoie (temps des sifflets en s, temps de la sirène de fin ou None).
    Sirène / klaxon de fin de période : son tenu ≥ 1 s, plus grave (2 à 3,3 kHz)."""
    from numpy.lib.stride_tricks import sliding_window_view
    N, H = 1024, 256
    out_t, peaks, tonal, fpk = [], [], [], []
    f = np.fft.rfftfreq(N, 1 / sr)
    band = (f > 2000) & (f < f_hi)
    win = np.hanning(N).astype(np.float32)
    step = 4096 * H
    for s0 in range(0, max(1, len(x) - N), step):
        seg = x[s0:s0 + step + N]
        if len(seg) < N:
            break
        fr = sliding_window_view(seg, N)[::H] * win
        S = np.abs(np.fft.rfft(fr, axis=1))[:, band]
        peaks.append(S.max(1))
        tonal.append(S.max(1) / (np.median(S, 1) + 1e-6))
        fpk.append(f[band][S.argmax(1)])
    peak, tonal, fpk = np.concatenate(peaks), np.concatenate(tonal), np.concatenate(fpk)
    t = np.arange(len(peak)) * H / sr
    dt = H / sr
    loud = peak > np.percentile(peak, 93)

    def runs(m):
        i, res = 0, []
        while i < len(m):
            if m[i]:
                j = i
                while j < len(m) and (m[j] or (j + 3 < len(m) and m[j + 1:j + 4].any())):
                    j += 1
                res.append((i, j))
                i = j
            else:
                i += 1
        return res

    W = []
    for i, j in runs((tonal > tonal_min) & loud & (fpk > f_lo)):
        if (j - i) * dt >= min_s and (not W or t[i] - W[-1] >= merge_s):
            W.append(float(t[i]))
    horn = None
    for i, j in runs((tonal > tonal_min) & loud & (fpk > 2000) & (fpk <= f_lo)):
        if (j - i) * dt >= 1.0:
            horn = float(t[i])
    return W, horn
