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
import shutil
import subprocess
import tempfile
from pathlib import Path

from services.browser_capture_media import ffprobe_video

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
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError):
        return False


def manifest_path(video: Path) -> Path:
    return Path(video).with_name(Path(video).name + ".parts.json")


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
    rows, offset, signatures = [], 0.0, set()
    for index, part in enumerate(parts):
        meta = ffprobe_video(part)
        signatures.add((part.suffix.lower(), meta.get("width"), meta.get("height"), round(float(meta.get("fps") or 0), 2)))
        if not meta.get("ok") or float(meta.get("duration") or 0) <= 0:
            raise VideoPartsError(f"Partie {index + 1} ({names[index]}) illisible : aucune piste vidéo décodable.")
        duration = float(meta["duration"])
        rows.append({"index": index + 1, "name": str(names[index])[:160], "duration": round(duration, 3),
                     "offset": round(offset, 3)})
        offset += duration
    expected = offset
    ffmpeg = _ffmpeg()
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        listing = Path(tmp) / "parts.txt"
        listing.write_text("".join("file '" + str(p.resolve()).replace("'", "'\\''") + "'\n" for p in parts),
                           encoding="utf-8")
        method = "copy"
        # Copie de flux seulement si conteneur, résolution et cadence sont identiques ; sinon le
        # fichier copié aurait la bonne durée mais des images corrompues après la jonction.
        ok = len(signatures) == 1 and _run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0",
                   "-i", str(listing), "-c", "copy", "-movflags", "+faststart", str(target)], timeout)
        got = float(ffprobe_video(target).get("duration") or 0) if ok else 0.0
        if not ok or abs(got - expected) > max(DURATION_TOLERANCE_S, 0.01 * expected):
            # Encodages différents (téléphone + caméra, résolutions…) : réencodage commun.
            method = "reencode"
            if target.suffix.lower() not in {".mp4", ".m4v", ".mov"}:
                target = target.with_suffix(".mp4")  # H.264 : conteneur MP4
            inputs, filters = [], []
            for i, part in enumerate(parts):
                inputs += ["-i", str(part)]
                filters.append(f"[{i}:v:0]scale=1280:720:force_original_aspect_ratio=decrease,"
                               f"pad=1280:720:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=25,format=yuv420p[v{i}]")
            graph = ";".join(filters) + ";" + "".join(f"[v{i}]" for i in range(len(parts))) + \
                f"concat=n={len(parts)}:v=1:a=0[v]"
            ok = _run([ffmpeg, "-hide_banner", "-loglevel", "error", "-y", *inputs, "-filter_complex", graph,
                       "-map", "[v]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                       "-movflags", "+faststart", str(target)], timeout)
            got = float(ffprobe_video(target).get("duration") or 0) if ok else 0.0
            if not ok or abs(got - expected) > max(DURATION_TOLERANCE_S, 0.02 * expected):
                target.unlink(missing_ok=True)
                raise VideoPartsError(
                    f"Assemblage incomplet : {got:.1f} s obtenues pour {expected:.1f} s attendues. "
                    "Aucune analyse n'est lancée sur une vidéo tronquée.")
    manifest = {"file": target.name, "method": method, "duration": round(got, 3), "expected_duration": round(expected, 3),
                "parts": rows}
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
    manifest = concat_parts([existing, *[Path(p) for p in new_parts]], target,
                            names=[existing.name, *names], timeout=timeout)
    manifest["parts"] = merge_appended_rows(previous, existing.name, manifest)
    if len(manifest["parts"]) > MAX_PARTS:
        written = target.with_name(manifest["file"])
        written.unlink(missing_ok=True)
        manifest_path(written).unlink(missing_ok=True)
        raise VideoPartsError(f"Trop de parties vidéo (max {MAX_PARTS}).")
    manifest_path(target.with_name(manifest["file"])).write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    return manifest
