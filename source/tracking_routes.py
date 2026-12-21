"""Suivi vidéo d'un match importé (P0-10) : calibration automatique du bassin (aucune mesure manuelle), suivi
en tâche de fond, résultat transmis au rapport statistique (occupation, bloc d'équipe, distances, 3D des tirs).

  GET  /matches/{id}/suivi                 page de réglages (aperçu, plage, mi-temps, sens d'attaque) et état
  GET  /matches/{id}/suivi/image?t=        image JPEG de la vidéo importée à l'instant t (propriétaire seulement)
  POST /matches/{id}/suivi/lancer          calibration automatique puis suivi, en tâche de fond
  GET  /api/matches/{id}/suivi             état du suivi (JSON)
  POST /matches/{id}/tactique/lier         rattache (ou détache) une analyse Tracking 3D terminée au match (P2-25)

Règles : rien n'est deviné. Sans fichier vidéo importé (lien YouTube seul), le suivi est impossible et la page le
dit. Les pistes sont anonymes (pas d'identité de joueuse) ; la qualité du suivi est affichée avec le rapport.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Lock

from fastapi import APIRouter, BackgroundTasks, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import Session

from analytics.pool import Pool
from db import SessionLocal, get_db
from match_stats_models import MatchTacticsLink, MatchTracking
from models import Match
from services.tracking_setup import (auto_points, compact, halftime_from_coding, halftime_from_periods, merge_segment_results,
                                     part_segments, validate_calibration)

log = logging.getLogger(__name__)
router = APIRouter()
templates = Jinja2Templates(directory=Path(__file__).resolve().parent / "templates")
from services.rating_labels import heure_fr as _heure_fr  # noqa: E402  (P2-424 : heures à l'heure de Paris)
templates.env.globals["heure_fr"] = _heure_fr
STALE_RUN = timedelta(hours=3)


def _owned(match_id: int, request: Request, db: Session):
    from match_stats_routes import _owned_match
    return _owned_match(match_id, request, db)


def _video_file(match: Match) -> Path | None:
    if not match.video_path:
        return None
    from analysis_product_routes import UPLOAD_DIR
    path = UPLOAD_DIR / Path(match.video_path).name
    return path if path.exists() else None


def _result_dir() -> Path:
    from analysis_product_routes import UPLOAD_DIR
    return UPLOAD_DIR / ".tracking"


def _row(db: Session, match_id: int) -> MatchTracking | None:
    return db.scalar(select(MatchTracking).where(MatchTracking.match_id == match_id))


def _category(match: Match, db: Session) -> str:
    """Même bassin que le rapport statistique : catégorie du codage, sinon celle de l'équipe."""
    from match_stats_routes import _coding, _default_category
    return _default_category(match, _coding(db, match.id))


def _pool(match: Match, db: Session) -> Pool:
    """Même bassin que le rapport statistique : catégorie + longueur du terrain réglée pour le match (P1-28)."""
    from match_stats_routes import match_pool
    return match_pool(db, match, _category(match, db))


def _video_info(path: Path) -> dict:
    import cv2
    cap = cv2.VideoCapture(str(path))
    try:
        if not cap.isOpened():
            return {}
        from services.video_duration import plausible_duration
        # P1-294 : nombre d'images négatif (enregistrement sans durée) → durée 0 = inconnue, jamais négative.
        duration = plausible_duration(cap.get(cv2.CAP_PROP_FPS) or 25.0, cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        return {"width": int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), "height": int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)),
                "duration_s": float(duration or 0.0)}
    finally:
        cap.release()


def _match_names(db: Session, match: Match) -> tuple[str, str]:
    from match_stats_routes import _coding, _names
    return _names(match, _coding(db, match.id))


@router.get("/matches/{match_id}/suivi", response_class=HTMLResponse)
def tracking_page(match_id: int, request: Request, db: Session = Depends(get_db)):
    user, match = _owned(match_id, request, db)
    video = _video_file(match)
    pool = _pool(match, db)
    row = _row(db, match.id)
    calibration = json.loads(row.calibration_json) if row and row.calibration_json else None
    link = _tactics_link(db, match.id)
    tactics_jobs = _done_tactics_jobs(db, user.id)
    return templates.TemplateResponse(request, "match_tracking.html", {
        "request": request, "user": user, "match": match, "has_video": bool(video),
        "info": _video_info(video) if video else {}, "pool": pool,
        "tracking": row, "calibration": calibration, "app_name": "AquaMetric",
        "tactics_jobs": tactics_jobs, "tactics_job_id": link.job_id if link else None,
        "tactics_pending": _pending_linked_job(db, link, user.id, tactics_jobs),
        "tactics_local_match": _local_match(db, link, user.id),
        "tactics_offset": link.offset_s if link else None,
        "tactics_team_a_is": link.team_a_is if link else None,
        "match_team_names": _match_names(db, match),
    })


@router.get("/matches/{match_id}/suivi/image")
def tracking_frame(match_id: int, request: Request, t: float = 0.0, db: Session = Depends(get_db)):
    _, match = _owned(match_id, request, db)
    video = _video_file(match)
    if not video:
        raise HTTPException(status_code=404, detail="Aucun fichier vidéo importé pour ce match.")
    import cv2
    import math
    cap = cv2.VideoCapture(str(video))
    try:
        # P2-287 : instant au-delà de la fin (instant par défaut 60 s sur une vidéo plus courte) ou non fini -> dernière
        # image lisible au lieu d'un 404 « Image illisible » et d'un cadre vide dans le calibrage.
        t = max(0.0, float(t)) if math.isfinite(t) else 0.0
        fps = cap.get(cv2.CAP_PROP_FPS) or 0.0
        frames = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0.0
        if fps > 0 and frames > 0:
            t = min(t, max(0.0, frames / fps - 0.5))
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
        ok, frame = cap.read()
        if (not ok or frame is None) and t > 0:
            cap.set(cv2.CAP_PROP_POS_MSEC, 0)
            ok, frame = cap.read()
    finally:
        cap.release()
    if not ok or frame is None:
        raise HTTPException(status_code=404, detail="Image illisible à cet instant.")
    ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 88])
    return Response(bytes(buf), media_type="image/jpeg", headers={"Cache-Control": "private, max-age=600"})


def _stale(row: MatchTracking) -> bool:
    updated = row.updated_at if row.updated_at.tzinfo else row.updated_at.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc) - updated > STALE_RUN


@router.post("/matches/{match_id}/suivi/lancer")
def tracking_start(match_id: int, request: Request, background_tasks: BackgroundTasks,
                   attaque_A: str = Form("droite"), mi_temps_s: str = Form(""), pas_s: str = Form("0.5"),
                   debut_s: str = Form("0"), fin_s: str = Form(""), db: Session = Depends(get_db)):
    user, match = _owned(match_id, request, db)
    video = _video_file(match)
    if not video:
        raise HTTPException(status_code=409, detail="Aucun fichier vidéo importé pour ce match.")
    row = _row(db, match.id)
    if row and row.status in ("queued", "running") and not _stale(row):
        return RedirectResponse(f"/matches/{match.id}/suivi", status_code=303)
    # Réglages vérifiés tout de suite (mêmes règles que la calibration) ; les repères seront calculés
    # automatiquement par la tâche de fond, sans aucun clic.
    info = _video_info(video)
    if not info.get("width"):
        raise HTTPException(status_code=409, detail="Fichier vidéo illisible : aucune image n'a pu être lue. "
                                                    "Réexportez la vidéo en MP4 (H.264) puis importez-la de nouveau.")
    pool = _pool(match, db)
    options = {"attaque_A": attaque_A, "mi_temps_s": mi_temps_s or None, "pas_s": pas_s or 0.5,
               "debut_s": debut_s or 0, "fin_s": fin_s or None}
    probe = [[0, 0, 0, 0], [1, 0, pool.length, 0], [1, 1, pool.length, pool.width], [0, 1, 0, pool.width]]
    try:
        checked = validate_calibration({**options, "points": probe}, pool,
                                       (max(1, info.get("width", 1)), max(1, info.get("height", 1))),
                                       info.get("duration_s", 0.0))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    with _START_LOCK:  # P1-352 : double clic = un seul suivi (sinon 2 suivis concurrents, ou 500 à l'insertion)
        db.expire_all()
        row = _row(db, match.id)
        if row and row.status in ("queued", "running") and not _stale(row):
            return RedirectResponse(f"/matches/{match.id}/suivi", status_code=303)
        if row is None:
            row = MatchTracking(match_id=match.id, owner_id=user.id)
            db.add(row)
        keep = ("attaque", "mi_temps_s", "pas_s", "debut_s", "fin_s", "categorie", "longueur_m")
        row.calibration_json = json.dumps({"auto": True, **{k: checked[k] for k in keep},
                                           "attaque_A": checked["attaque"]["A"]})
        row.calibration_error_m = None
        row.status, row.progress, row.message = "queued", 0, "Suivi en attente (calibration automatique)."
        row.updated_at = datetime.now(timezone.utc)
        db.commit()
    background_tasks.add_task(run_tracking, match.id)
    return RedirectResponse(f"/matches/{match.id}/suivi", status_code=303)


@router.get("/api/matches/{match_id}/suivi")
def tracking_status(match_id: int, request: Request, db: Session = Depends(get_db)):
    _, match = _owned(match_id, request, db)
    row = _row(db, match.id)
    if not row:
        return JSONResponse({"status": "none", "has_video": bool(_video_file(match))})
    return JSONResponse({"status": row.status, "progress": row.progress, "message": row.message,
                         "calibration_error_m": row.calibration_error_m})


_START_LOCK = Lock()
_RUNNING: set[int] = set()
_RUNNING_LOCK = Lock()


def tracking_active(db: Session, match_id: int) -> bool:
    """Passage 232 : suivi vidéo de ce match en cours (dans ce processus, ou en file / en cours et non périmé en base).
    Sert à refuser la suppression du match pendant que le fil de suivi écrit dans ses lignes et son fichier résultat."""
    with _RUNNING_LOCK:
        if int(match_id) in _RUNNING:
            return True
    row = _row(db, int(match_id))
    return bool(row and row.status in ("queued", "running") and not _stale(row))


def run_tracking(match_id: int) -> None:
    """Tâche de fond : ``analytics.pipeline.run`` sur la vidéo importée, résultat JSON + état en base.

    P1-352 : jamais deux suivis du même match en même temps dans ce processus (même fichier résultat) ; le suivi
    déjà en cours mettra lui-même l'état à jour."""
    with _RUNNING_LOCK:
        if int(match_id) in _RUNNING:
            log.warning("suivi vidéo du match %s déjà en cours : lancement en double ignoré", match_id)
            return
        _RUNNING.add(int(match_id))
    try:
        from services.analysis_slots import analysis_slot
        from analysis_product_routes import UPLOAD_DIR
        from services.analysis_resume import tracked
        with (tracked(UPLOAD_DIR, match_id, match_id, "tracking"),  # P2-850 : repris si le serveur redémarre
              analysis_slot(lambda ahead: _show_wait(match_id, ahead))):  # P1-845
            _run_tracking(match_id)
    finally:
        with _RUNNING_LOCK:
            _RUNNING.discard(int(match_id))


def _show_wait(match_id: int, ahead: int) -> None:
    from services.analysis_slots import waiting_message
    with SessionLocal() as db:
        row = _row(db, match_id)
        if row and row.status == "queued":
            row.message, row.updated_at = waiting_message(ahead), datetime.now(timezone.utc)
            db.commit()


def _run_tracking(match_id: int) -> None:
    db = SessionLocal()
    try:
        row = _row(db, match_id)
        match = db.get(Match, match_id)
        video = _video_file(match) if match else None
        if not row or not video:
            if row:
                row.status, row.message = "failed", "Fichier vidéo introuvable."
                db.commit()
            return
        cal = json.loads(row.calibration_json)
        info = _video_info(video)
        pool = _pool(match, db)
        from services.video_parts import read_manifest
        segments = part_segments((read_manifest(video) or {}).get("parts"), float(cal.get("debut_s") or 0.0),
                                 cal.get("fin_s"))
        if segments and (cal.get("auto") or not cal.get("points")):
            result, cal = _run_parts(db, row, video, cal, pool, info, segments)
        else:
            result, cal = _run_single(db, row, video, cal, pool, info)
        data = compact(result)
        data["mi_temps_s"] = cal.get("mi_temps_s")
        data["longueur_m"] = pool.length   # terrain du calcul : le rapport signale une longueur changée depuis
        data["quality"]["erreur_calibration_mesurable"] = bool(cal.get("erreur_mesurable"))
        if str(cal.get("methode") or "").startswith("automatique"):
            from services.tracking_setup import AUTO_CALIBRATION_NOTE
            data["quality"]["precision_calibration"] = AUTO_CALIBRATION_NOTE
        from services.tracking_setup import pool_length_note, team_split_note
        length_note = pool_length_note(cal, pool.length)
        if length_note:
            data["quality"]["longueur_bassin"] = length_note
        split = team_split_note(data["quality"])
        if split:
            data["quality"]["attribution_equipes"] = split
        out = _result_dir()
        out.mkdir(parents=True, exist_ok=True)
        path = out / f"match_{match_id}.json"
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
        tmp.replace(path)
        q = data["quality"]
        row.status, row.progress, row.result_path = "done", 100, str(path)
        row.message = (f"Suivi terminé : {q.get('images', 0)} images, {q.get('images_perdues', 0)} perdues "
                       f"(caméra), {format(q.get('moy_joueuses_par_image', 0), '.1f').replace('.', ',')} joueuses suivies par image en moyenne.")
        if split:
            row.message += " " + split
        if length_note:
            row.message += " " + length_note
        if q.get("parties_non_mesurees"):
            from services.accords import pl
            n_nm = q['parties_non_mesurees']
            row.message += (f" {n_nm} {pl(n_nm, 'partie', 'parties')} de la vidéo "
                            f"{pl(n_nm, 'non mesurée', 'non mesurées')} (calibration "
                            "impossible) : détail dans la qualité du rapport.")
        row.updated_at = datetime.now(timezone.utc)
        db.commit()
    except Exception as exc:  # erreur explicite plutôt qu'un suivi « en cours » éternel
        log.exception("suivi vidéo du match %s en échec", match_id)
        db.rollback()
        row = _row(db, match_id)
        if row:
            from services.tracking_setup import clip_message
            row.status, row.message = "failed", clip_message(f"Suivi impossible : {exc}")
            row.updated_at = datetime.now(timezone.utc)
            db.commit()
    finally:
        db.close()


def _auto_calibration(video: Path, cal: dict, pool: Pool, info: dict, start_s: float, end_s) -> dict:
    """Repères calculés automatiquement sur [start_s, end_s) puis vérifiés (ValueError avec la raison sinon)."""
    key_s, points, quality = auto_points(video, pool, start_s, end_s, info.get("duration_s", 0.0))
    out = validate_calibration({"image_cle_s": key_s, "points": points, "attaque_A": cal.get("attaque_A", "droite"),
                                "mi_temps_s": cal.get("mi_temps_s"), "pas_s": cal.get("pas_s", 0.5),
                                "debut_s": start_s, "fin_s": end_s},
                               pool, (info["width"], info["height"]), info["duration_s"])
    out["methode"], out["qualite_auto"] = "automatique", quality
    # P1-340 : les repères sont PROJETÉS depuis la caméra trouvée : l'écart de leur homographie vaut ~0 et ne mesure
    # rien. Écart honnête = ajustement de la ligne d'eau du bord opposé (seule mesure disponible), côté caméra non
    # contrôlé (jusqu'à ~0,8 m mesuré sur le banc synthétique P2-305).
    err = quality.get("erreur_m_approx")
    out["erreur_m"] = round(float(err), 3) if isinstance(err, (int, float)) else None
    out["erreur_mesurable"] = False
    if quality.get("longueur_suspecte_m"):          # P1-635 : signalé, jamais appliqué
        out["longueur_suspecte_m"] = quality["longueur_suspecte_m"]
    return out


def _progress_cb(db: Session, row: MatchTracking, start_s: float, end_s_total, base: float = 0.0, share: float = 1.0):
    last = {"p": -1}

    def progress(t, end):
        stop = end if end_s_total is None else end_s_total
        pct = int(100 * (base + share * max(0.0, t - start_s) / max(1e-6, stop - start_s)))
        if pct >= last["p"] + 5:
            last["p"] = pct
            row.progress = min(99, pct)
            row.updated_at = datetime.now(timezone.utc)
            db.commit()
    return progress


def _run_single(db: Session, row: MatchTracking, video: Path, cal: dict, pool: Pool, info: dict):
    from analytics.pipeline import run
    if cal.get("auto") or not cal.get("points"):
        row.status, row.progress, row.message = "running", 0, "Calibration automatique du bassin…"
        row.updated_at = datetime.now(timezone.utc)
        db.commit()
        cal = _auto_calibration(video, cal, pool, info, float(cal.get("debut_s") or 0.0), cal.get("fin_s"))
        row.calibration_json = json.dumps(cal)
        row.calibration_error_m = cal["erreur_m"]
    row.status, row.progress, row.message = "running", 0, "Suivi en cours…"
    row.updated_at = datetime.now(timezone.utc)
    db.commit()
    start = float(cal.get("debut_s") or 0.0)
    result = run(str(video), cal, step_s=float(cal.get("pas_s") or 0.5), start_s=start, end_s=cal.get("fin_s"),
                 progress=_progress_cb(db, row, start, None))
    if str(cal.get("methode") or "").startswith("automatique"):
        result.setdefault("quality", {})["erreur_calibration_m"] = cal.get("erreur_m")  # P1-340
    return result, cal


def _run_parts(db: Session, row: MatchTracking, video: Path, cal: dict, pool: Pool, info: dict, segments: list[dict]):
    """Vidéo importée en plusieurs fichiers : une calibration automatique et un suivi PAR PARTIE (chaque fichier peut
    avoir son cadrage), puis fusion sur la chronologie du match. Une partie non calibrable est écrite « non
    mesurée » avec sa raison ; les autres restent exploitables."""
    from analytics.pipeline import run
    total = sum(s["fin_s"] - s["debut_s"] for s in segments) or 1.0
    done, results, failures, per_part = 0.0, [], [], []
    for seg in segments:
        share = (seg["fin_s"] - seg["debut_s"]) / total
        row.status, row.progress = "running", min(99, int(100 * done / total))
        row.message = f"Partie {seg['partie']} : calibration automatique du bassin…"
        row.updated_at = datetime.now(timezone.utc)
        db.commit()
        try:
            seg_cal = _auto_calibration(video, cal, pool, info, seg["debut_s"], seg["fin_s"])
            row.message = f"Partie {seg['partie']} : suivi en cours…"
            db.commit()
            res = run(str(video), seg_cal, step_s=float(cal.get("pas_s") or 0.5), start_s=seg["debut_s"],
                      end_s=seg["fin_s"],
                      progress=_progress_cb(db, row, seg["debut_s"], seg["fin_s"], done / total, share))
            res.setdefault("quality", {})["erreur_calibration_m"] = seg_cal.get("erreur_m")  # P1-340
            results.append((seg, res))
            per_part.append({"partie": seg["partie"], "erreur_m": seg_cal.get("erreur_m"),
                             "longueur_suspecte_m": seg_cal.get("longueur_suspecte_m"),
                             "image_cle_s": seg_cal.get("image_cle_s"), "points": seg_cal.get("points")})
        except ValueError as exc:   # calibration ou suivi impossible sur cette partie : dit, pas deviné
            failures.append({**seg, "raison": str(exc)[:300]})
        done += seg["fin_s"] - seg["debut_s"]
    if not results:
        from services.tracking_setup import parts_failure_message
        raise ValueError(parts_failure_message(failures))
    merged = merge_segment_results(results, failures)
    errs = [p["erreur_m"] for p in per_part if p.get("erreur_m") is not None]
    cal = {**cal, "methode": "automatique par partie", "parties": per_part,
           "erreur_m": max(errs) if errs else None,
           # P1-698 : repères PROJETÉS depuis la caméra trouvée dans chaque partie (comme `_auto_calibration`) : leur
           # écart ne mesure rien, même avec plus de 4 repères. Avant : « mesurable » affiché à tort en multi-fichiers.
           "erreur_mesurable": False}
    row.calibration_json = json.dumps(cal)
    row.calibration_error_m = cal["erreur_m"]
    db.commit()
    return merged, cal


def load_tracking(db: Session, match: Match, coded_csv: str = "", period_bounds=None) -> dict | None:
    """Suivi terminé du match, prêt pour ``generate_report`` (None sinon).

    Mi-temps non saisie : déduite du codage, sinon des 4 périodes lues au tableau (``period_bounds``, P1-102)."""
    row = _row(db, match.id)
    if not row or row.status != "done" or not row.result_path:
        return None
    try:
        data = json.loads(Path(row.result_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    source = "saisie"
    if data.get("mi_temps_s") is None:
        data["mi_temps_s"] = halftime_from_coding(coded_csv)
        source = "déduite du codage"
    if data.get("mi_temps_s") is None:
        data["mi_temps_s"] = halftime_from_periods(period_bounds)
        source = "déduite des périodes lues au tableau, à vérifier"
    data["quality"]["changement_de_cote"] = (f"pris en compte (mi-temps {source})" if data.get("mi_temps_s") is not None
                                             else "inconnu : instant de mi-temps non renseigné (cartes non orientées après la mi-temps)")
    return data


# --------------------------------------------------------------------------- analyse tactique Tracking 3D (P2-25)


_TACTICS_OFFSET_READY = False


def _ensure_tactics_offset_column(db: Session) -> None:
    """Ajoute ``match_tactics_links.offset_s`` aux bases créées avant P2-27 (create_all n'ajoute pas de colonne)."""
    global _TACTICS_OFFSET_READY
    if _TACTICS_OFFSET_READY:
        return
    from sqlalchemy import inspect, text
    bind = db.get_bind()
    insp = inspect(bind)
    if insp.has_table("match_tactics_links"):
        have = {c["name"] for c in insp.get_columns("match_tactics_links")}
        missing = {k: v for k, v in {"offset_s": "FLOAT", "team_a_is": "VARCHAR(10)",
                                         "local_match_id": "INTEGER"}.items() if k not in have}
        if missing:
            with bind.begin() as conn:
                for name, ddl in missing.items():
                    conn.execute(text(f"ALTER TABLE match_tactics_links ADD COLUMN {name} {ddl}"))
    _TACTICS_OFFSET_READY = True


def _tactics_link(db: Session, match_id: int) -> MatchTacticsLink | None:
    _ensure_tactics_offset_column(db)
    return db.scalar(select(MatchTacticsLink).where(MatchTacticsLink.match_id == match_id))


def _tracking3d():
    """Module Tracking 3D (None s'il n'est pas chargeable : la fonction est alors simplement absente)."""
    try:
        import tracking3d_routes
        return tracking3d_routes
    except Exception:  # noqa: BLE001
        return None


def _job_actions(t3d, db: Session, job) -> list[dict]:
    """Actions détectées par la tâche (fusion suivi / Gemini), candidates ; [] si aucune ou illisible."""
    try:
        run = t3d._gemini_run(db, job)
        state = t3d._gemini_state(run)
        if not ((job.mode != "youtube" and job.status == "done") or (state and state["completed"])):
            return []
        return list(t3d._fusion_for(job, run).get("events") or [])
    except Exception:  # noqa: BLE001 - une fusion illisible = absente, jamais bloquante
        log.exception("actions Tracking 3D illisibles (tâche %s)", getattr(job, "id", "?"))
        return []


def _done_tactics_jobs(db: Session, owner_id: int) -> list:
    """Tâches Tracking 3D du compte rattachables : analyse tactique produite, ou actions détectées (suivi/Gemini)."""
    t3d = _tracking3d()
    if t3d is None:
        return []
    jobs = db.scalars(select(t3d.Tracking3DJob).where(t3d.Tracking3DJob.owner_id == owner_id)
                      .order_by(t3d.Tracking3DJob.id.desc()).limit(50)).all()
    out = []
    for j in jobs:
        if j.status == "done" and (t3d._dir(j) / "resultats" / "tactique.json").exists():
            out.append(j)
        elif t3d._gemini_state(t3d._gemini_run(db, j)) and t3d._gemini_state(t3d._gemini_run(db, j))["completed"]:
            out.append(j)
    return out


def _pending_linked_job(db: Session, link, owner_id: int, done_jobs: list):
    """Tâche rattachée au match (P2-29 : lancée depuis le match) qui n'a encore rien produit ; None sinon."""
    t3d = _tracking3d() if link else None
    if t3d is None or link.job_id in {j.id for j in done_jobs}:
        return None
    job = db.get(t3d.Tracking3DJob, link.job_id)
    return job if job and job.owner_id == owner_id else None


def _parts_with_starts(db: Session, match: Match) -> list[dict]:
    """Parties YouTube du match (≥ 2) avec leur début dans la chronologie (None = non calé) ; [] sinon."""
    if match.video_path:
        return []
    from match_stats_routes import _youtube_parts
    from services.youtube_parts import offsets
    parts = _youtube_parts(db, match.id)
    if len(parts) < 2:
        return []
    known = offsets(parts)
    return [{"video_id": p.get("video_id"), "start_s": known[i] if i < len(known) else None}
            for i, p in enumerate(parts)]


def _tactics_teams(db: Session, match: Match, team_a_is) -> dict:
    """Correspondance noms Tracking 3D → noms du match (codage s'il existe), {} si non précisée."""
    from match_stats_routes import _coding, _names
    from services.tactics_link import team_map
    return team_map(team_a_is, _names(match, _coding(db, match.id)))


def _local_match(db: Session, link, owner_id: int):
    """P2-32 : match local (logiciel local, plusieurs fichiers) rattaché, du même propriétaire ; None sinon."""
    if link is None or not getattr(link, "local_match_id", None):
        return None
    try:
        import local_start_routes as local
        local._schema(db)
        lm = db.get(local.LocalMatch, link.local_match_id)
    except Exception:  # noqa: BLE001 - module local absent : rattachement au seul 1er fichier
        return None
    return lm if lm is not None and lm.owner_id == owner_id else None


def _local_match_tactics(db: Session, match: Match, link, lm) -> dict | None:
    """Résultats du match ENTIER d'un match local en plusieurs fichiers (chaîne : temps de jeu filmé cumulé, analyse
    tactique sur l'ensemble). Rien d'exploitable (chaîne pas encore construite) = None, jamais de valeur inventée."""
    import csv
    import local_start_routes as local
    folder = local.chain_dir(lm)
    if not (folder / "tactique.json").exists():
        try:  # construit la chaîne en tâche de fond dès que des fichiers sont terminés (comme la page du match local)
            local.match_data(db, lm)
        except Exception:  # noqa: BLE001
            log.exception("chaîne du match local %s non construite", lm.id)
    summary = None
    try:
        from services.tactics_link import summarize
        summary = summarize(json.loads((folder / "tactique.json").read_text(encoding="utf-8")))
    except (OSError, ValueError):
        summary = None
    actions = []
    try:
        with (folder / "evenements.csv").open(encoding="utf-8-sig") as fh:
            rows = list(csv.DictReader(fh, delimiter=";"))
        from tracking3d.fusion import fuse
        actions = list(fuse(rows or None, None, offset=None,
                            team_names=(lm.team_a_name or "Équipe A", lm.team_b_name or "Équipe B")).get("events") or [])
    except (OSError, ValueError):
        actions = []
    except Exception:  # noqa: BLE001 - fusion illisible = absente
        log.exception("actions du match local %s illisibles", lm.id)
        actions = []
    if summary is None and not actions:
        return None
    html_path = folder / "rapport_tactique.html"
    has_html = summary is not None and html_path.exists()
    from services.tactics_link import timeline_alignment
    alignment = timeline_alignment(offset_s=link.offset_s, match_youtube_id="", job_youtube_id="",
                                   youtube_parts=[])
    return {"job_id": link.job_id, "local_match_id": lm.id, "title": f"{lm.title or 'Match local'} (match entier)",
            "summary": summary, "alignment": alignment, "offset_s": link.offset_s, "team_a_is": link.team_a_is,
            "teams": _tactics_teams(db, match, link.team_a_is), "actions": actions,
            "json_path": folder / "tactique.json" if summary is not None else None,
            "html_path": html_path if has_html else None, "job_url": f"/analyser/match/{lm.id}",
            "report_url": f"/analyser/match/{lm.id}/fichier/rapport_tactique.html" if has_html else None}


def linked_tactics(db: Session, match: Match) -> dict | None:
    """Analyse Tracking 3D rattachée au match : {job_id, title, summary|None, actions, json_path|None, html_path|None,
    job_url, report_url|None}. None si aucun rattachement, tâche supprimée, d'un autre propriétaire, ou sans rien
    d'exploitable (ni ``tactique.json`` lisible, ni action détectée)."""
    link = _tactics_link(db, match.id)
    t3d = _tracking3d() if link else None
    if t3d is None:
        return None
    lm = _local_match(db, link, match.owner_id)
    if lm is not None:
        return _local_match_tactics(db, match, link, lm)
    job = db.get(t3d.Tracking3DJob, link.job_id)
    if not job or job.owner_id != match.owner_id:
        return None
    folder = t3d._dir(job) / "resultats"
    summary = None
    if job.status == "done":
        try:
            from services.tactics_link import summarize
            summary = summarize(json.loads((folder / "tactique.json").read_text(encoding="utf-8")))
        except (OSError, ValueError):
            summary = None
    actions = _job_actions(t3d, db, job)
    if summary is None and not actions:
        return None
    html_path = folder / "rapport_tactique.html"
    has_html = summary is not None and html_path.exists()
    from services.tactics_link import timeline_alignment
    from services.video import youtube_video_id
    alignment = timeline_alignment(offset_s=link.offset_s, match_youtube_id=youtube_video_id(match.video_url or ""),
                                   job_youtube_id=youtube_video_id(getattr(job, "youtube_url", "") or ""),
                                   youtube_parts=_parts_with_starts(db, match),
                                   same_match_file=t3d.job_uses_match_video(job, match))
    return {"job_id": job.id, "title": job.title or job.video_name or f"tâche {job.id}", "summary": summary,
            "alignment": alignment, "offset_s": link.offset_s, "team_a_is": link.team_a_is,
            "teams": _tactics_teams(db, match, link.team_a_is),
            "actions": actions, "json_path": folder / "tactique.json" if summary is not None else None,
            "html_path": html_path if has_html else None, "job_url": f"/tracking-3d/jobs/{job.id}",
            "report_url": f"/tracking-3d/jobs/{job.id}/files/rapport_tactique.html" if has_html else None}


@router.post("/matches/{match_id}/tactique/lier")
def tactics_link(match_id: int, request: Request, job_id: str = Form(""), offset_s: str = Form(""),
                 team_a_is: str = Form(""), db: Session = Depends(get_db)):
    from services.match_write_lock import match_write_lock
    with match_write_lock("tactics_link", match_id, db):    # P1-355 : double envoi = plus d'erreur 500
        return _tactics_link_save(match_id, request, job_id, offset_s, team_a_is, db)


def _tactics_link_save(match_id: int, request: Request, job_id: str, offset_s: str, team_a_is: str, db: Session):
    user, match = _owned(match_id, request, db)
    link = _tactics_link(db, match.id)
    from services.tactics_link import parse_offset
    try:
        offset = parse_offset(offset_s)
    except ValueError:
        raise HTTPException(status_code=400, detail="Décalage invalide : nombre de secondes entre -14400 et 14400.")
    if team_a_is not in ("", "A", "B"):
        raise HTTPException(status_code=400, detail="Correspondance d'équipes invalide.")
    if not job_id.strip():
        if link:
            db.delete(link)
            db.commit()
        return RedirectResponse(f"/matches/{match.id}/suivi#tactique", status_code=303)
    try:
        wanted = int(job_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Analyse Tracking 3D invalide.")
    keeps_pending = link is not None and wanted == link.job_id and _pending_linked_job(
        db, link, user.id, []) is not None                     # P2-29 : garder une analyse rattachée encore en cours
    if not keeps_pending and wanted not in {j.id for j in _done_tactics_jobs(db, user.id)}:
        raise HTTPException(status_code=404, detail="Analyse Tracking 3D introuvable ou sans analyse tactique terminée.")
    if link is None:
        link = MatchTacticsLink(match_id=match.id, owner_id=user.id, job_id=wanted)
        db.add(link)
    if wanted != link.job_id:
        link.local_match_id = None  # P2-32 : une autre tâche choisie remplace le match local entier
    link.job_id, link.offset_s, link.team_a_is = wanted, offset, team_a_is or None
    link.updated_at = datetime.now(timezone.utc)
    db.commit()
    return RedirectResponse(f"/matches/{match.id}/statistiques#tactique", status_code=303)
