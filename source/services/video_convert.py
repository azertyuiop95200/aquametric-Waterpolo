"""Conversion des vidéos importées en .mkv / .avi (et formats proches) en .mp4 lisible (P2-119).

Le rapport lit la vidéo dans le navigateur (balise ``<video>``) : un .mkv ou un .avi n'y est pas lisible de façon
fiable. À l'import, ces fichiers sont donc :

* **remuxés** sans perte (``-c copy``) dans un conteneur MP4 quand leurs flux sont déjà lisibles dans un navigateur
  (H.264 / HEVC / VP9 / AV1 ; AAC / MP3 / Opus) — rapide, aucune perte de qualité ;
* sinon **réencodés** en H.264 + AAC (``-preset veryfast``).

Le fichier d'origine n'est supprimé qu'après une conversion vérifiée (durée lue par ffprobe) ; en cas d'échec,
:class:`VideoConvertError` porte un message en français affichable tel quel.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

CONVERT_EXTENSIONS = {".mkv", ".avi", ".wmv", ".flv", ".mpg", ".mpeg", ".ts", ".mts", ".m2ts", ".3gp"}
MP4_VIDEO_CODECS = {"h264", "hevc", "vp9", "av1"}
MP4_AUDIO_CODECS = {"aac", "mp3", "opus"}
PROGRESS_INTERVAL_S = 2.0


class VideoConvertError(RuntimeError):
    pass


def needs_conversion(path: Path | str) -> bool:
    return Path(path).suffix.lower() in CONVERT_EXTENSIONS


def _tool(name: str) -> str:
    exe = shutil.which(name)
    if not exe and name == "ffmpeg":
        try:
            import imageio_ffmpeg
            exe = imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:  # pragma: no cover - dépend de l'installation
            exe = ""
    if not exe:
        raise VideoConvertError(f"{name} est indisponible : impossible de convertir la vidéo en .mp4.")
    return exe


def probe_streams(path: Path) -> dict:
    """Codecs et durée (ffprobe). ``{}`` si le fichier n'est pas lisible."""
    try:
        out = subprocess.run([_tool("ffprobe"), "-v", "error", "-show_entries",
                              "stream=codec_type,codec_name:format=duration", "-of", "json", str(path)],
                             capture_output=True, text=True, timeout=120)
    except (subprocess.TimeoutExpired, OSError):
        return {}
    if out.returncode != 0:
        return {}
    try:
        data = json.loads(out.stdout or "{}")
    except ValueError:
        return {}
    streams = data.get("streams") or []
    video = next((s.get("codec_name") for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s.get("codec_name") for s in streams if s.get("codec_type") == "audio"), None)
    try:
        duration = float((data.get("format") or {}).get("duration") or 0)
    except (TypeError, ValueError):
        duration = 0.0
    return {"video": video, "audio": audio, "duration": duration}


def _run(cmd: list[str], timeout: float, duration: float = 0.0, progress=None) -> bool:
    """Lance ffmpeg ; avec ``progress`` (fonction recevant une fraction 0–1) et une durée connue, la progression est
    lue sur ``-progress pipe:1`` (P2-123 : un réencodage d'un match entier prend plusieurs minutes)."""
    if not progress or duration <= 0:
        try:
            subprocess.run(cmd, capture_output=True, timeout=timeout, check=True)
            return True
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError):
            return False
    import threading
    import time
    full = [*cmd[:-1], "-progress", "pipe:1", "-nostats", cmd[-1]]
    try:
        proc = subprocess.Popen(full, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    except OSError:
        return False
    killer = threading.Timer(timeout, proc.kill)
    killer.start()
    last = time.monotonic()
    try:
        for line in proc.stdout:
            key, _, value = line.strip().partition("=")
            if key in ("out_time_us", "out_time_ms") and value.isdigit():
                now = time.monotonic()
                if now - last >= PROGRESS_INTERVAL_S:
                    last = now
                    try:
                        progress(min(0.99, int(value) / 1e6 / duration))
                    except Exception:  # la progression ne doit jamais casser la conversion
                        pass
        return proc.wait() == 0
    finally:
        killer.cancel()
        if proc.poll() is None:
            proc.kill()


def convert_to_mp4(source: Path, *, timeout: float = 3600, remove_source: bool = True,
                   progress=None) -> tuple[Path, str]:
    """Convertit ``source`` en ``<même nom>.mp4`` ; renvoie (chemin écrit, « remux » ou « reencode »).

    ``progress(fraction)`` : appelé pendant le réencodage (au plus toutes les 2 s), pour afficher un pourcentage."""
    source = Path(source)
    info = probe_streams(source)
    if not info.get("video"):
        raise VideoConvertError(f"le fichier « {source.suffix} » ne contient pas de piste vidéo lisible.")
    target = source.with_suffix(".mp4")
    if target.exists():
        target = source.with_name(source.stem + "_conv.mp4")
    ffmpeg = _tool("ffmpeg")
    base = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(source), "-map", "0:v:0", "-map", "0:a:0?",
            "-sn", "-dn"]
    method = ""
    if info["video"] in MP4_VIDEO_CODECS:
        audio = ["-c:a", "copy"] if (info.get("audio") in MP4_AUDIO_CODECS or not info.get("audio")) else \
            ["-c:a", "aac", "-b:a", "128k"]
        tag = ["-tag:v", "hvc1"] if info["video"] == "hevc" else []
        if _run([*base, "-c:v", "copy", *tag, *audio, "-movflags", "+faststart", str(target)], timeout):
            method = "remux"
    if not method:
        if _run([*base, "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
                 "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(target)], timeout,
                float(info.get("duration") or 0), progress):
            method = "reencode"
    written = probe_streams(target) if method else {}
    expected = float(info.get("duration") or 0)
    if not written.get("video") or (expected > 1 and float(written.get("duration") or 0) < expected * 0.97 - 1):
        target.unlink(missing_ok=True)
        raise VideoConvertError(f"conversion du fichier « {source.suffix} » en .mp4 impossible "
                                "(fichier endommagé ou codec non pris en charge) : exporte-le en .mp4 puis réimporte-le.")
    if remove_source:
        source.unlink(missing_ok=True)
    return target, method
