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


def _has_audio(path: Path) -> bool:
    """Vrai si le fichier a une piste audio décodable (ffprobe ; faux si ffprobe manque)."""
    exe = shutil.which("ffprobe")
    if not exe:
        return False
    try:
        out = subprocess.run([exe, "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=index",
                              "-of", "csv=p=0", str(path)], capture_output=True, text=True, timeout=60)
    except (subprocess.TimeoutExpired, OSError):
        return False
    return out.returncode == 0 and bool(out.stdout.strip())


AUDIO_NORM = "aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo"


def _reencode(inputs: list[str], video_chains: list[str], audio_chains: list[str] | None, target: Path,
              timeout: float) -> bool:
    """Concatène les segments normalisés. Avec ``audio_chains`` (une par segment vidéo), la piste son est
    gardée (détection des sifflets) ; si ce réencodage échoue, nouvel essai sans le son."""
    n = len(video_chains)
    if audio_chains:
        graph = ";".join(video_chains + audio_chains) + ";" + "".join(f"[s{i}v][s{i}a]" for i in range(n)) + \
            f"concat=n={n}:v=1:a=1[v][a]"
        if _run([_ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", *inputs, "-filter_complex", graph,
                 "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
                 "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(target)], timeout):
            return True
    graph = ";".join(video_chains) + ";" + "".join(f"[s{i}v]" for i in range(n)) + f"concat=n={n}:v=1:a=0[v]"
    return _run([_ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", *inputs, "-filter_complex", graph,
                 "-map", "[v]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-movflags", "+faststart",
                 str(target)], timeout)


def _target_size(metas: list[dict]) -> tuple[int, int]:
    """Cadre commun du réencodage : 1920×1080 dès qu'une partie est en ≥ 1080 lignes (le suivi, les numéros de
    bonnet et le ballon ont besoin de la pleine définition), sinon 1280×720 comme avant."""
    tallest = max((int(m.get("height") or 0) for m in metas), default=0)
    return (1920, 1080) if tallest >= 1000 else (1280, 720)


def _norm(size: tuple[int, int]) -> str:
    w, h = size
    return (f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,"
            "setsar=1,fps=25,format=yuv420p")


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
    rows, offset, signatures, metas = [], 0.0, set(), []
    for index, part in enumerate(parts):
        meta = ffprobe_video(part)
        metas.append(meta)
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
            inputs, filters, audio = [], [], []
            keep_audio = all(_has_audio(part) for part in parts)
            for i, part in enumerate(parts):
                inputs += ["-i", str(part)]
                filters.append(f"[{i}:v:0]{_norm(_target_size(metas))}[s{i}v]")
                audio.append(f"[{i}:a:0]asetpts=PTS-STARTPTS,{AUDIO_NORM}[s{i}a]")
            # Le son est gardé quand toutes les parties en ont (sifflets) ; sinon vidéo seule.
            ok = _reencode(inputs, filters, audio if keep_audio else None, target, timeout)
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
    base = ffprobe_video(existing)
    if not base.get("ok") or float(base.get("duration") or 0) <= 0:
        raise VideoPartsError("La vidéo déjà importée est illisible.")
    new_rows, metas = [], [base]
    for index, part in enumerate(new_parts):
        meta = ffprobe_video(part)
        metas.append(meta)
        if not meta.get("ok") or float(meta.get("duration") or 0) <= 0:
            raise VideoPartsError(f"Partie ajoutée {index + 1} ({names[index]}) illisible : aucune piste vidéo décodable.")
        new_rows.append({"name": str(names[index])[:160], "duration": round(float(meta["duration"]), 3)})
    rows, at, inserted = insert_rows(previous, existing.name, float(base["duration"]), new_rows, position)
    expected = float(base["duration"]) + inserted
    norm = _norm(_target_size(metas))
    if target.suffix.lower() not in {".mp4", ".m4v", ".mov"}:
        target = target.with_suffix(".mp4")
    target.parent.mkdir(parents=True, exist_ok=True)
    # Entrées : 0 = début de l'ancienne vidéo, 1..n = nouvelles parties, n+1 = suite de l'ancienne vidéo.
    inputs, filters, audio = ["-i", str(existing)], [], []
    keep_audio = _has_audio(existing) and all(_has_audio(part) for part in new_parts)
    if at > 0:
        k = len(filters)
        filters.append(f"[0:v:0]trim=end={at:.3f},setpts=PTS-STARTPTS,{norm}[s{k}v]")
        audio.append(f"[0:a:0]atrim=end={at:.3f},asetpts=PTS-STARTPTS,{AUDIO_NORM}[s{k}a]")
    for i, part in enumerate(new_parts, start=1):
        inputs += ["-i", str(part)]
        k = len(filters)
        filters.append(f"[{i}:v:0]setpts=PTS-STARTPTS,{norm}[s{k}v]")
        audio.append(f"[{i}:a:0]asetpts=PTS-STARTPTS,{AUDIO_NORM}[s{k}a]")
    tail = len(new_parts) + 1
    inputs += ["-i", str(existing)]
    k = len(filters)
    filters.append(f"[{tail}:v:0]trim=start={at:.3f},setpts=PTS-STARTPTS,{norm}[s{k}v]")
    audio.append(f"[{tail}:a:0]atrim=start={at:.3f},asetpts=PTS-STARTPTS,{AUDIO_NORM}[s{k}a]")
    ok = _reencode(inputs, filters, audio if keep_audio else None, target, timeout)
    got = float(ffprobe_video(target).get("duration") or 0) if ok else 0.0
    if not ok or abs(got - expected) > max(DURATION_TOLERANCE_S, 0.02 * expected):
        target.unlink(missing_ok=True)
        raise VideoPartsError(f"Insertion incomplète : {got:.1f} s obtenues pour {expected:.1f} s attendues. "
                              "La vidéo déjà importée est conservée telle quelle.")
    manifest = {"file": target.name, "method": "reencode", "duration": round(got, 3),
                "expected_duration": round(expected, 3), "parts": rows,
                "inserted_at": at, "inserted_duration": inserted}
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
            row["video_s"] = f"{value + float(delta):g}"
            moved += 1
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue(), moved
