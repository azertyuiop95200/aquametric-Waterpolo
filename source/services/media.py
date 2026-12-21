from __future__ import annotations

import ctypes
import gc
import os
import shutil
import subprocess
import uuid
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

SMALL_SERVER_MB = 1024
CLIP_MAX_WIDTH_SMALL_SERVER = 1280


@lru_cache(maxsize=1)
def server_memory_mb() -> int | None:
    """Mémoire accordée au conteneur (cgroup v2 puis v1), en Mo ; None = pas de limite connue."""
    for path in ("/sys/fs/cgroup/memory.max", "/sys/fs/cgroup/memory/memory.limit_in_bytes"):
        try:
            value = Path(path).read_text(encoding="ascii").strip()
        except OSError:
            continue
        if value.isdigit() and int(value) < 1 << 50:  # « max » / valeur géante = sans limite
            return int(value) // (1024 * 1024)
    return None


def small_server() -> bool:
    """P1-831 : serveur à petite mémoire (hébergement gratuit : 512 Mo). Une analyse 1080p y montait à ~560 Mo (Python
    + ffmpeg) : processus tué, site redémarré, base temporaire perdue. ``AQUAMETRIC_SMALL_SERVER`` = 1 / 0 force le choix ;
    sinon limite du conteneur, ou mode démonstration en ligne quand elle est inconnue."""
    forced = os.getenv("AQUAMETRIC_SMALL_SERVER", "").strip()
    if forced in {"0", "1"}:
        return forced == "1"
    memory = server_memory_mb()
    if memory is not None:
        return memory <= SMALL_SERVER_MB
    return os.getenv("WEB_DEMO_MODE", "0") == "1"


def encoder_threads() -> list[str]:
    """Options ffmpeg de l'encodeur. x264 prend sinon 1,5 fil par cœur VISIBLE (ceux de la machine hôte, pas ceux
    accordés au conteneur) et garde plusieurs images entières par fil. Ordinateur ou grand serveur : réglage d'origine."""
    return ["-threads", "2"] if small_server() else []


def shrink_filter() -> list[str]:
    """Vidéos dérivées (extraits, vidéo annotée) : 1280 de large au plus sur un petit serveur, inchangées ailleurs."""
    return ["-vf", f"scale='trunc(min({CLIP_MAX_WIDTH_SMALL_SERVER},iw)/2)*2':-2"] if small_server() else []


def tune_allocator() -> bool:
    """P1-833 : au démarrage d'un petit serveur, les images (6 Mo en 1080p) sont rendues au système dès leur libération
    au lieu d'être gardées par glibc dans une réserve par fil (Tracking 3D : -90 Mo). Sans effet ailleurs."""
    if not small_server():
        return False
    try:
        libc = ctypes.CDLL("libc.so.6")
        return bool(libc.mallopt(-8, 2) and libc.mallopt(-3, 1024 * 1024))  # M_ARENA_MAX, M_MMAP_THRESHOLD
    except (OSError, AttributeError):  # macOS, Windows, musl
        return False


def release_memory() -> None:
    """Rend au système la mémoire libérée par Python (images échantillonnées) : glibc la garde sinon pour toujours."""
    gc.collect()
    try:
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except (OSError, AttributeError):  # macOS, Windows, musl : rien à faire
        pass


class MediaGenerationError(RuntimeError):
    pass


@dataclass
class GeneratedMedia:
    filename: str
    mime_type: str
    start_second: float
    end_second: float


def ffmpeg_executable() -> str | None:
    system = shutil.which("ffmpeg")
    if system:
        return system
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def ffmpeg_available() -> bool:
    return ffmpeg_executable() is not None


def _run_ffmpeg(args: list[str], timeout: int = 180) -> None:
    executable = ffmpeg_executable()
    if not executable:
        raise MediaGenerationError("FFmpeg is not available on this server.")
    proc = subprocess.run(
        [executable, "-hide_banner", "-loglevel", "error", "-y",
         "-threads", "1", "-filter_threads", "1", "-filter_complex_threads", "1", *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=timeout,
    )
    if proc.returncode != 0:
        # P1-844 : fichier de sortie vide ou partiel jamais référencé en base (perdu sur le disque) : effacé.
        Path(args[-1]).unlink(missing_ok=True)
        message = (proc.stderr or "FFmpeg could not process this video.").strip()
        raise MediaGenerationError(message[-1200:])


def create_screenshot(video_path: Path, output_dir: Path, second: float) -> GeneratedMedia:
    output_dir.mkdir(parents=True, exist_ok=True)
    second = max(0.0, float(second))
    filename = f"shot_{uuid.uuid4().hex}.jpg"
    target = output_dir / filename
    _run_ffmpeg([
        "-ss", f"{second:.3f}",
        "-i", str(video_path),
        "-frames:v", "1",
        "-q:v", "2",
        str(target),
    ])
    if not target.exists() or target.stat().st_size == 0:
        raise MediaGenerationError("No screenshot was produced for this timestamp.")
    return GeneratedMedia(filename, "image/jpeg", second, second)


def create_clip(
    video_path: Path,
    output_dir: Path,
    second: float,
    before: float = 4.0,
    after: float = 6.0,
) -> GeneratedMedia:
    output_dir.mkdir(parents=True, exist_ok=True)
    second = max(0.0, float(second))
    before = min(max(float(before), 0.0), 30.0)
    after = min(max(float(after), 0.5), 45.0)
    start = max(0.0, second - before)
    duration = min(before + after, 60.0)
    end = start + duration
    filename = f"clip_{uuid.uuid4().hex}.mp4"
    target = output_dir / filename
    # Petit serveur : extrait en 1280 de large au plus (la vidéo importée, elle, reste entière et lisible au même instant).
    _run_ffmpeg([
        "-ss", f"{start:.3f}",
        "-i", str(video_path),
        "-t", f"{duration:.3f}",
        "-map", "0:v:0",
        "-map", "0:a?",
        *shrink_filter(),
        "-c:v", "libx264",
        *encoder_threads(),
        "-preset", "veryfast",
        "-crf", "24",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac",
        "-b:a", "128k",
        "-movflags", "+faststart",
        str(target),
    ], timeout=300)
    if not target.exists() or target.stat().st_size == 0:
        raise MediaGenerationError("No video clip was produced for this timestamp.")
    # P1-324 : près de la fin de la vidéo, ffmpeg s'arrête à la dernière image — la fin annoncée (« 14,4–24,6 s » pour
    # une vidéo de 20 s) est celle de l'extrait réellement produit, jamais la fenêtre demandée.
    real = _clip_duration(target)
    if real is not None and real < duration:
        end = start + real
    return GeneratedMedia(filename, "video/mp4", start, end)


def _clip_duration(path: Path) -> float | None:
    try:
        from services.video_duration import opencv_duration
        return opencv_duration(path)
    except Exception:  # OpenCV absent ou fichier illisible : fenêtre demandée gardée
        return None
