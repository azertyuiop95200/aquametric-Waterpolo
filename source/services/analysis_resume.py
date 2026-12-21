"""P1-849 : analyse vidéo coupée par un redémarrage du serveur (ou la fermeture du logiciel local) reprise toute seule.

Une analyse vit dans le processus : tué, il laissait un job « en cours » pour toujours, et les parties importées pas
encore assemblées restaient sur le disque sans que rien ne les relie au match (vidéo à renvoyer). Chaque analyse en
attente ou en cours a maintenant une fiche ``UPLOAD_DIR/.travaux/job_<id>.json`` (quoi refaire, avec quels fichiers),
effacée à la fin. Au démarrage, les fiches laissées par un autre processus sont reprises, dans l'ordre d'arrivée.

- La fiche est « touchée » toutes les 15 s par le processus qui travaille : une fiche récente n'est jamais reprise (deux
  serveurs sur le même disque pendant un déploiement).
- P1-852 : ``target`` / ``previous`` = fichier assemblé en cours d'écriture et vidéo qu'il remplace, notés avant
  l'assemblage : fini, rien n'est assemblé une seconde fois ; coupé, le fichier partiel est effacé.
- Analyse qui tuait le serveur à chaque fois : reprise 2 fois au plus, puis échec expliqué.
"""
from __future__ import annotations

import glob
import json
import os
import shutil
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

PROCESS = uuid.uuid4().hex
HEARTBEAT_S = 15.0
QUIET_S = 45.0
MAX_RESUMES = 2


def _folder(upload_dir: Path) -> Path:
    return Path(upload_dir) / ".travaux"


def _sheet(upload_dir: Path, job_id: int, kind: str = "", root: str = "") -> Path:
    # Suivi vidéo (P2-850) et capture YouTube (P1-851) : sans AnalysisJob ; ``job_id`` = identifiant du match.
    prefix = {"tracking": "suivi", "capture": "capture"}.get(kind, "job")
    session = f"_{Path(root).name}" if kind == "capture" else ""  # plusieurs liens d'un match : une fiche par capture
    return _folder(upload_dir) / f"{prefix}_{int(job_id)}{session}.json"


def _load(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".{uuid.uuid4().hex[:8]}.tmp")
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=True), encoding="utf-8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


@contextmanager
def tracked(upload_dir: Path, job_id: int, match_id: int, kind: str, **details):
    """Fiche de l'analyse pendant tout le bloc. Imbriqué (assemblage puis analyse) : la fiche passe à l'étape suivante.
    Sans disque pour l'écrire, l'analyse se fait quand même (elle ne serait simplement pas reprise)."""
    path = _sheet(upload_dir, job_id, kind, str(details.get("root") or ""))
    try:
        _save(path, {"process": PROCESS, "job_id": int(job_id), "match_id": int(match_id), "kind": kind,
                     "resumes": int(_load(path).get("resumes") or 0), **details})
    except OSError as exc:
        print(f"[analysis-resume] fiche du job {job_id} non écrite : {type(exc).__name__}: {exc}")
    stop = threading.Event()

    def beat():
        while not stop.wait(HEARTBEAT_S):
            try:
                os.utime(path)
            except OSError:
                pass
    threading.Thread(target=beat, daemon=True, name=f"analysis-sheet-{job_id}").start()
    try:
        yield
    finally:
        stop.set()
        path.unlink(missing_ok=True)


def note(upload_dir: Path, job_id: int, **details) -> None:
    """Complète la fiche d'une analyse en cours (sans fiche, rien : l'analyse n'est alors simplement pas reprise)."""
    path = _sheet(upload_dir, job_id)
    data = _load(path)
    if data:
        try:
            _save(path, {**data, **details})
        except OSError as exc:
            print(f"[analysis-resume] fiche du job {job_id} non complétée : {type(exc).__name__}: {exc}")


def remove_quietly(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:  # Windows : encore ouvert par un ffmpeg qui a survécu au logiciel
        pass


def drop_assembly(upload_dir: Path, target: str) -> None:
    """Efface un assemblage jamais terminé : fichier, manifeste et dossier de segments, tous préfixés par ce nom unique."""
    if "_parts_" not in (target or "") or Path(target).name != target:
        return
    for path in Path(upload_dir).glob(f"{glob.escape(target)}*"):
        if path.is_dir():
            shutil.rmtree(path, ignore_errors=True)
        else:
            remove_quietly(path)


def left_behind(upload_dir: Path) -> list[Path]:
    """Fiches écrites par un autre processus, de la plus ancienne analyse à la plus récente."""
    rows = [(data.get("job_id"), path) for path in _folder(upload_dir).glob("*_*.json")
            if (data := _load(path)).get("process") != PROCESS]
    return [path for _, path in sorted(rows, key=lambda row: row[0] if isinstance(row[0], int) else 0)]


def surviving(upload_dir: Path, name: str) -> str:
    """Fichier encore présent pour ``name`` : lui-même, ou sa conversion .mp4 terminée (l'original est alors effacé)."""
    path = Path(upload_dir) / Path(name or "").name
    if not Path(name or "").name:
        return ""
    converted = [path.with_suffix(".mp4"), path.with_name(path.stem + "_conv.mp4")]
    if path.is_file():
        for partial in converted:  # conversion coupée au milieu : recommencée depuis l'original
            if partial != path:
                remove_quietly(partial)
        return path.name
    return next((c.name for c in converted if c.is_file()), "")


def _fail(db, job, match, message: str) -> None:
    job.status, job.message = "failed", message
    if match is not None:
        match.status = "analysis_failed"
    db.commit()


def _resume_tracking(path: Path, sheet: dict):
    """P2-850 : suivi vidéo coupé (avant : « en cours » pendant 3 h, relance et suppression du match refusées)."""
    import tracking_routes
    from datetime import datetime, timezone
    from db import SessionLocal
    with SessionLocal() as db:
        row = tracking_routes._row(db, int(sheet.get("match_id") or 0))
        if row is None or row.status not in {"queued", "running"}:
            path.unlink(missing_ok=True)
            return None
        resumes = int(sheet.get("resumes") or 0) + (1 if row.status == "running" else 0)
        row.updated_at = datetime.now(timezone.utc)
        if resumes > MAX_RESUMES:
            row.status, row.message = "failed", ("Le serveur s’est arrêté plusieurs fois pendant ce suivi (mémoire insuffisante "
                                                 "pour cette vidéo ?). Relance-le sur un passage plus court.")
            db.commit()
            path.unlink(missing_ok=True)
            return None
        row.status, row.progress, row.message = "queued", 0, "Reprise automatique après un redémarrage du serveur."
        match_id = row.match_id
        db.commit()
    _save(path, {**sheet, "process": PROCESS, "resumes": resumes})
    return tracking_routes.run_tracking, (match_id,)


def _resume_capture(path: Path, sheet: dict):
    """P1-851 : le rapport de la capture est déjà publié ; restent la vérification des images et les extraits."""
    import capture_turbo_routes_v16 as v16
    from db import SessionLocal
    from models import Match
    from services import match_activity
    from services.capture_state_io import write_state_atomic
    root = Path(str(sheet.get("root") or ""))
    with SessionLocal() as db:
        match = db.get(Match, int(sheet.get("match_id") or 0))
        match_id = match.id if match is not None else None
    state = _load(root / "progress.json") if str(sheet.get("root") or "") else {}
    resumes = int(sheet.get("resumes") or 0) + (0 if state.get("wait_message") else 1)
    if match_id is None or not state or resumes > MAX_RESUMES:
        if match_id is not None and state:  # la page propose alors de relancer les extraits
            state.update(enrichment_status="failed", media_status="failed", media_updated_at=time.time())
            state.pop("wait_message", None)
            write_state_atomic(root, state)
            marker = v16._read_report_marker(root)
            if marker and marker.get("enrichment_status") in {"queued", "running"}:
                v16._write_report_marker(root, {**state, **marker, "enrichment_status": "failed"})
        path.unlink(missing_ok=True)
        return None
    state["media_updated_at"] = time.time()
    write_state_atomic(root, state)
    _save(path, {**sheet, "process": PROCESS, "resumes": resumes})
    return (match_activity.tracked(match_id, v16.complete_published_capture),
            (match_id, str(root), float(sheet.get("start") or 0), float(sheet.get("total_duration") or 0),
             float(sheet.get("rate") or 1), int(sheet.get("segments") or 1)))


def _resume(upload_dir: Path, path: Path):
    """Fonction à lancer pour reprendre cette fiche, ou None (terminé, match supprimé, trop de reprises…)."""
    import video_action_routes as routes
    from db import SessionLocal
    from models import AnalysisJob, Match
    sheet = _load(path)
    if sheet.get("kind") == "tracking":
        return _resume_tracking(path, sheet)
    if sheet.get("kind") == "capture":
        return _resume_capture(path, sheet)
    names = [str(n) for n in sheet.get("parts") or []]
    target = str(sheet.get("target") or "")

    def drop(assembled=False):
        for name in names:
            while left := surviving(upload_dir, name):  # l'original, ou sa conversion terminée
                remove_quietly(Path(upload_dir) / left)
                if (Path(upload_dir) / left).exists():
                    break
        if not assembled:
            drop_assembly(upload_dir, target)
        path.unlink(missing_ok=True)
    with SessionLocal() as db:
        job = db.get(AnalysisJob, sheet.get("job_id") or 0)
        match = db.get(Match, sheet.get("match_id") or 0)
        assembled = bool(target) and match is not None and Path(match.video_path or "").stem == target
        if job is None or match is None or job.match_id != match.id or job.status not in {"queued", "running"}:
            drop(assembled)
            return None
        started = job.status == "running"
        resumes = int(sheet.get("resumes") or 0) + (1 if started else 0)  # en attente : pas elle qui a arrêté le serveur
        if resumes > MAX_RESUMES:
            _fail(db, job, match, "Le serveur s’est arrêté plusieurs fois pendant cette analyse (mémoire insuffisante pour cette "
                                  "vidéo ?). Les données déjà enregistrées restent disponibles. Exporte la vidéo en 720p ou "
                                  "importe-la en plusieurs parties, puis relance l’analyse.")
            drop(assembled)
            return None
        kind, audio = sheet.get("kind"), bool(sheet.get("audio", True))
        args = (match.id, job.id)
        if assembled and kind in {"parts", "append"}:  # arrêté entre l'enregistrement de la vidéo et le ménage
            previous = Path(str(sheet.get("previous") or "")).name
            if previous and previous != match.video_path:
                from services.video_parts import manifest_path
                remove_quietly(Path(upload_dir) / previous)
                remove_quietly(manifest_path(Path(upload_dir) / previous))
            drop(assembled)
            kind = "analysis"
        elif target:
            drop_assembly(upload_dir, target)
        if kind in {"parts", "append"}:
            present = [surviving(upload_dir, name) for name in names]
            if names and all(present):
                originals = [str(n) for n in sheet.get("names") or names]
                if kind == "parts":
                    work = (routes.upload_parts_background, (*args, present, originals, audio))
                else:
                    work = (routes.append_parts_background, (*args, present, originals, audio, sheet.get("position")))
            elif any(present) or not match.video_path:
                _fail(db, job, match, "Le serveur a redémarré pendant l’assemblage des fichiers vidéo et une partie manque : "
                                      "importe de nouveau ces fichiers.")
                drop()
                return None
            else:  # assemblage déjà fini (parties effacées, vidéo du match enregistrée) : reste l'analyse
                kind = "analysis"
        if kind == "analysis":
            current = surviving(upload_dir, match.video_path or "")
            if not current:
                _fail(db, job, match, "Le serveur a redémarré et le fichier vidéo n’y est plus : importe-le de nouveau.")
                drop(assembled)
                return None
            match.video_path = current
            work = (routes.upload_analysis_background, (*args, audio))
        elif kind not in {"parts", "append"}:
            path.unlink(missing_ok=True)
            return None
        job.status, job.progress = "queued", 0
        job.message = "Reprise automatique après un redémarrage du serveur."
        match.status = "analysis_queued"
        db.commit()
    _save(path, {**sheet, "process": PROCESS, "resumes": resumes})  # comptée avant de recommencer
    return work


def resume_all(upload_dir: Path, sleep=time.sleep) -> int:
    """Reprend les analyses interrompues ; chacune attend son tour dans la file de P1-845."""
    resumed = 0
    for path in left_behind(upload_dir):
        try:
            while (quiet := time.time() - path.stat().st_mtime) < QUIET_S:  # l'autre serveur travaille peut-être encore
                sleep(min(5.0, QUIET_S - quiet + 0.1))
            work = _resume(upload_dir, path)
        except FileNotFoundError:
            continue  # terminée entre temps par l'autre serveur
        except Exception as exc:  # une fiche abîmée n'empêche pas de reprendre les suivantes
            print(f"[analysis-resume] {path.name} non reprise : {type(exc).__name__}: {exc}")
            continue
        if work is None:
            continue
        print(f"[analysis-resume] {path.name} : analyse reprise après redémarrage")
        threading.Thread(target=work[0], args=work[1], daemon=True, name=f"resume-{path.stem}").start()
        resumed += 1
        sleep(0.2)  # ordre d'arrivée gardé dans la file
    return resumed


def resume_in_background(upload_dir: Path) -> None:
    """Au démarrage du serveur : rien à faire dans le cas courant (aucune fiche), sinon hors du démarrage."""
    if left_behind(upload_dir):
        threading.Thread(target=resume_all, args=(Path(upload_dir),), daemon=True, name="analysis-resume").start()
