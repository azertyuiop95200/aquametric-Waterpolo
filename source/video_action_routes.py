"""Owned progress, resumable action analysis and every action's video evidence."""
from __future__ import annotations

import json
from contextlib import contextmanager
from pathlib import Path
from threading import Lock, get_ident
from datetime import datetime, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from db import SessionLocal, get_db
from models import AnalysisJob, Match, MediaArtifact, VideoActionAnalysis
from services.analysis_slots import analysis_slot
from services.video_action_provider import provider_configuration
from services.video_action_report import action_report, run_progress
from services.video_action_runner import play_windows, run_video_actions

router = APIRouter()
_CLIP_LOCK = Lock()


_RUNNING_UPLOADS: set[int] = set()
_RUNNING_LOCK = Lock()
# P1-351 : fil d'exécution propriétaire de l'analyse de chaque match (+ profondeur : l'assemblage des parties appelle
# lui-même ``upload_analysis_background`` dans le même fil). Un 2ᵉ fil ne lance JAMAIS une analyse concurrente.
_RUNNING_OWNERS: dict[int, tuple[int, int]] = {}
_START_LOCK = Lock()
WORKFLOW_BUSY = "Une analyse vidéo est déjà en cours pour ce match."


def workflow_active(db, match_id):
    # Une analyse réellement en cours dans ce processus reste active même au-delà de 20 min
    # (match complet sur une petite instance) : pas de second lancement concurrent.
    with _RUNNING_LOCK:
        if int(match_id) in _RUNNING_UPLOADS:
            return True
    job = db.scalar(select(AnalysisJob).where(AnalysisJob.match_id == match_id, AnalysisJob.stage == "video_workflow")
                    .order_by(AnalysisJob.id.desc()))
    return bool(job and job.status in {"running", "queued"} and
                datetime.now(timezone.utc).timestamp() - job.created_at.replace(tzinfo=timezone.utc).timestamp() < 1200)


@contextmanager
def workflow_start_guard(db, match_id, detail: str = WORKFLOW_BUSY):
    """P1-351 : vérification « aucune analyse en cours » + création du job, d'un seul tenant.

    Sans ce verrou, deux clics rapprochés (« Lancer l'analyse », import, ajout de parties) passaient tous deux la
    vérification avant que l'un ait enregistré son job : deux analyses tournaient en même temps sur le même match.
    L'appelant crée et enregistre son job DANS le bloc ; analyse déjà en cours = HTTPException 409.
    """
    with _START_LOCK:
        if workflow_active(db, match_id):
            raise HTTPException(status_code=409, detail=detail)
        yield


def _claim_run(match_id) -> bool:
    mid, me = int(match_id), get_ident()
    with _RUNNING_LOCK:
        owner = _RUNNING_OWNERS.get(mid)
        if owner is not None and owner[0] != me:
            return False
        _RUNNING_OWNERS[mid] = (me, (owner[1] if owner else 0) + 1)
        _RUNNING_UPLOADS.add(mid)
        return True


def _release_run(match_id) -> None:
    mid = int(match_id)
    with _RUNNING_LOCK:
        owner = _RUNNING_OWNERS.get(mid)
        if owner is None or owner[1] <= 1:
            _RUNNING_OWNERS.pop(mid, None)
            _RUNNING_UPLOADS.discard(mid)
        else:
            _RUNNING_OWNERS[mid] = (owner[0], owner[1] - 1)


def _show_wait(job_id):
    """P1-845 : la page résultat dit combien d'analyses passent avant (état « en attente » gardé)."""
    def show(ahead):
        from services.analysis_slots import waiting_message
        with SessionLocal() as db:
            job = db.get(AnalysisJob, job_id)
            if job is not None and job.status == "queued":
                job.message = waiting_message(ahead)
                db.commit()
    return show


def _sheet(job_id, match_id, kind, **details):
    """P1-849 : fiche sur le disque, pour reprendre l'analyse si le serveur redémarre avant la fin."""
    from analysis_product_routes import UPLOAD_DIR
    from services.analysis_resume import tracked
    return tracked(UPLOAD_DIR, job_id, match_id, kind, **details)


def _assembly_target(job_id, match, suffix) -> Path:
    """P1-852 : fichier assemblé sous un nom neuf, noté dans la fiche AVANT d'être écrit : après un arrêt du serveur, la
    reprise sait si l'assemblage était fini (c'est la vidéo du match) ou à jeter (fichier partiel de plusieurs Go)."""
    import uuid
    from analysis_product_routes import UPLOAD_DIR
    from services.analysis_resume import note
    target = UPLOAD_DIR / f"u{match.owner_id}_t{match.team_id}_m{match.id}_parts_{uuid.uuid4().hex[:8]}{suffix}"
    note(UPLOAD_DIR, job_id, target=target.stem, previous=Path(match.video_path or "").name)
    return target


def _assembly_error(exc, what) -> str:
    """Raison lisible ; une panne imprévue (disque plein…) laissait avant l'analyse « en cours » pour toujours."""
    from services.upload_guard import DISK_FULL_MESSAGE, is_disk_full
    from services.video_convert import VideoConvertError
    from services.video_parts import VideoPartsError
    if isinstance(exc, (VideoPartsError, VideoConvertError)):
        return str(exc)
    print(f"[upload-analysis] {what} : {type(exc).__name__}: {exc}")
    return DISK_FULL_MESSAGE if is_disk_full(exc) else "le traitement s’est interrompu. Importe de nouveau ces fichiers."


def _drop_duplicate_run(match_id, job_id, part_names=()) -> None:
    """Demande arrivée pendant une analyse du même match : son job est retiré (la page résultat continue de suivre
    l'analyse en cours) et ses fichiers de parties, jamais assemblés, supprimés. Rien n'est inventé ni écrasé."""
    from analysis_product_routes import UPLOAD_DIR
    for name in part_names or ():
        (UPLOAD_DIR / Path(name).name).unlink(missing_ok=True)
    with SessionLocal() as db:
        job = db.get(AnalysisJob, job_id)
        if job is not None and job.status == "queued":
            db.delete(job)
            db.commit()
    print(f"[upload-analysis] match {match_id} : analyse déjà en cours, demande en double (job {job_id}) ignorée")


def _owned(match_id, request, db):
    from analysis_product_routes import _owned_match
    return _owned_match(match_id, request, db)


def run_capture_actions(match_id: int, root_value: str):
    from capture_turbo_routes import _read_state
    with SessionLocal() as db:
        match = db.get(Match, match_id)
        if match:
            root = Path(root_value)
            run_video_actions(db, match, root / "capture.webm", capture_state=_read_state(root),
                              play_windows=play_windows(db, match))


def run_upload_actions(match_id):
    from analysis_product_routes import UPLOAD_DIR
    with SessionLocal() as db:
        match = db.get(Match, match_id)
        if match and match.video_source == "upload" and match.video_path:
            run_video_actions(db, match, UPLOAD_DIR / Path(match.video_path).name, play_windows=play_windows(db, match))


def upload_analysis_background(match_id, job_id, include_audio):
    if not _claim_run(match_id):
        _drop_duplicate_run(match_id, job_id)
        return
    try:
        with _sheet(job_id, match_id, "analysis", audio=bool(include_audio)), analysis_slot(_show_wait(job_id)):
            _upload_analysis(match_id, job_id, include_audio)
    finally:
        _release_run(match_id)


def _upload_analysis(match_id, job_id, include_audio):
    from analysis_product_routes import UPLOAD_DIR, EVIDENCE_DIR
    from services.complete_analysis_runner import EXACT_EVIDENCE, run_complete_analysis
    from services.deep_analysis_sequences import materialize_deep_sequence_pack
    from services.analysis_product import build_exact_evidence_pack
    with SessionLocal() as db:
        match, job = db.get(Match, match_id), db.get(AnalysisJob, job_id)
        if not match or not job:
            return
        job.status, job.message = "running", "Lecture vidéo, score et reconnaissance des actions en cours."
        match.status = "analysis_running"
        db.commit()
        stats_saved = False  # P3-1554 : le message d'échec dit si la lecture du tableau était déjà enregistrée
        previous = _previous_file_analysis_at(db, match)  # P2-1556 : analyse relancée, résultats précédents affichés
        try:  # conversion comprise : une panne imprévue y laissait l'analyse « en cours » (P1-852)
            if not _convert_stored_video(db, match, job, UPLOAD_DIR):
                return
            run_complete_analysis(db, match, UPLOAD_DIR, EVIDENCE_DIR, include_audio=include_audio)
            stats_saved = True
            job.progress, job.message = 90, "Statistiques enregistrées, préparation des extraits."
            db.commit()
            materialize_deep_sequence_pack(db, match, UPLOAD_DIR, EVIDENCE_DIR,
                                           max_targets=72, max_clips=48, max_image_targets=72, triple_frames=48)
            # P3-92 : preuves exactes après la galerie : seuls les instants qu'elle ne couvre pas sont découpés.
            # Complément facultatif : son échec ne fait pas échouer une analyse dont statistiques et galerie existent.
            try:
                build_exact_evidence_pack(db, match, UPLOAD_DIR, EVIDENCE_DIR, **EXACT_EVIDENCE)
            except Exception as exc:
                db.rollback()
                print(f"[upload-analysis] match {match_id} : preuves exactes non découpées : {type(exc).__name__}: {exc}")
            job.status, job.progress, job.message = "complete", 100, "Traitement terminé ; le rapport indique la couverture et les mesures disponibles."
            match.status = "analysis_ready"
        except Exception as exc:
            db.rollback()
            job.status, job.message = "failed", _failure_message(exc, stats_saved=stats_saved, previous_at=previous)
            match.status = "analysis_failed"
            print(f"[upload-analysis] match {match_id} : {type(exc).__name__}: {exc}")
        db.commit()


FAILED_BEFORE_RESULTS = "Le traitement s’est interrompu. Pour réessayer, relance l’analyse."
FAILED_AFTER_STATS = ("Le traitement s’est interrompu pendant la préparation des extraits vidéo : la lecture du tableau de "
                      "score était déjà enregistrée (résultats ci-dessous, à vérifier) ; seuls les extraits vidéo "
                      "manquent. Pour les refaire, relance l’analyse.")


def _previous_file_analysis_at(db, match):
    """P2-1556 : date de la dernière analyse automatique enregistrée sur CE fichier vidéo (même nom inscrit par P1-65).

    Une analyse d'une autre version de la vidéo (P1-65) ou d'une capture du lien (P1-1549 / P1-1550) n'est pas affichée
    comme actuelle : rien n'est renvoyé dans ces cas."""
    from models import AutonomousAnalysis
    from services.analysis_source import SOURCE_KEY, source_video_name
    try:  # jamais bloquant : sans date, le message d'échec reste le message générique
        current = source_video_name(getattr(match, "video_source", None), getattr(match, "video_path", None))
        if not current:
            return None
        row = db.scalar(select(AutonomousAnalysis).where(AutonomousAnalysis.match_id == match.id)
                        .order_by(AutonomousAnalysis.id.desc()).limit(1))
        summary = json.loads(row.summary_json or "{}") if row else {}
    except Exception:
        return None
    if not row or not isinstance(summary, dict) or summary.get(SOURCE_KEY) != current:
        return None
    return row.created_at or datetime.now(timezone.utc)


def _previous_note(previous_at) -> str:
    when = previous_at.strftime("%d/%m/%Y à %H:%M UTC") if hasattr(previous_at, "strftime") else ""
    return ("Rien de la nouvelle analyse n’a été enregistré : les lectures du tableau et candidats affichés ci-dessous "
            f"sont ceux de l’analyse précédente de ce même fichier{f' (enregistrée le {when})' if when else ''}, "
            "inchangés (à vérifier).")


def _failure_message(exc, stats_saved: bool = False, previous_at=None) -> str:
    """P1-344 : vidéo illisible = message qui dit quoi faire.

    P3-1554 : autres erreurs : avant, toujours « Consulte les résultats enregistrés et relance l’analyse », y compris quand
    rien n'était enregistré (la page ajoutait « Aucune lecture du tableau … n’a été enregistré ») ; et une panne des extraits
    APRÈS l'enregistrement des statistiques n'était dite nulle part sous « échec … (détail ci-dessous) »."""
    if stats_saved:
        return FAILED_AFTER_STATS
    from services.analysis_failure import unreadable_video_message
    message = unreadable_video_message(exc) or FAILED_BEFORE_RESULTS
    if previous_at is not None:
        # P2-1556 : analyse relancée qui échoue avant d'enregistrer : la page montre encore l'analyse précédente,
        # sous « s’est arrêtée avant la fin » ; sans cette phrase, ces lectures passaient pour celles de la relance.
        if message == FAILED_BEFORE_RESULTS:
            return "Le traitement s’est interrompu. " + _previous_note(previous_at) + " Pour réessayer, relance l’analyse."
        return message + " " + _previous_note(previous_at)
    return message


def _convert_stored_video(db, match, job, upload_dir) -> bool:
    """P2-119 : vidéo importée en .mkv / .avi… convertie en .mp4 (lisible dans le rapport) avant l'analyse."""
    from services.video_convert import VideoConvertError, convert_to_mp4, needs_conversion
    stored = getattr(match, "video_path", "") or ""
    source = Path(upload_dir) / Path(stored).name
    if not (stored and needs_conversion(source) and source.is_file()):
        if stored and source.is_file():
            # P1-294 : enregistrement de navigateur / d'écran sans durée (WebM de MediaRecorder) : durée et index
            # réécrits en place (copie de flux) pour que le suivi vidéo, les extraits et le lecteur aient une durée.
            from services.video_duration import ensure_known_duration
            ensure_known_duration(source)
        return True
    from services.video_convert import conversion_label
    base_message = f"Conversion de la vidéo {conversion_label(source)} (lecture dans le rapport)"
    job.message = base_message + "."
    db.commit()

    try:
        written, _ = convert_to_mp4(source, progress=_job_progress(db, job, base_message))
    except VideoConvertError as exc:
        job.status, job.message = "failed", f"Import impossible : {exc}"[:500]
        match.status = "analysis_failed"
        db.commit()
        return False
    match.video_path = written.name
    from services.video_parts import original_name_path
    try:  # P1-2562 : le nom d'origine suit la vidéo convertie
        if original_name_path(source).is_file() and Path(written).resolve() != Path(source).resolve():
            original_name_path(source).replace(original_name_path(Path(written)))
    except OSError:
        pass
    job.message = "Lecture vidéo, score et reconnaissance des actions en cours."
    db.commit()
    return True


def _job_progress(db, job, text):
    """P2-123 : rappel de progression de conversion -> message du job (une erreur de base n'arrête rien)."""
    def report(fraction):
        try:
            job.message = f"{text} : {int(fraction * 100)} %."
            db.commit()
        except Exception:
            db.rollback()
    return report


def _convert_parts(parts: list, db=None, job=None) -> list:
    """P2-119 : parties .mkv / .avi… converties en .mp4 avant assemblage (lève VideoConvertError).

    P2-123 : avec ``db`` et ``job``, le message du job indique la partie convertie et le pourcentage."""
    from services.video_convert import convert_to_mp4, needs_conversion
    converted = []
    try:
        for index, part in enumerate(parts):
            if not (needs_conversion(part) and part.is_file()):
                converted.append(part)
                continue
            progress = None
            if db is not None and job is not None:
                from services.video_convert import CONVERT_EXTENSIONS, conversion_label
                text = (f"Conversion de la partie {index + 1}/{len(parts)} ({part.suffix}) en .mp4"
                        if part.suffix.lower() in CONVERT_EXTENSIONS
                        else f"Conversion de la partie {index + 1}/{len(parts)} ({conversion_label(part)})")
                progress = _job_progress(db, job, text)
                progress(0.0)
            converted.append(convert_to_mp4(part, progress=progress)[0])
    except Exception:
        for done, original in zip(converted, parts):
            if done != original:
                done.unlink(missing_ok=True)  # les originaux restants sont supprimés par l'appelant
        raise
    return converted


def upload_parts_background(match_id, job_id, part_names, original_names, include_audio):
    """Plusieurs fichiers d'un même match : assemblage en une chronologie, puis workflow normal."""
    if not _claim_run(match_id):
        _drop_duplicate_run(match_id, job_id, part_names)
        return
    try:
        with (_sheet(job_id, match_id, "parts", parts=list(part_names), names=list(original_names), audio=bool(include_audio)),
              analysis_slot(_show_wait(job_id))):
            _assemble_then_analyse(match_id, job_id, part_names, original_names, include_audio)
    finally:
        _release_run(match_id)


def _assemble_then_analyse(match_id, job_id, part_names, original_names, include_audio):
    from analysis_product_routes import UPLOAD_DIR
    from services.analysis_resume import drop_assembly, remove_quietly
    from services.video_parts import concat_parts
    parts = [UPLOAD_DIR / Path(name).name for name in part_names]
    with SessionLocal() as db:
        match, job = db.get(Match, match_id), db.get(AnalysisJob, job_id)
        if not match or not job:
            return
        job.status, job.progress = "running", 2
        job.message = f"Assemblage des {len(parts)} parties vidéo dans l’ordre importé."
        match.status = "analysis_running"
        db.commit()
        target = None
        try:
            parts = _convert_parts(parts, db, job)
            suffixes = {p.suffix.lower() for p in parts}
            target = _assembly_target(job_id, match, suffixes.pop() if len(suffixes) == 1 else ".mp4")
            manifest = concat_parts(parts, target, names=list(original_names))
            match.video_path = manifest["file"]
            db.commit()  # AVANT d'effacer les parties : un arrêt entre les deux perdait la vidéo (P1-852)
        except Exception as exc:
            db.rollback()
            job.status, job.message = "failed", f"Assemblage impossible : {_assembly_error(exc, 'assemblage')}"[:500]
            match.status = "analysis_failed"
            db.commit()
            if target is not None:
                drop_assembly(UPLOAD_DIR, target.stem)
            return
        finally:
            for part in parts:
                remove_quietly(part)
    upload_analysis_background(match_id, job_id, include_audio)


def append_parts_background(match_id, job_id, part_names, original_names, include_audio, position=None):
    """Nouvelles parties ajoutées à la fin (P2-62) ou insérées avant la partie ``position`` (P2-64, 0 = au début)
    d'une vidéo déjà importée, puis workflow normal."""
    if not _claim_run(match_id):
        _drop_duplicate_run(match_id, job_id, part_names)
        return
    try:
        with (_sheet(job_id, match_id, "append", parts=list(part_names), names=list(original_names), audio=bool(include_audio),
                     position=position), analysis_slot(_show_wait(job_id))):
            _append_then_analyse(match_id, job_id, part_names, original_names, include_audio, position)
    finally:
        _release_run(match_id)


def _append_then_analyse(match_id, job_id, part_names, original_names, include_audio, position=None):
    from analysis_product_routes import UPLOAD_DIR
    from services.analysis_resume import drop_assembly, remove_quietly
    from services.video_parts import VideoPartsError, append_parts, insert_parts, manifest_path
    parts = [UPLOAD_DIR / Path(name).name for name in part_names]
    with SessionLocal() as db:
        match, job = db.get(Match, match_id), db.get(AnalysisJob, job_id)
        if not match or not job:
            for part in parts:
                remove_quietly(part)
            return
        existing = UPLOAD_DIR / Path(match.video_path or "").name
        job.status, job.progress = "running", 2
        from services.accords import nb
        n_parts = nb(len(parts), "partie", "parties")
        job.message = (f"Ajout de {n_parts} à la fin de la vidéo importée." if position is None else
                       f"Insertion de {n_parts} avant la partie {int(position) + 1} de la vidéo importée.")
        match.status = "analysis_running"
        db.commit()
        target = _assembly_target(job_id, match, ".mp4")
        try:
            if not match.video_path or not existing.is_file():
                raise VideoPartsError("la vidéo déjà importée est introuvable.")
            parts = _convert_parts(parts, db, job)
            if position is None:
                manifest = append_parts(existing, parts, target, names=list(original_names))
            else:
                manifest = insert_parts(existing, parts, target, names=list(original_names), position=int(position))
            match.video_path = manifest["file"]
            shifted = _shift_after_insertion(db, match, manifest) if position is not None else ""
            # Un suivi vidéo déjà calculé ne couvre que l'ancienne vidéo : il n'est plus présenté comme celui du match
            # entier (distances partielles), il faut le relancer.
            from match_stats_models import MatchTracking
            tracking = db.scalar(select(MatchTracking).where(MatchTracking.match_id == match.id))
            if tracking and tracking.status in {"done", "failed"}:
                tracking.status, tracking.progress = "calibrated", 0
                tracking.message = "Vidéo complétée par de nouvelles parties : relancer le suivi pour couvrir le match entier."
            if shifted:
                job.message = shifted[:500]
            # P1-852 : vidéo du match, instants décalés et suivi enregistrés ensemble, AVANT d'effacer l'ancienne vidéo et
            # les nouvelles parties. Avant, un arrêt entre les deux perdait la vidéo entière du match.
            db.commit()
        except Exception as exc:
            db.rollback()
            job.status = "failed"
            job.message = (f"Ajout impossible : {_assembly_error(exc, 'ajout de parties')} "
                           "La vidéo déjà importée est conservée telle quelle.")[:500]
            match.status = "analysis_failed"
            db.commit()
            drop_assembly(UPLOAD_DIR, target.stem)
            return
        finally:
            for part in parts:
                remove_quietly(part)
        written = UPLOAD_DIR / manifest["file"]
        if written.resolve() != existing.resolve():
            remove_quietly(existing)
            remove_quietly(manifest_path(existing))
            from services.video_parts import original_name_path
            remove_quietly(original_name_path(existing))  # P1-2562 : nom gardé dans le nouveau manifeste
    upload_analysis_background(match_id, job_id, include_audio)


def _shift_after_insertion(db, match, manifest) -> str:
    """P2-64 : après insertion d'une partie au milieu, les instants vidéo déjà codés (codage statistique, événements
    manuels) situés après la coupe sont décalés de la durée insérée, pour pointer encore sur la même action."""
    from services.video_parts import shift_video_seconds
    from match_stats_models import MatchStatCoding
    from models import Event
    at, delta = manifest.get("inserted_at"), float(manifest.get("inserted_duration") or 0)
    if at is None or delta <= 0:
        return ""
    moved = 0
    coding = db.scalar(select(MatchStatCoding).where(MatchStatCoding.match_id == match.id))
    if coding and coding.csv_text:
        coding.csv_text, moved = shift_video_seconds(coding.csv_text, float(at), delta)
    events = db.scalars(select(Event).where(Event.match_id == match.id, Event.second >= float(at) - 1e-6)).all()
    for event in events:
        event.second = round(float(event.second or 0) + delta, 3)
    total = moved + len(events)
    # P1-66 : extraits et images déjà découpés (fichiers inchangés) — leurs instants affichés et les sauts dans la
    # vidéo suivent la même action dans la vidéo assemblée.
    from models import MediaArtifact
    artifacts = db.scalars(select(MediaArtifact).where(MediaArtifact.match_id == match.id,
                                                       MediaArtifact.second >= float(at) - 1e-6)).all()
    for artifact in artifacts:
        artifact.second = round(float(artifact.second or 0) + delta, 3)
        artifact.start_second = round(float(artifact.start_second or 0) + delta, 3)
        artifact.end_second = round(float(artifact.end_second or 0) + delta, 3)
    total += len(artifacts)
    # Analyse Tracking 3D rattachée avec un décalage saisi qui tombe après la coupe : même décalage de la durée insérée.
    from tracking_routes import _tactics_link
    link = _tactics_link(db, match.id)
    if link and isinstance(link.offset_s, (int, float)) and float(link.offset_s) >= float(at) - 1e-6:
        link.offset_s = round(float(link.offset_s) + delta, 3)
        total += 1
    from services.accords import pl
    return (f"Insertion à {float(at):.0f} s ({delta:.0f} s ajoutées) : {total} "
            f"{pl(total, 'instant déjà codé', 'instants déjà codés')} après la coupe "
            f"{pl(total, 'décalé', 'décalés')} d'autant. Analyse vidéo relancée sur le match entier.") if total else ""


@router.get("/matches/{match_id}/analysis/actions/status")
def actions_status(match_id: int, request: Request, db: Session = Depends(get_db)):
    _, match = _owned(match_id, request, db)
    progress = run_progress(db, match)
    return JSONResponse(progress, headers={"Cache-Control": "private, no-store"})


@router.post("/matches/{match_id}/analysis/actions/start")
def start_actions(match_id: int, request: Request, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    from analysis_product_routes import UPLOAD_DIR
    from services.capture_report_progress import latest_capture_root
    _, match = _owned(match_id, request, db)
    if not provider_configuration()["configured"]:
        raise HTTPException(503, detail=provider_configuration()["message"])
    if not run_progress(db, match)["active"]:
        from services.match_activity import tracked  # P2-346 : suppression du match refusée pendant la tâche
        if match.video_source == "upload" and match.video_path and (UPLOAD_DIR / Path(match.video_path).name).is_file():
            background_tasks.add_task(tracked(match.id, run_upload_actions), match.id)
        else:
            root = latest_capture_root(match)
            if not root or not (root / "capture.webm").is_file():
                raise HTTPException(422, detail="Aucun fichier vidéo exploitable n’est conservé pour ce dossier. Importe la vidéo ou reprends sa capture.")
            background_tasks.add_task(tracked(match.id, run_capture_actions), match.id, str(root))
    return RedirectResponse(f"/matches/{match.id}/analysis/result?action_queued=1", status_code=303)


@router.get("/matches/{match_id}/analysis/actions/{run_id}/{action_key}/clip")
def action_clip(match_id: int, run_id: int, action_key: str, request: Request, db: Session = Depends(get_db)):
    from analysis_product_routes import EVIDENCE_DIR
    from services.capture_sequence_media import create_capture_clip
    _, match = _owned(match_id, request, db)
    run = db.get(VideoActionAnalysis, run_id)
    if not run or run.match_id != match.id:
        raise HTTPException(404, detail="Analyse introuvable dans ce dossier.")
    # Resolve historical links against their own run, not today's latest run.
    report = action_report(db, match, run=run)
    action = next((a for a in report["events"] if a["key"] == action_key), None)
    if not action:
        raise HTTPException(404, detail="Action introuvable.")
    source_name = f"video_actions_{run.id}"
    marker = f"action_key={action_key} "
    with _CLIP_LOCK:
        artifact = db.scalar(select(MediaArtifact).where(MediaArtifact.match_id == match.id,
            MediaArtifact.source == source_name, MediaArtifact.artifact_type == "clip", MediaArtifact.note.startswith(marker)))
        path = EVIDENCE_DIR / Path(artifact.file_path).name if artifact and artifact.file_path else None
        if not path or not path.is_file():
            source = Path(run.source_path)
            if not source.is_file():
                raise HTTPException(410, detail="Le fichier vidéo source n’est plus disponible. Les statistiques restent consultables.")
            segment = next(s for s in json.loads(run.segments_json) if s["index"] == action["segment_index"])
            first, last = max(segment["clip_start"], action["second"] - 5), min(segment["clip_end"], action["second"] + 7)
            window = {"pane": segment["pane"], "segments": segment["panes"], "rate": segment["rate"],
                      "capture_start": segment["capture_start"] + (first - segment["clip_start"]) / segment["rate"],
                      "capture_duration": (last - first) / segment["rate"]}
            try:
                path = create_capture_clip(source, EVIDENCE_DIR, window)
            except Exception:
                raise HTTPException(422, detail="Cet extrait n’a pas pu être décodé. La source est conservée pour une nouvelle tentative.") from None
            artifact = artifact or MediaArtifact(match_id=match.id, artifact_type="clip", analysis_type="action", source=source_name)
            artifact.second, artifact.start_second, artifact.end_second = action["second"], first, last
            artifact.title = f"{action['label']} · {action['identity']} · détection automatique"
            artifact.note = marker + action["evidence"]
            artifact.file_path, artifact.mime_type, artifact.is_downloadable = path.name, "video/mp4", True
            db.add(artifact)
            db.commit()
    return FileResponse(path, media_type="video/mp4", headers={"Cache-Control": "private, no-store"})
