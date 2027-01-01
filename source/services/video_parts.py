"""Plusieurs fichiers vidéo d'un même match (ex. une vidéo par période) → une seule chronologie.

Les parties sont assemblées dans l'ordre fourni en un fichier unique, pour que toute la chaîne
existante (Vision/OCR, sifflets, candidats, extraits, rapport) travaille sur un seul temps vidéo.
Le manifeste conserve, pour chaque partie, son nom d'origine, sa durée et son décalage dans la
vidéo assemblée : un instant du rapport peut toujours être rattaché à la partie source.

Assemblage : copie de flux (rapide, sans perte) quand les parties ont le même encodage ; sinon
réencodage H.264 « veryfast ». La durée obtenue est contrôlée : un assemblage incomplet est une
erreur explicite, jamais un match tronqué présenté comme complet.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from services.browser_capture_media import ffprobe_video

from services.media import encoder_threads, small_server

MAX_PARTS = 12
DURATION_TOLERANCE_S = 2.0


class VideoPartsError(RuntimeError):
    pass


def _ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if not exe:
        try:
            import imageio_ffmpeg
            exe = imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:  # pragma: no cover - dépend de l'installation
            exe = ""
    if not exe:
        raise VideoPartsError("ffmpeg est indisponible : impossible d'assembler plusieurs fichiers vidéo.")
    return exe


def _run(cmd: list[str], timeout: float) -> bool:
    try:
        subprocess.run(cmd, capture_output=True, timeout=timeout, check=True)
        return True
    except subprocess.CalledProcessError as exc:
        from services.upload_guard import DISK_FULL_MESSAGE, ffmpeg_disk_full
        if ffmpeg_disk_full(exc.stderr):  # P1-844 : disait « Assemblage incomplet : 0,0 s obtenues »
            Path(cmd[-1]).unlink(missing_ok=True)
            raise VideoPartsError(DISK_FULL_MESSAGE) from None
        return False
    except (subprocess.TimeoutExpired, OSError):
        return False


def _has_audio(path: Path) -> bool:
    """Vrai si le fichier a une piste audio décodable (ffprobe ; à défaut, en-tête lu par ffmpeg seul)."""
    exe = shutil.which("ffprobe")
    if not exe:
        # Installation avec le ffmpeg d'imageio sans ffprobe : « Stream #0:1: Audio: … » dans l'en-tête.
        try:
            out = subprocess.run([_ffmpeg(), "-hide_banner", "-i", str(path)], capture_output=True, text=True,
                                 timeout=60)
        except (VideoPartsError, subprocess.TimeoutExpired, OSError):
            return False
        return any("Stream #" in line and ": Audio:" in line for line in (out.stderr or "").splitlines())
    try:
        out = subprocess.run([exe, "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=index",
                              "-of", "csv=p=0", str(path)], capture_output=True, text=True, timeout=60)
    except (subprocess.TimeoutExpired, OSError):
        return False
    return out.returncode == 0 and bool(out.stdout.strip())


def audio_only(path: Path) -> bool:
    """P3-412 : vrai seulement si ffmpeg lit l'en-tête et n'y trouve QUE du son (aucune piste d'images ; une pochette
    d'album « attached pic » ne compte pas). Fichier illisible ou ffmpeg absent : False (rien n'est deviné)."""
    try:
        exe = _ffmpeg()
        out = subprocess.run([exe, "-hide_banner", "-i", str(path)], capture_output=True, text=True, timeout=60)
    except (VideoPartsError, subprocess.TimeoutExpired, OSError):
        return False
    stderr = out.stderr or ""
    if "misdetection possible" in stderr:
        # P1-687 : format deviné « avec un score faible » (ex. octets quelconques lus comme du son « ea_cdata ») :
        # fichier illisible, pas un fichier son → pas de refus « que du son » trompeur.
        return False
    streams = [line for line in stderr.splitlines() if "Stream #" in line]
    video = [line for line in streams if ": Video:" in line and "attached pic" not in line]
    audio = [line for line in streams if ": Audio:" in line]
    return bool(audio) and not video


def audio_only_message(names: list[str]) -> str:
    listed = ", ".join(f"« {n} »" for n in names)
    verb = "ne contient" if len(names) == 1 else "ne contiennent"
    return (f"{listed} {verb} que du son, aucune image : l'analyse a besoin de la vidéo du match. "
            "Importe le fichier vidéo (MP4, MOV…) à la place.")


def _rotation(path: Path) -> int:
    """Rotation d'affichage de la piste vidéo (degrés, 0 si inconnue) : matrice d'affichage des vidéos de téléphone
    (ou ancienne étiquette « rotate »). Lue par ffprobe seulement ; sans ffprobe, 0."""
    exe = shutil.which("ffprobe")
    if not exe:
        return 0
    try:
        out = subprocess.run([exe, "-v", "error", "-select_streams", "v:0", "-show_entries",
                              "stream_side_data=rotation:stream_tags=rotate", "-of", "json", str(path)],
                             capture_output=True, text=True, timeout=60)
        streams = json.loads(out.stdout or "{}").get("streams") or []
    except (subprocess.TimeoutExpired, OSError, ValueError):
        return 0
    for stream in streams[:1]:
        for side in stream.get("side_data_list") or []:
            if "rotation" in side:
                try:
                    return int(round(float(side["rotation"]))) % 360
                except (TypeError, ValueError):
                    return 0
        try:
            return int(round(float((stream.get("tags") or {}).get("rotate") or 0))) % 360
        except (TypeError, ValueError):
            return 0
    return 0


def _audio_format(path: Path) -> tuple:
    """Format de la piste son (codec, fréquence d'échantillonnage, canaux), ``()`` si inconnu (sans ffprobe).

    P1-387 : la copie de flux d'un assemblage garde UN seul format son pour tout le fichier ; une partie à 44,1 kHz
    jointe à une partie à 48 kHz était relue trop vite (son raccourci de 8 %, sifflets décalés dans le temps)."""
    exe = shutil.which("ffprobe")
    if not exe:
        return ()
    try:
        out = subprocess.run([exe, "-v", "error", "-select_streams", "a:0", "-show_entries",
                              "stream=codec_name,sample_rate,channels", "-of", "json", str(path)],
                             capture_output=True, text=True, timeout=60)
        streams = json.loads(out.stdout or "{}").get("streams") or []
    except (subprocess.TimeoutExpired, OSError, ValueError):
        return ()
    for stream in streams[:1]:
        return (str(stream.get("codec_name") or ""), str(stream.get("sample_rate") or ""), int(stream.get("channels") or 0))
    return ()


def _audio_duration(path: Path) -> float | None:
    """Durée de la piste son d'un fichier (ffprobe), None si inconnue ou sans son."""
    exe = shutil.which("ffprobe")
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=duration",
                              "-of", "csv=p=0", str(path)], capture_output=True, text=True, timeout=60)
        return float((out.stdout or "").strip().splitlines()[0])
    except (subprocess.TimeoutExpired, OSError, ValueError, IndexError):
        return None


AUDIO_NORM = "aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo"


def _audio_chain(index: int, label: int, has_audio: bool, duration: float, trim: str = "") -> str:
    """Chaîne son d'un segment : sa propre piste, ou un silence de même durée quand le fichier n'a pas de son.

    Le silence de remplissage garde la piste des autres parties (sifflets) alignée sur la vidéo au lieu de
    supprimer le son de tout le match dès qu'un seul fichier (enregistrement d'écran, caméra muette) en est privé.
    """
    if has_audio:
        return f"[{index}:a:0]{trim}asetpts=PTS-STARTPTS,{AUDIO_NORM}[s{label}a]"
    return (f"anullsrc=r=48000:cl=stereo,atrim=duration={max(0.0, float(duration)):.3f},"
            f"asetpts=PTS-STARTPTS,{AUDIO_NORM}[s{label}a]")


def _reencode(inputs: list[str], video_chains: list[str], audio_chains: list[str] | None, target: Path,
              timeout: float) -> bool:
    """Concatène les segments normalisés. Avec ``audio_chains`` (une par segment vidéo), la piste son est
    gardée (détection des sifflets) ; si ce réencodage échoue, nouvel essai sans le son."""
    n = len(video_chains)
    if small_server():
        return any(_reencode_one_by_one(inputs, video_chains, sound, target, timeout)
                   for sound in ([audio_chains, None] if audio_chains else [None]))
    if audio_chains:
        graph = ";".join(video_chains + audio_chains) + ";" + "".join(f"[s{i}v][s{i}a]" for i in range(n)) + \
            f"concat=n={n}:v=1:a=1[v][a]"
        if _run([_ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", *inputs, "-filter_complex", graph,
                 "-map", "[v]", "-map", "[a]", "-c:v", "libx264", *encoder_threads(), "-preset", "veryfast", "-crf", "23",
                 "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(target)], timeout):
            return True
    graph = ";".join(video_chains) + ";" + "".join(f"[s{i}v]" for i in range(n)) + f"concat=n={n}:v=1:a=0[v]"
    return _run([_ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", *inputs, "-filter_complex", graph,
                 "-map", "[v]", "-c:v", "libx264", *encoder_threads(), "-preset", "veryfast", "-crf", "23", "-movflags", "+faststart",
                 str(target)], timeout)


def _reencode_one_by_one(inputs: list[str], video_chains: list[str], audio_chains: list[str] | None, target: Path,
                         timeout: float) -> bool:
    """P1-832 : même résultat que le graphe unique, un segment à la fois, puis jonction par copie de l'image.

    Le graphe unique garde un décodeur ouvert par partie : 8 parties 1080p = 504 Mo pour ffmpeg seul (295 pour 2),
    au-delà de l'hébergement gratuit (512 Mo, application comprise). Ici la mémoire ne dépend plus du nombre de
    parties. Son intermédiaire non compressé : aucun silence d'amorce AAC ajouté à chaque jonction."""
    ffmpeg = _ffmpeg()
    light = ["-filter_complex_threads", "1", "-threads", "1"]  # avant -i : fils du décodeur
    with tempfile.TemporaryDirectory(dir=target.parent, prefix=f"{target.stem}_tmp") as tmp:
        lines = []
        for k, chain in enumerate(video_chains):
            index = int(re.match(r"\[(\d+):", chain).group(1))
            graph = ";".join([chain, *([audio_chains[k]] if audio_chains else [])]).replace(f"[{index}:", "[0:")
            piece = Path(tmp) / f"s{k:03d}.mkv"
            sound = ["-map", f"[s{k}a]", "-c:a", "pcm_s16le"] if audio_chains else []
            if not _run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", *light, "-i", inputs[2 * index + 1],
                         "-filter_complex", graph, "-map", f"[s{k}v]", *sound, "-c:v", "libx264", *encoder_threads(),
                         "-preset", "veryfast", "-crf", "23", str(piece)], timeout):
                return False
            lines.append(f"file '{piece.name}'\n")
        listing = Path(tmp) / "segments.txt"
        listing.write_text("".join(lines), encoding="utf-8")
        # async : un segment dont le son finit avant l'image est complété par du silence (comme le filtre concat).
        sound = ["-map", "0:a:0", "-af", "aresample=async=1:first_pts=0", "-c:a", "aac", "-b:a", "128k"] if audio_chains else []
        return _run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(listing),
                     "-map", "0:v:0", "-c:v", "copy", *sound, "-movflags", "+faststart", str(target)], timeout)


def _target_size(metas: list[dict]) -> tuple[int, int]:
    """Cadre commun du réencodage : 1920×1080 dès qu'une partie est en ≥ 1080 lignes (le suivi, les numéros de
    bonnet et le ballon ont besoin de la pleine définition), sinon 1280×720 comme avant."""
    tallest = max((int(m.get("height") or 0) for m in metas), default=0)
    return (1920, 1080) if tallest >= 1000 else (1280, 720)


def _sample_aspect(path: Path) -> str:
    """Rapport d'aspect des pixels (« 4:3 » pour un HDV 1440×1080 ; « » pour des pixels carrés ou inconnus).

    P1-410 : la copie de flux garde UN seul rapport pour tout le fichier ; deux parties de même taille mais de pixels
    différents ne doivent pas être jointes par copie (la seconde serait affichée étirée ou écrasée)."""
    from services.video_duration import sample_aspect
    return sample_aspect(path)


def _video_format(path: Path) -> tuple:
    """P1-414 : (codec, profil, format de pixels) dans la signature de copie : une partie H.264 et une partie HEVC
    (ou 8 / 10 bits, 4:2:0 / 4:4:4) de même taille ne se joignent pas par copie de flux (seconde partie indécodable)."""
    from services.video_duration import video_format
    return video_format(path)


def _norm(size: tuple[int, int]) -> str:
    """Normalisation d'un segment dans le cadre commun.

    P1-410 : pixels non carrés (HDV 1440×1080 en 4:3, DV, exports anamorphiques) d'abord ramenés en pixels carrés
    (largeur × rapport d'aspect des pixels) : sans cela la mise à l'échelle prenait la taille STOCKÉE, l'image d'une
    caméra HDV ressortait écrasée de 25 % en largeur (1440 px au lieu de 1920 dans le cadre 16:9), bassin et
    distances faux sur cette partie. Sans effet pour des pixels carrés (rapport 1 ou inconnu)."""
    w, h = size
    return ("scale=trunc(iw*sar/2)*2:ih,setsar=1,"
            f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,"
            "setsar=1,fps=25,format=yuv420p")


def _sha256(path: Path) -> str:
    import hashlib
    digest = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for block in iter(lambda: fh.read(4 * 1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def duplicate_parts(files: list[tuple[Path, str]]) -> list[tuple[str, str]]:
    """P1-295 : parties au contenu identique (même fichier sélectionné deux fois, « Q1.mp4 » et « Q1 (1).mp4 » d'un
    dossier Téléchargements…). Assemblées, elles doublaient la durée du match et chaque action (buts, tirs, temps de
    jeu comptés deux fois). Renvoie [(nom en double, nom gardé)] ; le contenu n'est lu que pour des tailles égales."""
    by_size: dict[int, list[tuple[Path, str]]] = {}
    for path, name in files:
        try:
            size = Path(path).stat().st_size
        except OSError:
            continue
        by_size.setdefault(size, []).append((Path(path), name))
    found: list[tuple[str, str]] = []
    for group in by_size.values():
        if len(group) < 2:
            continue
        seen: dict[str, str] = {}
        for path, name in group:
            digest = _sha256(path)
            if digest in seen:
                found.append((name, seen[digest]))
            else:
                seen[digest] = name
    return found


def duplicate_streams(files: list[tuple[object, str]]) -> list[tuple[str, str]]:
    """Comme ``duplicate_parts`` pour des fichiers reçus pas encore enregistrés (objets fichier avec seek/read) ;
    la position de lecture est remise au début."""
    import hashlib
    by_size: dict[int, list[tuple[object, str]]] = {}
    for fh, name in files:
        try:
            fh.seek(0, 2)
            size = fh.tell()
            fh.seek(0)
        except (OSError, AttributeError, ValueError):
            continue
        by_size.setdefault(size, []).append((fh, name))
    found: list[tuple[str, str]] = []
    for group in by_size.values():
        if len(group) < 2:
            continue
        seen: dict[str, str] = {}
        for fh, name in group:
            digest = hashlib.sha256()
            for block in iter(lambda: fh.read(4 * 1024 * 1024), b""):
                digest.update(block)
            fh.seek(0)
            key = digest.hexdigest()
            if key in seen:
                found.append((name, seen[key]))
            else:
                seen[key] = name
    return found


def duplicate_of_manifest(manifest: dict | None, files: list[tuple[Path, str]]) -> list[tuple[str, str]]:
    """Nouvelles parties identiques à une partie déjà assemblée (empreinte du manifeste) : [(nouveau nom, nom assemblé)]."""
    known = {(int(r["size"]), str(r["sha256"])): str(r.get("name") or "partie déjà importée")
             for r in (manifest or {}).get("parts") or [] if r.get("size") and r.get("sha256")}
    if not known:
        return []
    sizes = {size for size, _ in known}
    found = []
    for path, name in files:
        try:
            size = Path(path).stat().st_size
        except OSError:
            continue
        if size in sizes:
            kept = known.get((size, _sha256(Path(path))))
            if kept:
                found.append((name, kept))
    return found


def duplicate_message(found: list[tuple[str, str]]) -> str:
    shown = " ; ".join(f"« {dup} » est identique à « {kept} »" for dup, kept in found[:3])
    more = f" (et {len(found) - 3} autre(s))" if len(found) > 3 else ""
    return (f"Fichiers vidéo en double : {shown}{more}. Assemblés, ils doubleraient la durée du match et chaque action : "
            "retire le doublon puis relance l'import.")


# P1-2632 (sonde 703 `sonde_deux_fichiers.py --doublon video-reenc`) : la même partie importée deux fois mais RÉENCODÉE
# (« Q1.mp4 » et « Q1 copie.mp4 » exportée à nouveau) échappe à l'empreinte exacte (P1-295) ; sans tableau de score lisible
# (P1-1534), rien ne le disait et la vidéo assemblée doublait ce passage. Repère prudent, jamais un refus : deux parties de
# même durée (± 0,5 s) dont les images, aux mêmes instants de chaque partie, se ressemblent bien plus qu'elles ne changent
# au fil de la partie. Une partie sans changement visible (plan figé) n'est jamais signalée : ressemblance non probante.
NEAR_DUP_SAMPLES = 12


def _part_thumbs(cap, start: float, duration: float, samples: int = NEAR_DUP_SAMPLES):
    import cv2
    import numpy as np
    out = []
    for k in range(samples):
        cap.set(cv2.CAP_PROP_POS_MSEC, (start + duration * (k + 0.5) / samples) * 1000.0)
        ok, frame = cap.read()
        if not ok or frame is None:
            return None
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        out.append(cv2.resize(gray, (32, 18), interpolation=cv2.INTER_AREA).astype(np.float32))
    return out


def near_duplicate_parts(video: Path, rows: list[dict]) -> list[dict]:
    """Paires de parties probablement identiques (même passage réencodé) dans la vidéo assemblée ``video`` :
    [{"parts": [i, j], "names": [a, b]}] (index 1…n). Vide si rien, ou si la vidéo est illisible."""
    candidates = []
    for a in range(len(rows)):
        for b in range(a + 1, len(rows)):
            da, db = float(rows[a].get("duration") or 0), float(rows[b].get("duration") or 0)
            if min(da, db) >= 5 and abs(da - db) <= 0.5:
                candidates.append((a, b, min(da, db)))
    if not candidates:
        return []
    try:
        import cv2
        import numpy as np
        cap = cv2.VideoCapture(str(video))
        if not cap.isOpened():
            return []
        found, cache = [], {}
        try:
            for a, b, dur in candidates:
                for i in (a, b):
                    if (i, dur) not in cache:
                        cache[(i, dur)] = _part_thumbs(cap, float(rows[i].get("offset") or 0), dur)
                ta, tb = cache[(a, dur)], cache[(b, dur)]
                if not ta or not tb:
                    continue
                cross = float(np.mean([np.mean(np.abs(x - y)) for x, y in zip(ta, tb)]))
                change = float(np.mean([np.mean(np.abs(ta[k] - ta[k + 1])) for k in range(len(ta) - 1)]
                                       + [np.mean(np.abs(tb[k] - tb[k + 1])) for k in range(len(tb) - 1)]))
                if change >= 1.0 and cross <= 3.0 and cross <= 0.2 * change:
                    found.append({"parts": [a + 1, b + 1],
                                  "names": [str(rows[a].get("name") or ""), str(rows[b].get("name") or "")]})
        finally:
            cap.release()
        return found
    except Exception:
        return []


OVERLAP_FPS = 8
OVERLAP_MIN_S = 10.0
OVERLAP_SAMPLES = 16


def _gray_signature(video: Path, fps: int = OVERLAP_FPS, timeout: float = 900.0):
    """Vignettes 32×18 en niveaux de gris de toute la vidéo, ``fps`` images par seconde (tableau uint8 N×18×32), ou None."""
    import numpy as np
    try:
        proc = subprocess.run([_ffmpeg(), "-hide_banner", "-loglevel", "error", "-threads", "0", "-i", str(video), "-an",
                               "-vf", f"fps={fps},scale=32:18:flags=area,format=gray", "-f", "rawvideo", "-"],
                              capture_output=True, timeout=timeout, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    data = proc.stdout or b""
    if proc.returncode != 0 or len(data) < 32 * 18:
        return None
    return np.frombuffer(data[: len(data) // 576 * 576], dtype=np.uint8).reshape(-1, 18, 32)


def _mmss(seconds: float) -> str:
    total = int(round(float(seconds)))
    return f"{total // 60}:{total % 60:02d}"


def overlapping_parts(video: Path, rows: list[dict], skip: list[dict] | None = None) -> list[dict]:
    """P1-2640 : passage commun à deux parties de DURÉES différentes (copie recoupée d'un fichier, ou deux fichiers qui se
    chevauchent) dans la vidéo assemblée ``video``, repéré par des images presque identiques sur au moins 10 s :
    [{"parts": [i, j], "names": [a, b], "start": [s_i, s_j], "seconds": durée}] (index 1…n, débuts en secondes dans chaque
    partie). Repère prudent : plan figé jamais signalé, la meilleure correspondance doit être nette et unique. Les paires
    déjà signalées par ``near_duplicate_parts`` (``skip``) ne sont pas répétées. Vide si rien, vidéo illisible ou > 3 h."""
    if len(rows) < 2:
        return []
    total = sum(float(r.get("duration") or 0) for r in rows)
    if total <= 0 or total > 3 * 3600:  # ~2 min de décodage pour 32 min de 1080p (2 cœurs)
        return []
    done = {tuple(sorted(d.get("parts") or [])) for d in (skip or [])}
    pairs = [(a, b) for a in range(len(rows)) for b in range(a + 1, len(rows)) if (a + 1, b + 1) not in done
             and min(float(rows[a].get("duration") or 0), float(rows[b].get("duration") or 0)) >= OVERLAP_MIN_S]
    if not pairs:
        return []
    try:
        import numpy as np
        sig = _gray_signature(Path(video))
        if sig is None:
            return []
        # Luminosité moyenne de chaque vignette retirée : une copie réencodée peut décaler les niveaux (plage vidéo
        # limitée / complète) sans changer l'image. Vignettes gardées en uint8 (3 h à 8 images/s : ~50 Mo), converties
        # seulement aux instants comparés.
        means = sig.reshape(len(sig), -1).mean(axis=1).astype(np.float32)
        fps, min_ov = OVERLAP_FPS, int(OVERLAP_MIN_S * OVERLAP_FPS)

        def frames(row):
            start = int(round(float(row.get("offset") or 0) * fps))
            end = min(len(sig), int(round((float(row.get("offset") or 0) + float(row.get("duration") or 0)) * fps)))
            return sig[start:end], means[start:end]

        def at(block, idx):
            thumbs, avg = block
            return thumbs[idx].astype(np.float32) - avg[idx][:, None, None]

        found = []
        for a, b in pairs:
            fa, fb = frames(rows[a]), frames(rows[b])
            n, m = len(fa[0]), len(fb[0])
            if n < min_ov or m < min_ov:
                continue
            scores = []
            for lag in range(-(m - min_ov), n - min_ov + 1):
                j0, j1 = max(0, -lag), min(m, n - lag)
                idx = np.linspace(j0, j1 - 1, OVERLAP_SAMPLES).round().astype(int)
                scores.append((float(np.mean(np.abs(at(fa, idx + lag) - at(fb, idx)))), lag, j0, j1))
            if len(scores) < 5:
                continue
            best = min(scores)
            cross, lag, j0, j1 = best
            median = float(np.median([s[0] for s in scores]))
            idx = np.linspace(j0, j1 - 1, OVERLAP_SAMPLES).round().astype(int)
            tb = at(fb, idx)
            change = float(np.mean([np.mean(np.abs(tb[k] - tb[k + 1])) for k in range(len(idx) - 1)]))
            # Plan large d'une piscine (petites joueuses sur un grand fond) : le changement au fil du passage reste sous
            # 1 niveau de gris (mesuré 0,85), d'où des seuils relatifs : correspondance nette (écart ≤ 40 % de l'écart
            # médian sur les autres placements, ≤ 60 % du changement au fil du passage, ≤ 3 niveaux ; mesuré : copie
            # réduite à 640×360 et très compressée 0,34 de l'écart médian et 0,50 du changement, partie différente
            # 0,95 et 1,04) ; plan figé ou presque (changement ou écart médian < 0,5 : bruit de compression) jamais signalé.
            if (change >= 0.5 and median >= 0.5 and cross <= 3.0 and cross <= 0.6 * change
                    and cross <= 0.4 * median):
                found.append({"parts": [a + 1, b + 1],
                              "names": [str(rows[a].get("name") or ""), str(rows[b].get("name") or "")],
                              "start": [round((lag + j0) / fps, 1), round(j0 / fps, 1)],
                              "seconds": round((j1 - j0) / fps, 1)})
        return found
    except Exception:
        return []


def overlap_sentence(d: dict) -> str:
    """P1-2640 : phrase « à vérifier » d'un passage commun à deux parties (page résultat, 00_README)."""
    (i, j), (a, b) = d["parts"], d["names"]
    (si, sj), secs = d["start"], float(d["seconds"])
    return (f"parties {i} (« {a} ») et {j} (« {b} ») : images presque identiques sur {_mmss(secs)} — de {_mmss(si)} de la "
            f"partie {i} et de {_mmss(sj)} de la partie {j} — sans doute le même passage dans les deux fichiers (copie "
            "recoupée, ou fichiers qui se chevauchent). Dans ce cas, la vidéo assemblée montre ce passage deux fois : ses "
            "actions, temps de jeu et lectures du tableau y sont vus en double. Rien n’est retiré automatiquement : si c’est "
            "le cas, réimporter la vidéo sans ce doublon.")


def overlap_sentences(manifest: dict | None, board_overlaps: list | None = None) -> list[str]:
    """P1-2640 : phrases des passages communs du manifeste, sauf pour une paire de parties dont le recouvrement est déjà
    mesuré par le chrono du tableau (``diagnostics.uploaded_overlaps``, P2-1470, dit plus précisément au diagnostic)."""
    told = set()
    for row in board_overlaps or []:
        try:
            told.add(tuple(sorted(int(x) for x in row.get("parts") or [])))
        except (TypeError, ValueError, AttributeError):
            continue
    out = []
    for d in (manifest or {}).get("overlapping_parts") or []:
        try:
            if tuple(sorted(int(x) for x in d["parts"])) in told:
                continue
            out.append(overlap_sentence(d))
        except (KeyError, TypeError, ValueError):
            continue
    return out


def _with_near_duplicates(video: Path, manifest: dict) -> dict:
    rows = list(manifest.get("parts") or [])
    found = near_duplicate_parts(Path(video), rows)
    if found:
        manifest["near_duplicates"] = found
    else:
        manifest.pop("near_duplicates", None)
    overlaps = overlapping_parts(Path(video), rows, skip=found)  # P1-2640
    if overlaps:
        manifest["overlapping_parts"] = overlaps
    else:
        manifest.pop("overlapping_parts", None)
    return manifest


def manifest_path(video: Path) -> Path:
    return Path(video).with_name(Path(video).name + ".parts.json")


_STORED_NAME = re.compile(r"^u\d+_t\d+_[0-9a-f]{32}\.[A-Za-z0-9]+$")


def original_name_path(video: Path) -> Path:
    """P1-2562 : nom d'origine d'une vidéo importée seule (le fichier est enregistré sous un nom technique)."""
    return Path(video).with_name(Path(video).name + ".name.txt")


def remember_original_name(video: Path, name: str) -> None:
    """P1-2562 : garde le nom du fichier choisi par l'utilisatrice à côté de la vidéo enregistrée seule, pour que la
    table des parties d'une vidéo complétée plus tard dise « Match.mp4 » et non « u1_t1_<hex>.mp4 ». Jamais bloquant."""
    clean = Path(str(name or "")).name.strip()[:160]
    if not clean:
        return
    try:
        original_name_path(video).write_text(clean, encoding="utf-8")
    except OSError:
        pass


def display_name(video: Path) -> str:
    """Nom d'origine de la vidéo (``remember_original_name``) ; sans lui, son nom sur le disque, sauf un nom technique
    d'enregistrement (« u1_t1_<hex>.mp4 », vidéo importée avant P1-2562) → « vidéo importée au départ »."""
    try:
        kept = original_name_path(video).read_text(encoding="utf-8").strip()
    except OSError:
        kept = ""
    if kept:
        return kept[:160]
    name = Path(video).name
    return "vidéo importée au départ" if _STORED_NAME.match(name) else name


def read_manifest(video: Path) -> dict | None:
    try:
        data = json.loads(manifest_path(video).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) and data.get("parts") else None
    except (OSError, ValueError):
        return None


def concat_parts(parts: list[Path], target: Path, *, names: list[str] | None = None, timeout: float = 3600) -> dict:
    """Assemble ``parts`` (dans l'ordre) dans ``target`` et écrit le manifeste à côté.

    Renvoie le manifeste : {"file", "method", "duration", "parts": [{"name","duration","offset"}]}.
    ``file`` est le nom du fichier réellement écrit (le suffixe devient .mp4 en cas de réencodage).
    """
    parts = [Path(p) for p in parts]
    if len(parts) < 2:
        raise VideoPartsError("Au moins deux parties sont nécessaires pour un assemblage.")
    if len(parts) > MAX_PARTS:
        raise VideoPartsError(f"Trop de parties vidéo (max {MAX_PARTS}).")
    names = list(names or [p.name for p in parts])
    rows, offset, signatures, metas = [], 0.0, set(), []
    # P1-294 : une partie enregistrée par un navigateur / un écran (WebM de MediaRecorder) n'a ni durée ni index :
    # ffprobe et OpenCV la voyaient « illisible » et tout l'import multi-fichiers était refusé. Les parties sont des
    # copies importées : durée réécrite EN PLACE par copie de flux (sans réencodage) avant la lecture des métadonnées.
    from services.video_duration import ensure_known_duration
    # P1-295 : empreinte de chaque partie AVANT toute réparation, gardée dans le manifeste, pour refuser plus tard
    # l'ajout d'une partie déjà assemblée (même fichier choisi deux fois).
    prints = [{"size": part.stat().st_size, "sha256": _sha256(part)} if part.is_file() else {} for part in parts]
    for part in parts:
        if part.is_file():
            ensure_known_duration(part)
    sounds = [_has_audio(part) for part in parts]
    for index, part in enumerate(parts):
        meta = ffprobe_video(part)
        metas.append(meta)
        # Présence du son dans la signature : la copie de flux d'un mélange avec / sans son perd le son
        # de tout le match quand la première partie est muette.
        # P1-386 : rotation d'affichage dans la signature : la copie de flux garde UNE seule matrice d'affichage pour
        # tout le fichier, une partie filmée téléphone retourné (180°) ou en portrait ressortait à l'envers / couchée.
        signatures.add((part.suffix.lower(), meta.get("width"), meta.get("height"), round(float(meta.get("fps") or 0), 2),
                        sounds[index], _rotation(part), _audio_format(part) if sounds[index] else (),
                        _sample_aspect(part), _video_format(part)))
        if not meta.get("ok") or float(meta.get("duration") or 0) <= 0:
            raise VideoPartsError(f"Partie {index + 1} ({names[index]}) illisible : aucune piste vidéo décodable.")
        duration = float(meta["duration"])
        rows.append({"index": index + 1, "name": str(names[index])[:160], "duration": round(duration, 3),
                     "offset": round(offset, 3), "audio": sounds[index], **prints[index]})
        offset += duration
    expected = offset
    ffmpeg = _ffmpeg()
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent, prefix=f"{target.stem}_tmp") as tmp:
        listing = Path(tmp) / "parts.txt"
        listing.write_text("".join("file '" + str(p.resolve()).replace("'", "'\\''") + "'\n" for p in parts),
                           encoding="utf-8")
        method = "copy"
        # Copie de flux seulement si conteneur, résolution et cadence sont identiques ; sinon le
        # fichier copié aurait la bonne durée mais des images corrompues après la jonction.
        ok = len(signatures) == 1 and _run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0",
                   "-i", str(listing), "-c", "copy", "-movflags", "+faststart", str(target)], timeout)
        got = float(ffprobe_video(target).get("duration") or 0) if ok else 0.0
        # P1-387 : son copié plus court que prévu (format son hétérogène non détecté) = sifflets décalés → réencodage.
        sound = _audio_duration(target) if ok and any(sounds) else None
        sound_short = sound is not None and all(sounds) and expected - sound > max(DURATION_TOLERANCE_S, 0.01 * expected)
        if not ok or sound_short or abs(got - expected) > max(DURATION_TOLERANCE_S, 0.01 * expected):
            # Encodages différents (téléphone + caméra, résolutions…) : réencodage commun.
            method = "reencode"
            if target.suffix.lower() not in {".mp4", ".m4v", ".mov"}:
                target = target.with_suffix(".mp4")  # H.264 : conteneur MP4
            inputs, filters, audio = [], [], []
            keep_audio = any(sounds)
            for i, part in enumerate(parts):
                inputs += ["-i", str(part)]
                filters.append(f"[{i}:v:0]{_norm(_target_size(metas))}[s{i}v]")
                audio.append(_audio_chain(i, i, sounds[i], rows[i]["duration"]))
            # Le son est gardé dès qu'une partie en a (sifflets), silence pour les parties muettes ; sinon vidéo seule.
            ok = _reencode(inputs, filters, audio if keep_audio else None, target, timeout)
            got = float(ffprobe_video(target).get("duration") or 0) if ok else 0.0
            if not ok or abs(got - expected) > max(DURATION_TOLERANCE_S, 0.02 * expected):
                target.unlink(missing_ok=True)
                raise VideoPartsError(
                    f"Assemblage incomplet : {f'{got:.1f}'.replace('.', ',')} s obtenues pour {f'{expected:.1f}'.replace('.', ',')} s attendues. "
                    "Aucune analyse n'est lancée sur une vidéo tronquée.")
    manifest = {"file": target.name, "method": method, "duration": round(got, 3), "expected_duration": round(expected, 3),
                "parts": rows}
    _with_near_duplicates(target, manifest)
    manifest_path(target).write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    return manifest


def part_at(manifest: dict | None, second: float) -> dict | None:
    """Partie source et instant local correspondant à un instant de la vidéo assemblée."""
    if not manifest:
        return None
    for row in reversed(manifest.get("parts") or []):
        if second >= float(row.get("offset") or 0):
            return {**row, "local_second": round(second - float(row.get("offset") or 0), 3)}
    return None


def merge_appended_rows(previous: dict | None, existing_name: str, appended: dict) -> list[dict]:
    """Parties du manifeste après ajout de nouvelles parties à la fin d'une vidéo déjà importée.

    ``appended`` est le manifeste de l'assemblage [vidéo existante] + nouvelles parties : sa première ligne
    est toute la vidéo existante. Si celle-ci était déjà un assemblage (``previous``), ses parties d'origine
    sont gardées (noms, durées, décalages inchangés) au lieu d'une seule partie « vidéo existante ».
    """
    rows = list(appended.get("parts") or [])
    if not rows:
        return []
    head = [dict(r) for r in (previous or {}).get("parts") or []] or [dict(rows[0], name=str(existing_name)[:160])]
    if rows[0].get("audio") is False:
        # Vidéo existante sans son : ses parties d'origine le sont aussi (anciens manifestes sans l'information).
        for row in head:
            row.setdefault("audio", False)
    out = head + [dict(r) for r in rows[1:]]
    for index, row in enumerate(out, start=1):
        row["index"] = index
    return out


def append_parts(existing: Path, new_parts: list[Path], target: Path, *, names: list[str],
                 timeout: float = 3600) -> dict:
    """Ajoute ``new_parts`` à la fin de la vidéo ``existing`` dans un NOUVEAU fichier ``target``.

    La vidéo existante n'est jamais modifiée ici (l'appelant la supprime seulement après succès) ;
    les instants déjà codés ou analysés gardent leur place (les nouvelles parties sont à la fin).
    """
    existing, target = Path(existing), Path(target)
    if existing.resolve() == target.resolve():
        raise VideoPartsError("Le fichier assemblé doit être différent de la vidéo existante.")
    previous = read_manifest(existing)
    label = display_name(existing)  # P1-2562 : nom d'origine, jamais le nom technique d'enregistrement
    manifest = concat_parts([existing, *[Path(p) for p in new_parts]], target,
                            names=[label, *names], timeout=timeout)
    manifest["parts"] = merge_appended_rows(previous, label, manifest)
    if len(manifest["parts"]) > MAX_PARTS:
        written = target.with_name(manifest["file"])
        written.unlink(missing_ok=True)
        manifest_path(written).unlink(missing_ok=True)
        raise VideoPartsError(f"Trop de parties vidéo (max {MAX_PARTS}).")
    _with_near_duplicates(target.with_name(manifest["file"]), manifest)
    manifest_path(target.with_name(manifest["file"])).write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    return manifest


def insert_rows(previous: dict | None, existing_name: str, existing_duration: float, new_rows: list[dict],
                position: int) -> tuple[list[dict], float, float]:
    """Parties du manifeste après insertion de ``new_rows`` AVANT la partie ``position`` (0 = au début).

    Renvoie (parties renumérotées avec décalages recalculés, instant d'insertion dans l'ancienne vidéo,
    durée insérée). Une vidéo existante sans manifeste compte pour une seule partie.
    """
    head = [dict(r) for r in (previous or {}).get("parts") or []] or [
        {"index": 1, "name": str(existing_name)[:160], "duration": round(float(existing_duration), 3), "offset": 0.0}]
    position = max(0, min(int(position), len(head)))
    at = float(head[position]["offset"]) if position < len(head) else round(sum(float(r["duration"]) for r in head), 3)
    inserted = round(sum(float(r["duration"]) for r in new_rows), 3)
    out, offset = head[:position] + [dict(r) for r in new_rows] + head[position:], 0.0
    for index, row in enumerate(out, start=1):
        row["index"], row["offset"] = index, round(offset, 3)
        offset += float(row["duration"])
    return out, round(at, 3), inserted


def insert_parts(existing: Path, new_parts: list[Path], target: Path, *, names: list[str], position: int,
                 timeout: float = 3600) -> dict:
    """Insère ``new_parts`` AVANT la partie ``position`` (0 = au début) de la vidéo ``existing``, dans ``target``.

    Cas d'une partie oubliée (ex. Q2 importée après Q1 + Q3) : la vidéo est réencodée en une fois avec une coupe
    exacte à la frontière de la partie (pas de copie de flux, dont la coupe tombe sur une image clé). Le manifeste
    renvoyé porte ``inserted_at`` (instant de coupe dans l'ancienne vidéo) et ``inserted_duration`` : l'appelant
    décale les instants déjà codés situés après la coupe. La vidéo existante n'est jamais modifiée ici.
    """
    existing, target = Path(existing), Path(target)
    if existing.resolve() == target.resolve():
        raise VideoPartsError("Le fichier assemblé doit être différent de la vidéo existante.")
    previous = read_manifest(existing)
    count = len((previous or {}).get("parts") or []) or 1
    if position >= count:
        manifest = append_parts(existing, new_parts, target, names=names, timeout=timeout)
        manifest["inserted_at"] = round(float(manifest["parts"][count]["offset"]), 3) if len(manifest["parts"]) > count else None
        manifest["inserted_duration"] = round(sum(float(r["duration"]) for r in manifest["parts"][count:]), 3)
        return manifest
    if count + len(new_parts) > MAX_PARTS:
        raise VideoPartsError(f"Trop de parties vidéo (max {MAX_PARTS}).")
    from services.video_duration import ensure_known_duration
    for part in [existing, *[Path(p) for p in new_parts]]:  # P1-294 : WebM de navigateur sans durée réparé en place
        if part.is_file():
            ensure_known_duration(part)
    base = ffprobe_video(existing)
    if not base.get("ok") or float(base.get("duration") or 0) <= 0:
        raise VideoPartsError("La vidéo déjà importée est illisible.")
    new_rows, metas = [], [base]
    for index, part in enumerate(new_parts):
        meta = ffprobe_video(part)
        metas.append(meta)
        if not meta.get("ok") or float(meta.get("duration") or 0) <= 0:
            raise VideoPartsError(f"Partie ajoutée {index + 1} ({names[index]}) illisible : aucune piste vidéo décodable.")
        new_rows.append({"name": str(names[index])[:160], "duration": round(float(meta["duration"]), 3),
                         "audio": _has_audio(part)})
    rows, at, inserted = insert_rows(previous, display_name(existing), float(base["duration"]), new_rows, position)
    existing_sound = _has_audio(existing)
    for row in rows:
        if "audio" not in row and (previous is None or not existing_sound):
            row["audio"] = existing_sound
    expected = float(base["duration"]) + inserted
    norm = _norm(_target_size(metas))
    if target.suffix.lower() not in {".mp4", ".m4v", ".mov"}:
        target = target.with_suffix(".mp4")
    target.parent.mkdir(parents=True, exist_ok=True)
    # Entrées : 0 = début de l'ancienne vidéo, 1..n = nouvelles parties, n+1 = suite de l'ancienne vidéo.
    inputs, filters, audio = ["-i", str(existing)], [], []
    keep_audio = existing_sound or any(row["audio"] for row in new_rows)
    if at > 0:
        k = len(filters)
        filters.append(f"[0:v:0]trim=end={at:.3f},setpts=PTS-STARTPTS,{norm}[s{k}v]")
        audio.append(_audio_chain(0, k, existing_sound, at, f"atrim=end={at:.3f},"))
    for i, part in enumerate(new_parts, start=1):
        inputs += ["-i", str(part)]
        k = len(filters)
        filters.append(f"[{i}:v:0]setpts=PTS-STARTPTS,{norm}[s{k}v]")
        audio.append(_audio_chain(i, k, new_rows[i - 1]["audio"], new_rows[i - 1]["duration"]))
    tail = len(new_parts) + 1
    inputs += ["-i", str(existing)]
    k = len(filters)
    filters.append(f"[{tail}:v:0]trim=start={at:.3f},setpts=PTS-STARTPTS,{norm}[s{k}v]")
    audio.append(_audio_chain(tail, k, existing_sound, float(base["duration"]) - at, f"atrim=start={at:.3f},"))
    ok = _reencode(inputs, filters, audio if keep_audio else None, target, timeout)
    got = float(ffprobe_video(target).get("duration") or 0) if ok else 0.0
    if not ok or abs(got - expected) > max(DURATION_TOLERANCE_S, 0.02 * expected):
        target.unlink(missing_ok=True)
        raise VideoPartsError(f"Insertion incomplète : {f'{got:.1f}'.replace('.', ',')} s obtenues pour {f'{expected:.1f}'.replace('.', ',')} s attendues. "
                              "La vidéo déjà importée est conservée telle quelle.")
    manifest = {"file": target.name, "method": "reencode", "duration": round(got, 3),
                "expected_duration": round(expected, 3), "parts": rows,
                "inserted_at": at, "inserted_duration": inserted}
    _with_near_duplicates(target, manifest)
    manifest_path(target).write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    return manifest


def shift_video_seconds(csv_text: str, at: float, delta: float) -> tuple[str, int]:
    """Décale de ``delta`` s la colonne ``video_s`` des lignes situées à ``at`` s ou après (partie insérée avant).

    Les autres colonnes et les lignes sans instant vidéo sont inchangées. Renvoie (CSV, nombre de lignes décalées).
    """
    import csv
    import io
    if not csv_text or not delta:
        return csv_text, 0
    reader = csv.DictReader(io.StringIO(csv_text))
    fields = reader.fieldnames or []
    if "video_s" not in fields:
        return csv_text, 0
    rows, moved = list(reader), 0
    for row in rows:
        raw = str(row.get("video_s") or "").strip().replace(",", ".")
        try:
            value = float(raw)
        except ValueError:
            continue
        if value >= float(at) - 1e-6:
            # Millième de seconde comme les événements (``:g`` gardait 6 chiffres : 12832,878 s → 12832,9).
            row["video_s"] = f"{round(value + float(delta), 3):.3f}".rstrip("0").rstrip(".")
            moved += 1
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue(), moved
