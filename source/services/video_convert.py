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

from services.media import encoder_threads

CONVERT_EXTENSIONS = {".mkv", ".avi", ".wmv", ".flv", ".mpg", ".mpeg", ".ts", ".mts", ".m2ts", ".3gp"}
MP4_VIDEO_CODECS = {"h264", "hevc", "vp9", "av1"}
MP4_AUDIO_CODECS = {"aac", "mp3", "opus"}
# P2-413 : codecs vidéo qu'un navigateur courant décode dans <video> (HEVC gardé : décision P2-121, lu par Safari et
# par le décodage matériel). Un .mp4 / .mov dans un autre codec (ProRes, DNxHD, MPEG-2, MPEG-4 partie 2, MJPEG…) ou en
# H.264 hors 8 bits 4:2:0 (High 10, 4:2:2, 4:4:4 : aucun navigateur) est réencodé en H.264 à l'import, sinon le
# lecteur du rapport reste noir alors que l'analyse (OpenCV) a pu le lire.
BROWSER_VIDEO_CODECS = {"h264", "hevc", "vp8", "vp9", "av1"}
BROWSER_H264_PIX_FMTS = {"yuv420p", "yuvj420p"}
PLAYABLE_CHECK_EXTENSIONS = {".mp4", ".m4v", ".mov", ".webm"}
# P2-415 : vidéo ENTRELACÉE (caméscope AVCHD / HDV 1080i 50i) : chaque image mêle deux instants séparés de 20 ms ;
# ni les navigateurs ni OpenCV ne désentrelacent → peignes sur les joueuses en mouvement et ballon dédoublé dans
# l'analyse et le lecteur. Désentrelacée à l'import (yadif, une image par image : instants inchangés).
INTERLACED_FIELD_ORDERS = {"tt", "bb", "tb", "bt"}
DEINTERLACE = ["-vf", "yadif=mode=0:deint=1"]
PROGRESS_INTERVAL_S = 2.0


class VideoConvertError(RuntimeError):
    pass


def browser_unplayable(info: dict) -> bool:
    """Vrai si la piste vidéo décrite par :func:`probe_streams` n'est lisible par aucun navigateur courant."""
    codec = (info or {}).get("video")
    if not codec:
        return False  # illisible ou inconnu : rien n'est décidé ici (les contrôles d'import refusent ailleurs)
    if (info or {}).get("interlaced"):
        return True  # P2-415 : désentrelacement nécessaire (lecteur et analyse)
    if codec not in BROWSER_VIDEO_CODECS:
        return True
    pix = (info or {}).get("pix_fmt") or ""
    return codec == "h264" and bool(pix) and pix not in BROWSER_H264_PIX_FMTS


def codec_label(info: dict) -> str:
    """« prores », « h264 yuv422p10le »… pour les messages (codec et format de pixels si utile)."""
    codec = (info or {}).get("video") or "inconnu"
    pix = (info or {}).get("pix_fmt") or ""
    label = f"{codec} {pix}" if codec == "h264" and pix and pix not in BROWSER_H264_PIX_FMTS else codec
    return label + (" entrelacée" if (info or {}).get("interlaced") else "")


def conversion_label(path: Path | str) -> str:
    """Libellé de progression : « .avi en .mp4 » ou « .mov (codec prores) en H.264 »."""
    path = Path(path)
    if path.suffix.lower() in PLAYABLE_CHECK_EXTENSIONS:
        try:
            info = probe_streams(path)
        except VideoConvertError:
            info = {}
        return f"{path.suffix} (codec {codec_label(info)}) en H.264"
    return f"{path.suffix} en .mp4"


def needs_conversion(path: Path | str) -> bool:
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix in CONVERT_EXTENSIONS:
        return True
    if suffix in PLAYABLE_CHECK_EXTENSIONS and path.is_file():
        try:
            return browser_unplayable(probe_streams(path))
        except VideoConvertError:  # pas de ffprobe : comportement historique (aucune conversion)
            return False
    return False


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
                              "stream=codec_type,codec_name,pix_fmt,field_order:format=duration", "-of", "json", str(path)],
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
    first_video = next((s for s in streams if s.get("codec_type") == "video"), {})
    video = first_video.get("codec_name")
    audio = next((s.get("codec_name") for s in streams if s.get("codec_type") == "audio"), None)
    try:
        duration = float((data.get("format") or {}).get("duration") or 0)
    except (TypeError, ValueError):
        duration = 0.0
    return {"video": video, "audio": audio, "duration": duration, "pix_fmt": first_video.get("pix_fmt") or "",
            "interlaced": (first_video.get("field_order") or "") in INTERLACED_FIELD_ORDERS}


def _raise_if_disk_full(output, target) -> None:
    """P1-844 : disque plein = le dire (« fichier endommagé » accusait une vidéo saine) et effacer le fichier partiel."""
    from services.upload_guard import DISK_FULL_MESSAGE, ffmpeg_disk_full
    if ffmpeg_disk_full(output):
        Path(target).unlink(missing_ok=True)
        raise VideoConvertError(DISK_FULL_MESSAGE)


def _run(cmd: list[str], timeout: float, duration: float = 0.0, progress=None) -> bool:
    """Lance ffmpeg ; avec ``progress`` (fonction recevant une fraction 0–1) et une durée connue, la progression est
    lue sur ``-progress pipe:1`` (P2-123 : un réencodage d'un match entier prend plusieurs minutes)."""
    if not progress or duration <= 0:
        try:
            subprocess.run(cmd, capture_output=True, timeout=timeout, check=True)
            return True
        except subprocess.CalledProcessError as exc:
            _raise_if_disk_full(exc.stderr, cmd[-1])
            return False
        except (subprocess.TimeoutExpired, OSError):
            return False
    import threading
    import time
    full = [*cmd[:-1], "-progress", "pipe:1", "-nostats", cmd[-1]]
    try:
        proc = subprocess.Popen(full, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
    except OSError:
        return False
    killer = threading.Timer(timeout, proc.kill)
    killer.start()
    last = time.monotonic()
    errors: list[str] = []
    try:
        for line in proc.stdout:
            if "=" not in line and len(errors) < 200:
                errors.append(line)
            key, _, value = line.strip().partition("=")
            if key in ("out_time_us", "out_time_ms") and value.isdigit():
                now = time.monotonic()
                if now - last >= PROGRESS_INTERVAL_S:
                    last = now
                    try:
                        progress(min(0.99, int(value) / 1e6 / duration))
                    except Exception:  # la progression ne doit jamais casser la conversion
                        pass
        done = proc.wait() == 0
        if not done:
            _raise_if_disk_full("".join(errors), cmd[-1])
        return done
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
    interlaced = bool(info.get("interlaced"))
    codec_ok = info["video"] in MP4_VIDEO_CODECS and not browser_unplayable({**info, "interlaced": False})
    audio = ["-c:a", "copy"] if (info.get("audio") in MP4_AUDIO_CODECS or not info.get("audio")) else \
        ["-c:a", "aac", "-b:a", "128k"]
    tag = ["-tag:v", "hvc1"] if info["video"] == "hevc" else []
    remux = [*base, "-c:v", "copy", *tag, *audio, "-movflags", "+faststart", str(target)]
    if codec_ok and not interlaced and _run(remux, timeout):
        method = "remux"
    if not method:
        deinterlace = DEINTERLACE if interlaced else []
        # Un match entier se réencode en plusieurs dizaines de minutes : délai proportionnel à la durée.
        if _run([*base, *deinterlace, "-c:v", "libx264", *encoder_threads(), "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
                 "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(target)],
                max(timeout, 3 * float(info.get("duration") or 0)), float(info.get("duration") or 0), progress):
            method = "reencode"
    if not method and codec_ok and interlaced:
        # P2-415 : désentrelacement impossible (délai, mémoire) : comportement d'avant, rien n'est perdu.
        target.unlink(missing_ok=True)
        if source.suffix.lower() in PLAYABLE_CHECK_EXTENSIONS:
            return source, "unchanged"
        if _run(remux, timeout):
            method = "remux"
    written = probe_streams(target) if method else {}
    expected = float(info.get("duration") or 0)
    if not written.get("video") or (expected > 1 and float(written.get("duration") or 0) < expected * 0.97 - 1):
        target.unlink(missing_ok=True)
        if source.suffix.lower() in PLAYABLE_CHECK_EXTENSIONS:
            raise VideoConvertError(f"réencodage en H.264 impossible pour la vidéo « {source.suffix} » (codec "
                                    f"{codec_label(info)} illisible dans un navigateur, fichier peut-être endommagé) : "
                                    "exporte-la en .mp4 H.264 puis réimporte-la.")
        raise VideoConvertError(f"conversion du fichier « {source.suffix} » en .mp4 impossible "
                                "(fichier endommagé ou codec non pris en charge) : exporte-le en .mp4 puis réimporte-le.")
    if remove_source:
        source.unlink(missing_ok=True)
    return target, method
