"""Analyse vidéo à trois chemins : lien YouTube (Gemini), fichier (Tracking 3D), ou les deux.

- « youtube » : lien d'une vidéo YouTube PUBLIQUE, lue directement par l'API Gemini
  (aucun téléchargement par AquaMetric) -> actions qualifiées (buts, tirs, passes, fautes,
  exclusions, numéros de bonnet proposés).
- « tracking » : fichier vidéo (caméra fixe ou mobile) -> calibration automatique du bassin (aucun
  repère cliqué) -> positions en
  mètres, temps de présence, numéros lus, ballon 3D, vitesses.
- « both » : les deux sources sur le même match, fusionnées sans double comptage
  (tracking3d/fusion.py) : alignement des chronologies, une action vue par les deux sources
  n'est comptée qu'une fois, avec les mesures du tracking et la qualification de Gemini.

Les résultats sont privés à leur propriétaire.
"""
from __future__ import annotations

import csv
import io
import json
import os
import shutil
import subprocess
import time
import uuid
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field
from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text, inspect, select, text
from sqlalchemy.orm import Mapped, Session, mapped_column

from db import Base, SessionLocal, engine, get_db
from models import User

BASE_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=BASE_DIR / "templates")
from services.rating_labels import heure_fr as _heure_fr  # noqa: E402  (P2-424 : heures à l'heure de Paris)
templates.env.globals["heure_fr"] = _heure_fr
router = APIRouter()

UPLOAD_ROOT = Path(os.getenv("UPLOAD_DIR", BASE_DIR / "uploads")) / "tracking3d"
MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "1024"))
WEB_DEMO_MODE = os.getenv("WEB_DEMO_MODE", "0") == "1"
# Hébergement gratuit : on limite la durée analysée par le tracking (calcul local, 1 cœur).
MAX_SEGMENT_S = float(os.getenv("TRACKING3D_MAX_SEGMENT_S", "90" if WEB_DEMO_MODE else "900"))
# Le calcul Gemini se fait chez Google : seule la durée totale demandée est bornée.
MAX_YOUTUBE_S = float(os.getenv("TRACKING3D_MAX_YOUTUBE_S", str(3 * 3600)))
VIDEO_EXT = {".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi", ".ogv", ".ogg"}  # P2-205 : formats directs de l'import du site
MODES = {"youtube": "Lien YouTube · Gemini", "tracking": "Fichier · Tracking 3D", "both": "Les deux"}
RESULT_FILES = {
    "joueuses.csv": "text/csv", "evenements.csv": "text/csv", "trajectoires.csv": "text/csv",
    "ballon.csv": "text/csv", "resume.json": "application/json", "scene3d.json": "application/json",
    "cartes_chaleur.png": "image/png", "video_annotee_web.mp4": "video/mp4", "frame.jpg": "image/jpeg",
    "rapport_tactique.html": "text/html", "tactique.json": "application/json",
}
from tracking3d.colors import BALL_COLORS, BALL_LABELS, CAP_COLORS, COLOR_LABELS  # noqa: E402

# Tracking : une tâche à la fois (instance gratuite : 1 cœur, 512 Mo).
EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="tracking3d")
# Analyses confiées à la file de CE processus : après un redémarrage, une analyse « en file » ou « en cours »
# absente de cet ensemble a été interrompue et peut être reprise (resume_interrupted).
_ACTIVE: set[int] = set()
# Gemini : surtout de l'attente réseau, file séparée pour ne pas bloquer derrière le tracking.
GEMINI_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="tracking3d-gemini")
SESSION_FACTORY = SessionLocal     # remplaçable dans les tests
RUN_SYNC = os.getenv("TRACKING3D_SYNC", "0") == "1"


class Tracking3DJob(Base):
    __tablename__ = "tracking3d_jobs"
    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    token: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    title: Mapped[str] = mapped_column(String(200), default="")
    mode: Mapped[str] = mapped_column(String(20), default="tracking")
    status: Mapped[str] = mapped_column(String(30), default="uploaded")   # tracking : uploaded/calibrated/queued/running/done/error
    progress: Mapped[int] = mapped_column(Integer, default=0)
    message: Mapped[str] = mapped_column(Text, default="")
    video_name: Mapped[str] = mapped_column(String(255), default="")
    width: Mapped[int] = mapped_column(Integer, default=0)
    height: Mapped[int] = mapped_column(Integer, default=0)
    fps: Mapped[float] = mapped_column(Float, default=0.0)
    duration_s: Mapped[float] = mapped_column(Float, default=0.0)
    youtube_url: Mapped[str] = mapped_column(String(200), default="")
    yt_start_s: Mapped[float] = mapped_column(Float, default=0.0)
    yt_end_s: Mapped[float] = mapped_column(Float, default=0.0)
    offset_s: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    team_a_name: Mapped[str] = mapped_column(String(40), default="Blancs")
    team_b_name: Mapped[str] = mapped_column(String(40), default="Bleus")
    calibration_json: Mapped[str] = mapped_column(Text, default="")
    params_json: Mapped[str] = mapped_column(Text, default="")
    summary_json: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))


class Tracking3DGeminiRun(Base):
    __tablename__ = "tracking3d_gemini_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("tracking3d_jobs.id"), unique=True, index=True)
    status: Mapped[str] = mapped_column(String(30), default="queued")   # queued/running/complete/partial/failed/not_configured
    message: Mapped[str] = mapped_column(Text, default="")
    model: Mapped[str] = mapped_column(String(80), default="")
    segments_json: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[float] = mapped_column(Float, default=0.0)


TRACKING3D_TABLES = [User.__table__, Tracking3DJob.__table__, Tracking3DGeminiRun.__table__]


def _ensure_schema(bind):
    """Crée les tables et ajoute les colonnes apparues après une première version (sans Alembic)."""
    # Clé étrangère vers ``users`` : PostgreSQL refuse la table si ``users`` n'existe pas encore (SQLite l'accepte) et
    # cette fonction s'exécute à l'import, avant ``create_all`` -> l'application ne démarrait pas sur PostgreSQL.
    Base.metadata.create_all(bind, tables=TRACKING3D_TABLES)
    have = {c["name"] for c in inspect(bind).get_columns("tracking3d_jobs")}
    extra = {"mode": "VARCHAR(20) DEFAULT 'tracking'", "youtube_url": "VARCHAR(200) DEFAULT ''",
             "yt_start_s": "FLOAT DEFAULT 0", "yt_end_s": "FLOAT DEFAULT 0", "offset_s": "FLOAT",
             "team_a_name": "VARCHAR(40) DEFAULT 'Blancs'", "team_b_name": "VARCHAR(40) DEFAULT 'Bleus'"}
    with bind.begin() as conn:
        for name, ddl in extra.items():
            if name not in have:
                conn.execute(text(f"ALTER TABLE tracking3d_jobs ADD COLUMN {name} {ddl}"))


_ensure_schema(engine)


# ------------------------------------------------------------------ helpers
def _user(request: Request, db: Session) -> User:
    uid = request.session.get("user_id")
    user = db.get(User, uid) if uid else None
    if not user:
        raise HTTPException(status_code=401, detail="Connexion requise.")
    return user


def _optional_user(request: Request, db: Session):
    uid = request.session.get("user_id")
    return db.get(User, uid) if uid else None


def _job(db: Session, user: User, job_id: int) -> Tracking3DJob:
    job = db.get(Tracking3DJob, job_id)
    if not job or job.owner_id != user.id:
        raise HTTPException(status_code=404)
    return job


def _dir(job: Tracking3DJob) -> Path:
    return UPLOAD_ROOT / job.token


def _video_path(job: Tracking3DJob):
    for p in _dir(job).glob("video.*"):
        return p
    return None


def _render(request: Request, name: str, **ctx):
    return templates.TemplateResponse(request, name, {"request": request, "app_name": "AquaMetric",
                                                      "web_demo_mode": WEB_DEMO_MODE, **ctx})


def _gemini_config():
    try:
        from services.video_action_provider import provider_configuration
        return provider_configuration()
    except Exception:  # pragma: no cover - dépendance absente
        return {"configured": False, "message": "Moteur Gemini indisponible sur ce serveur.", "model": ""}


def _gemini_run(db: Session, job: Tracking3DJob):
    return db.scalar(select(Tracking3DGeminiRun).where(Tracking3DGeminiRun.job_id == job.id))


def _gemini_state(run):
    if not run:
        return None
    segs = json.loads(run.segments_json or "[]")
    done = sum(s.get("status") == "complete" for s in segs)
    stale = run.status in ("queued", "running") and run.updated_at and time.time() - run.updated_at > 300
    return {"status": "interrupted" if stale else run.status, "message": run.message, "completed": done,
            "total": len(segs), "active": (not stale) and run.status in ("queued", "running"),
            "progress": int(100 * done / len(segs)) if segs else 0,
            "failed": [{"start": s.get("start"), "error": s.get("error", "")} for s in segs if s.get("status") == "failed"][:5]}


def _job_dict(job: Tracking3DJob, run=None):
    return {"id": job.id, "mode": job.mode, "status": job.status, "progress": job.progress, "message": job.message,
            "title": job.title, "duration_s": job.duration_s, "gemini": _gemini_state(run)}


def _gemini_actions(run):
    """Actions Gemini de toutes les séquences terminées, sans doublon interne."""
    if not run:
        return []
    actions = []
    for seg in json.loads(run.segments_json or "[]"):
        if seg.get("status") == "complete":
            for a in (seg.get("result") or {}).get("actions", []):
                actions.append({**a, "counted": a.get("confidence", 0) >= .65})
    try:
        from services.video_action_report import canonical_actions
        return canonical_actions(actions)
    except Exception:  # pragma: no cover
        return actions


def _tracking_events(job):
    path = _dir(job) / "resultats" / "evenements.csv"
    if job.status != "done" or not path.exists():
        return None
    with path.open(encoding="utf-8-sig") as fh:
        return list(csv.DictReader(fh, delimiter=";"))


async def _store_video(video: UploadFile, d: Path):
    from services.video_convert import CONVERT_EXTENSIONS
    ext = Path(video.filename or "").suffix.lower()
    if ext not in VIDEO_EXT | CONVERT_EXTENSIONS:
        raise HTTPException(status_code=400, detail="Format vidéo non pris en charge ("
                            + ", ".join(e.lstrip(".") for e in sorted(VIDEO_EXT | CONVERT_EXTENSIONS)) + ").")
    d.mkdir(parents=True, exist_ok=True)
    dest = d / f"video{ext}"
    size, limit = 0, MAX_UPLOAD_MB * 1024 * 1024
    from services.resumable_upload import ReceivedFile, UploadProblem
    if isinstance(video, ReceivedFile):  # P2-848 : déjà reçu par morceaux, déplacé sans recopie
        try:
            video.move_to(dest)
        except UploadProblem as problem:
            shutil.rmtree(d, ignore_errors=True)
            raise HTTPException(status_code=problem.status, detail=problem.message) from None
        dest = await _convert_if_needed(dest, d)
        return await _probe_stored_video(dest, d, video.filename)
    try:
        with dest.open("wb") as fh:
            while True:
                chunk = await video.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > limit:
                    fh.close()
                    shutil.rmtree(d, ignore_errors=True)
                    raise HTTPException(status_code=413, detail=f"Vidéo trop lourde (max {MAX_UPLOAD_MB} Mo).")
                fh.write(chunk)
    except OSError:  # P1-842 : disque plein -> dossier partiel (plusieurs Go) effacé
        shutil.rmtree(d, ignore_errors=True)
        raise
    dest = await _convert_if_needed(dest, d)
    return await _probe_stored_video(dest, d, video.filename or "")


async def _probe_stored_video(dest: Path, d: Path, name: str) -> dict:
    """Durée connue, lecture OpenCV, image d'aperçu ; dossier nettoyé si la vidéo est illisible."""
    from starlette.concurrency import run_in_threadpool
    from services.video_duration import ensure_known_duration, plausible_duration
    await run_in_threadpool(ensure_known_duration, dest)  # P2-199 : enregistrement sans durée (WebM de navigateur)
    import cv2
    cap = cv2.VideoCapture(str(dest))
    if not cap.isOpened():
        shutil.rmtree(d, ignore_errors=True)
        raise HTTPException(status_code=400, detail="Vidéo illisible.")
    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)); h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    cap.set(cv2.CAP_PROP_POS_FRAMES, min(n - 1, int(fps * 5)) if n > 0 else 0)
    ok, frame = cap.read()
    if not ok:
        cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
        ok, frame = cap.read()
    cap.release()
    if not ok:
        shutil.rmtree(d, ignore_errors=True)
        raise HTTPException(status_code=400, detail="Impossible d'extraire une image de la vidéo.")
    cv2.imwrite(str(d / "frame.jpg"), frame, [cv2.IMWRITE_JPEG_QUALITY, 90])
    duration = plausible_duration(fps, n)  # inconnue = 0, jamais négative (P2-199)
    return {"width": w, "height": h, "fps": float(fps), "duration_s": round(duration, 1) if duration else 0.0,
            "video_name": (name or "")[:255]}


# P2-717 : analyse Tracking 3D lancée depuis un match qui a DÉJÀ sa vidéo importée (un fichier ou plusieurs parties
# assemblées) -> la vidéo du match est reprise côté serveur au lieu d'exiger un nouvel envoi du même fichier (souvent
# plusieurs Go). La tâche note de quel fichier du match elle vient : même fichier = instants identiques (alignement
# exact, décalage 0), tant que la vidéo du match n'a pas été réassemblée depuis.
SOURCE_MATCH_FILE = "source_match.json"


def _match_video_file(match) -> Path | None:
    if match is None:
        return None
    from tracking_routes import _video_file
    return _video_file(match)


async def _reuse_match_video(match, d: Path) -> dict:
    src = _match_video_file(match)
    if src is None:
        raise HTTPException(status_code=400, detail="Joindre le fichier vidéo du match pour le Tracking 3D.")
    d.mkdir(parents=True, exist_ok=True)
    dest = d / f"video{src.suffix.lower() or '.mp4'}"
    try:
        os.link(src, dest)            # même disque : aucune copie
    except OSError:
        from starlette.concurrency import run_in_threadpool
        try:
            await run_in_threadpool(shutil.copyfile, src, dest)
        except OSError:
            shutil.rmtree(d, ignore_errors=True)
            raise HTTPException(status_code=500, detail="Copie de la vidéo du match impossible (espace disque ?).") from None
    meta = await _probe_stored_video(dest, d, f"Vidéo importée du match ({src.name})")
    (d / SOURCE_MATCH_FILE).write_text(json.dumps({"match_id": match.id, "video_path": match.video_path}),
                                       encoding="utf-8")
    return meta


def job_uses_match_video(job, match) -> bool:
    """Vrai si la vidéo de la tâche est la vidéo importée ACTUELLE du match (même fichier, mêmes instants)."""
    try:
        info = json.loads((_dir(job) / SOURCE_MATCH_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return (isinstance(info, dict) and info.get("match_id") == match.id
            and bool(match.video_path) and info.get("video_path") == match.video_path)


async def _convert_if_needed(dest: Path, d: Path) -> Path:
    """P2-197 : caméscope (.mts / .m2ts), .ts, .mpg, .3gp, .wmv… acceptés comme à l'import principal (P2-119).

    Converti en .mp4 (remux sans perte quand les flux le permettent) AVANT la lecture OpenCV : le nombre d'images
    d'un flux MPEG-TS lu directement par OpenCV n'est qu'une estimation (durée et instants faux). Échec = message en
    français et dossier nettoyé — jamais une analyse sur un fichier mal lu."""
    from services.video_convert import VideoConvertError, convert_to_mp4, needs_conversion
    if not needs_conversion(dest):
        return dest
    from starlette.concurrency import run_in_threadpool
    try:
        target, _method = await run_in_threadpool(convert_to_mp4, dest)
    except VideoConvertError as exc:
        shutil.rmtree(d, ignore_errors=True)
        raise HTTPException(status_code=400, detail=f"Vidéo non convertible : {exc}") from None
    final = d / "video.mp4"
    if target != final:
        target.replace(final)
    return final


def _clean_name(value, default):
    value = " ".join(str(value or "").split())[:40]
    return value or default


# ------------------------------------------------- rattachement à un match du site (P2-29)
def _norm_name(value) -> str:
    return " ".join(str(value or "").split())[:40].casefold()


def _match_for_link(db: Session, user, match_id) -> "object | None":
    """Match du compte auquel rattacher la nouvelle analyse ; None si non demandé ; 400/404 sinon (rien n'est créé)."""
    raw = str(match_id or "").strip()
    if not raw:
        return None
    try:
        wanted = int(raw)
    except ValueError:
        raise HTTPException(status_code=400, detail="Match à rattacher invalide.") from None
    from models import Match
    match = db.get(Match, wanted) if user else None
    if not match or match.owner_id != user.id:
        raise HTTPException(status_code=404, detail="Match introuvable.")
    return match


def _match_names(db: Session, match) -> tuple[str, str]:
    from match_stats_routes import _coding, _names
    return _names(match, _coding(db, match.id))


def _match_prefill(db: Session, match) -> dict:
    """Valeurs proposées pour une analyse lancée depuis un match : équipes du match, lien YouTube du match."""
    from services.video import youtube_video_id
    a, b = _match_names(db, match)
    url = match.video_url if youtube_video_id(match.video_url or "") else ""
    return {"id": match.id, "label": f"{a} – {b}", "team_a": _clean_name(a, "Équipe A"),
            "team_b": _clean_name(b, "Équipe B"), "youtube_url": url,
            "has_video": _match_video_file(match) is not None}


def _link_job_to_match(db: Session, match, job, local_match_id: int | None = None) -> None:
    """Rattache la tâche au match (remplace un rattachement précédent). Correspondance d'équipes seulement si le nom
    de la 1re équipe de l'analyse est exactement celui d'une équipe du match ; décalage jamais deviné (vide)."""
    from match_stats_models import MatchTacticsLink
    from tracking_routes import _tactics_link
    a, b = _match_names(db, match)
    first = _norm_name(job.team_a_name)
    team_a_is = "A" if first == _norm_name(a) else "B" if first == _norm_name(b) else None
    link = _tactics_link(db, match.id)
    if link is None:
        link = MatchTacticsLink(match_id=match.id, owner_id=match.owner_id, job_id=job.id)
        db.add(link)
    link.job_id, link.offset_s, link.team_a_is = job.id, None, team_a_is
    link.local_match_id = local_match_id  # P2-32 : match local entier (plusieurs fichiers), sinon la tâche seule
    link.updated_at = datetime.now(timezone.utc)
    db.commit()


def _linked_match(db: Session, user, job):
    """Match du compte auquel la tâche est rattachée (lien retour sur la page de la tâche) ; None sinon."""
    try:
        from match_stats_models import MatchTacticsLink
        from models import Match
        link = db.scalar(select(MatchTacticsLink).where(MatchTacticsLink.job_id == job.id,
                                                        MatchTacticsLink.owner_id == user.id))
        match = db.get(Match, link.match_id) if link else None
        return match if match and match.owner_id == user.id else None
    except Exception:  # noqa: BLE001 - table absente (application réduite) : pas de lien retour
        return None


def _replaced_links(db: Session, user, match_ids, job_id: int | None = None) -> dict:
    """P1-597 : {match_id: {"job_id", "title", "offset"}} des matchs déjà rattachés à UNE AUTRE analyse Tracking 3D
    (rattacher la nouvelle la remplace et efface le décalage réglé) ; {} si indisponible."""
    ids = [int(i) for i in match_ids if i is not None]
    if not ids:
        return {}
    try:
        from match_stats_models import MatchTacticsLink
        links = db.scalars(select(MatchTacticsLink).where(MatchTacticsLink.match_id.in_(ids),
                                                          MatchTacticsLink.owner_id == user.id)).all()
        out = {}
        for link in links:
            if link.job_id is None or link.job_id == job_id:
                continue
            other = db.get(Tracking3DJob, link.job_id)
            title = (other.title or other.video_name or "").strip() if other and other.owner_id == user.id else ""
            out[link.match_id] = {"job_id": link.job_id, "title": title[:80], "offset": link.offset_s is not None}
        return out
    except Exception:  # noqa: BLE001 - table absente (application réduite) : aucun avertissement possible
        return {}


def _owned_matches(db: Session, user, job_id: int | None = None) -> list[dict]:
    """Matchs du compte proposés pour rattacher une tâche (50 plus récents) ; [] si indisponible.
    `replaces` : analyse Tracking 3D déjà rattachée au match (remplacée si on rattache celle-ci), sinon None."""
    try:
        from models import Match
        rows = db.scalars(select(Match).where(Match.owner_id == user.id).order_by(Match.id.desc()).limit(50)).all()
    except Exception:  # noqa: BLE001 - application réduite sans table des matchs
        return []
    replaced = _replaced_links(db, user, [m.id for m in rows], job_id)
    return [{"id": m.id, "label": " – ".join(x for x in (getattr(m.team, "name", "") or "", m.opponent or "") if x)
             + (f" ({m.match_date})" if m.match_date else ""), "replaces": replaced.get(m.id)} for m in rows]


@router.post("/tracking-3d/jobs/{job_id}/match")
def tracking_link_match(job_id: int, request: Request, match_id: str = Form(""), db: Session = Depends(get_db)):
    """P2-31 : rattache une tâche existante (même en cours) à un match du compte, depuis la page de la tâche."""
    user = _user(request, db)
    job = _job(db, user, job_id)
    match = _match_for_link(db, user, match_id)
    if match is None:
        raise HTTPException(status_code=400, detail="Choisir le match auquel rattacher cette analyse.")
    _link_job_to_match(db, match, job)
    return RedirectResponse(f"/matches/{match.id}/suivi#tactique", status_code=303)


# Version de la calibration : une calibration enregistrée par une version antérieure (moins juste) est
# recalculée au lieu d'être réutilisée.
CALIB_VERSION = "R36"


def _sibling_center(db, job, geometry=False):
    """Centre de caméra fiable d'un autre fichier du même match (analyse à la chaîne des quart-temps)."""
    try:
        from local_start_routes import LocalMatch, _schema, job_ids
        _schema(db)
        for m in db.query(LocalMatch).filter(LocalMatch.owner_id == job.owner_id).all():
            ids = job_ids(m)
            if job.id not in ids:
                continue
            best = None
            for jid in ids:
                if jid == job.id:
                    continue
                other = db.get(Tracking3DJob, jid)
                if other is None:
                    continue
                # R35 d'abord (repère du bassin calé sur le plan d'eau et les plots) : analyse, puis banc
                for f, bonus in ((_dir(other) / "camera_track.json", 0), (_dir(other) / "banc" / "repare.json", 0)):
                    if not f.exists():
                        continue
                    try:
                        raw = json.loads(f.read_text(encoding="utf-8"))
                    except ValueError:
                        continue
                    d = raw.get("correction_eau") or {}
                    q = d.get("quality") or {}
                    r35 = bool((q.get("bassin") or {}).get("lignes_de_but_m")) or raw.get("version") == "R35"
                    bq0 = q.get("bassin") or {}
                    # le quart dont le bassin colle le mieux au plan d'eau sert de référence pour le match
                    score = (q.get("fiable_pct") or 0) + (100 if r35 else 0) + bonus \
                        - 10.0 * float(bq0.get("ecart_bord_px") or 0) - (200 if bq0.get("verdict") == "faux" else 0)
                    if d.get("center") and (q.get("fiable_pct") or 0) >= 60 and (best is None or score > best[0]):
                        bq = q.get("bassin") or {}
                        if geometry and bq.get("lignes_de_but_m") and bq.get("marges_eau_m"):
                            best = (score, {"center": d["center"], "goals": bq["lignes_de_but_m"],
                                            "margins": bq["marges_eau_m"]})
                        elif not geometry:
                            best = (score, d["center"])
            return best[1] if best else None
    except Exception:  # noqa: BLE001
        return None
    return None


def _match_geometry(db, job, include_self=False):
    """R36 : géométrie du match (centre du trépied, lignes de but, marges d'eau, focale typique) tirée du fichier
    du même match le mieux calé (analyse R35/R36 ou banc d'essai)."""
    try:
        from local_start_routes import LocalMatch, _schema, job_ids
        from tracking3d.calib_check import load_track
        from tracking3d.world_fit import match_geometry
        _schema(db)
        best = None
        for m in db.query(LocalMatch).filter(LocalMatch.owner_id == job.owner_id).all():
            ids = job_ids(m)
            if job.id not in ids:
                continue
            for jid in ids:
                if jid == job.id and not include_self:
                    continue
                other = db.get(Tracking3DJob, jid)
                if other is None:
                    continue
                for f in (_dir(other) / "camera_track.json", _dir(other) / "banc" / "repare.json",
                          _dir(other) / "banc" / "cles.json"):
                    if not f.exists():
                        continue
                    try:
                        tr = load_track(json.loads(f.read_text(encoding="utf-8")))
                    except (ValueError, KeyError):
                        continue
                    geo = match_geometry(tr, 25.0)
                    if geo is None:
                        continue
                    chk = getattr(tr, "check", {}) or {}
                    bq = (tr.quality or {}).get("bassin") or {}
                    # une géométrie recopiée d'un autre quart (R36) n'est pas une référence : on préfère celle
                    # calée librement sur le plan d'eau et les plots, la plus récente à score égal
                    score = float(chk.get("fiable_pct") or 0) - 10.0 * float(bq.get("ecart_bord_px") or 0) \
                        - (200 if bq.get("verdict") == "faux" else 0) \
                        - (100 if "R36" in str(bq.get("methode_bassin", "")) else 0) + f.stat().st_mtime / 1e10
                    if best is None or score > best[0]:
                        best = (score, geo, tr, other, f)
        if best is None:
            return None
        geo = best[1]
        if os.getenv("AQUAMETRIC_CONE_MAP", "0") != "1":
            geo["plots"] = None          # règlement : la carte apprise sur une calibration imparfaite s'étalait
        elif not geo.get("plots"):
            # carte des plots apprise une fois sur le fichier de référence (mise en cache)
            _, _, tr, other, f = best
            cache = _dir(other) / "banc" / f"plots_{f.stem}.json"
            try:
                geo["plots"] = json.loads(cache.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                from tracking3d.world_fit import learn_cone_map
                t0, t1 = float(tr.times[0]), float(tr.times[-1])
                geo["plots"] = learn_cone_map(tr, _video_path(other), 25.0, 20.0, t0, t1)
                cache.parent.mkdir(exist_ok=True)
                cache.write_text(json.dumps(geo["plots"]), encoding="utf-8")
        return geo
    except Exception:  # noqa: BLE001
        return None


def _ocr_state_safe():
    try:
        from tracking3d.ocr import ocr_status
        return ocr_status()
    except Exception:  # noqa: BLE001
        return None


# ------------------------------------------------------------------ pages
@router.get("/tracking-3d", response_class=HTMLResponse)
def tracking_home(request: Request, match_id: str = "", db: Session = Depends(get_db)):
    user = _optional_user(request, db)
    for_match = _match_prefill(db, _match_for_link(db, user, match_id)) if (user and match_id) else None
    if for_match:  # P1-597 : nommer l'analyse rattachée qui sera remplacée (au lieu d'un « éventuellement »)
        for_match["replaces"] = _replaced_links(db, user, [for_match["id"]]).get(for_match["id"])
    jobs = []
    if user:
        jobs = db.scalars(select(Tracking3DJob).where(Tracking3DJob.owner_id == user.id)
                          .order_by(Tracking3DJob.id.desc()).limit(30)).all()
    gem = _gemini_config()
    return _render(request, "tracking3d_index.html", user=user, jobs=jobs, max_mb=MAX_UPLOAD_MB,
                   max_segment=MAX_SEGMENT_S, gemini_ready=bool(gem.get("configured")),
                   gemini_message=gem.get("message", ""), modes=MODES, for_match=for_match,
                   local_app=os.getenv("AQUAMETRIC_LOCAL", "0") == "1", ocr=_ocr_state_safe())


@router.get("/tracking-3d/demo", response_class=HTMLResponse)
def tracking_demo(request: Request, db: Session = Depends(get_db)):
    user = _optional_user(request, db)
    scene = BASE_DIR / "static" / "tracking3d" / "demo_scene3d.json"
    data = json.loads(scene.read_text(encoding="utf-8"))
    from tracking3d.fusion import fuse
    fusion = fuse(data.get("events", []), None, team_names=("Blancs", "Bleus"))
    summary = {"joueuses": data.get("stats", []), "possession_equipes": {}}
    return _render(request, "tracking3d_result.html", user=user, job=None, demo=True, summary=summary,
                   fusion=fusion, gemini=None, scene_url="/static/tracking3d/demo_scene3d.json",
                   files={}, heatmap_url=None, video_url=None, has_tracking=True, has_gemini=False)


@router.post("/tracking-3d/new")
async def tracking_new(request: Request, mode: str = Form("tracking"), title: str = Form(""),
                       youtube_url: str = Form(""), yt_start: str = Form(""), yt_end: str = Form(""),
                       offset: str = Form(""), team_a_name: str = Form("Blancs"), team_b_name: str = Form("Bleus"),
                       video: list[UploadFile] | None = File(None), match_id: str = Form(""),
                       video_envois: list[str] = Form([]),
                       db: Session = Depends(get_db)):
    user = _user(request, db)
    from tracking3d.youtube import YouTubeLinkError, normalize_youtube_url, parse_clock
    if mode not in MODES:
        raise HTTPException(status_code=400, detail="Chemin d'analyse inconnu.")
    target_match = _match_for_link(db, user, match_id)          # P2-29 : vérifié avant toute création
    files = [f for f in (video or []) if f is not None and f.filename]
    from services.resumable_upload import UploadProblem, received_files
    try:  # P2-848 : fichiers reçus par morceaux (liste vide si la fonction est appelée directement)
        files += received_files(UPLOAD_ROOT.parent, user.id, video_envois)
    except UploadProblem as problem:
        raise HTTPException(status_code=problem.status, detail=problem.message) from None
    local_app = os.getenv("AQUAMETRIC_LOCAL", "0") == "1"
    if target_match is not None and len(files) > 1 and not (local_app and mode == "tracking"):
        raise HTTPException(status_code=400, detail="Une analyse rattachée à un match prend un seul fichier vidéo.")
    if mode == "tracking" and files and local_app and (target_match is None or len(files) > 1):
        # Logiciel local : un ou plusieurs fichiers (ex. les 4 quart-temps) -> analyses lancées automatiquement
        # l'une après l'autre, sans écran de réglages, puis un seul rapport du match. P2-32 : lancées depuis un
        # match du site, le match ENTIER (chaîne des fichiers) lui est rattaché.
        return await _new_match_from_uploads(request, db, user, files, title, team_a_name, team_b_name,
                                             target_match=target_match)
    if mode == "both" and len(files) > 1:
        raise HTTPException(status_code=400, detail="Le chemin « les deux » prend un seul fichier vidéo.")
    video = files[0] if files else None
    has_file = video is not None
    job = Tracking3DJob(owner_id=user.id, token=uuid.uuid4().hex, mode=mode,
                        team_a_name=_clean_name(team_a_name, "Blancs"), team_b_name=_clean_name(team_b_name, "Bleus"))
    if job.team_a_name == job.team_b_name:
        raise HTTPException(status_code=400, detail="Les deux équipes doivent avoir des noms différents.")
    if mode in ("youtube", "both"):
        gem = _gemini_config()
        if not gem.get("configured"):
            raise HTTPException(status_code=409, detail=gem.get("message") or "Gemini n'est pas activé sur ce serveur.")
        try:
            job.youtube_url = normalize_youtube_url(youtube_url)
            start = parse_clock(yt_start) or 0.0
            end = parse_clock(yt_end)
            off = parse_clock(offset.lstrip("-")) if offset.strip() else None
        except (YouTubeLinkError, ValueError) as e:
            raise HTTPException(status_code=400, detail=str(e)) from None
        if end is None or end <= start:
            raise HTTPException(status_code=400, detail="Indiquer la fin de l'analyse dans la vidéo YouTube (après le début).")
        if end - start > MAX_YOUTUBE_S:
            raise HTTPException(status_code=400, detail=f"Analyse YouTube limitée à {MAX_YOUTUBE_S / 3600:g} h par lancement.")
        job.yt_start_s, job.yt_end_s = float(start), float(end)
        if off is not None:
            job.offset_s = -off if offset.strip().startswith("-") else off
    if mode in ("tracking", "both"):
        if has_file:
            meta = await _store_video(video, _dir(job))
        elif _match_video_file(target_match) is not None:
            meta = await _reuse_match_video(target_match, _dir(job))
        else:
            raise HTTPException(status_code=400, detail="Joindre le fichier vidéo du match pour le Tracking 3D.")
        for k, v in meta.items():
            setattr(job, k, v)
    job.title = (title or (video.filename if has_file else "") or job.youtube_url or "Analyse")[:200]
    if mode == "youtube":
        job.status, job.message = "gemini_only", ""
    db.add(job)
    db.commit()
    if target_match is not None:
        _link_job_to_match(db, target_match, job)
    if mode in ("youtube", "both"):
        db.add(Tracking3DGeminiRun(job_id=job.id, status="queued", message="En file d'attente",
                                   model=_gemini_config().get("model", ""), updated_at=time.time()))
        db.commit()
        _submit_gemini(job.id)
    target = f"/tracking-3d/jobs/{job.id}" + ("/calibrate" if mode != "youtube" else "")
    return RedirectResponse(target, status_code=303)


async def _new_match_from_uploads(request, db, user, files, title, team_a_name, team_b_name, target_match=None):
    from local_start_routes import launch_match
    a = _clean_name(team_a_name, "Équipe A")
    b = _clean_name(team_b_name, "Équipe B")
    if a == b:
        raise HTTPException(status_code=400, detail="Les deux équipes doivent avoir des noms différents.")
    from services.video_convert import CONVERT_EXTENSIONS
    refused = [f.filename for f in files if Path(f.filename or "").suffix.lower() not in VIDEO_EXT | CONVERT_EXTENSIONS]
    if refused:  # P2-198 : vérifié AVANT tout enregistrement
        raise HTTPException(status_code=400, detail=f"Format vidéo non pris en charge : {', '.join(refused[:5])}.")
    from services.video_parts import duplicate_message, duplicate_streams
    found = duplicate_streams([(f.file, f.filename or "vidéo") for f in files])
    if found:  # P1-295 : même vidéo choisie deux fois → durée et actions doublées dans le match regroupé
        raise HTTPException(status_code=400, detail=duplicate_message(found))
    jobs = []
    try:
        from services.natural_order import natural_key
        for f in sorted(files, key=lambda f: natural_key(f.filename or "")):  # P2-204 : Q2 avant Q10
            job = Tracking3DJob(owner_id=user.id, token=uuid.uuid4().hex, mode="tracking", team_a_name=a,
                                team_b_name=b)
            try:
                meta = await _store_video(f, _dir(job))
            except HTTPException as exc:
                raise HTTPException(status_code=exc.status_code, detail=f"{f.filename} : {exc.detail}") from None
            for k, v in meta.items():
                setattr(job, k, v)
            job.title = (f"{title.strip()} · {f.filename}" if title.strip() else f.filename)[:200]
            db.add(job)
            db.commit()
            jobs.append(job)
    except HTTPException:
        # P2-198 : un fichier illisible au milieu de la sélection laissait les analyses des fichiers précédents
        # (« uploaded », sans match) dans la liste, avec leurs vidéos sur le disque. Tout ou rien.
        for job in jobs:
            shutil.rmtree(_dir(job), ignore_errors=True)
            db.delete(job)
        db.commit()
        raise
    match = launch_match(db, user, jobs, a, b, request, title=title)
    if target_match is not None:
        _link_job_to_match(db, target_match, jobs[0], local_match_id=match.id)
    return RedirectResponse(f"/analyser/match/{match.id}", status_code=303)


@router.post("/tracking-3d/upload")
async def tracking_upload(request: Request, video: UploadFile = File(...), title: str = Form(""),
                          db: Session = Depends(get_db)):
    """Compatibilité : chemin « fichier · Tracking 3D » seul."""
    return await tracking_new(request, mode="tracking", title=title, youtube_url="", yt_start="", yt_end="",
                              offset="", team_a_name="Blancs", team_b_name="Bleus", video=[video], match_id="",
                              db=db)


@router.get("/tracking-3d/jobs/{job_id}/calibrate", response_class=HTMLResponse)
def tracking_calibrate_page(job_id: int, request: Request, db: Session = Depends(get_db)):
    user = _user(request, db)
    job = _job(db, user, job_id)
    if job.mode == "youtube":
        return RedirectResponse(f"/tracking-3d/jobs/{job.id}", status_code=303)
    # Page « Réglages » : aucune mesure manuelle, la calibration du bassin est calculée pendant l'analyse.
    return _render(request, "tracking3d_calibrate.html", user=user, job=job,
                   colors=COLOR_LABELS, ball_colors=BALL_LABELS, max_segment=MAX_SEGMENT_S,
                   suggested_halftime=_suggested_halftime(db, user, job), prefill=_settings_prefill(db, user, job))


def _settings_prefill(db: Session, user, job) -> dict:
    """P1-594 : réglages pré-remplis de la page « Réglages ». Relance : ceux de l'analyse précédente (avant : bassin
    25 × 20, bonnets blancs / bleus, segment entier… remis en silence). Première analyse d'une tâche rattachée à un
    match : bassin du match (catégorie + longueur réglée, comme le rapport) — avant, un match masculin (30 m) était
    analysé sur 25 m par défaut, positions, distances et zones fausses. Rien de deviné sinon (défauts du formulaire)."""
    out: dict = {}
    try:
        params = json.loads(job.params_json) if job.params_json else {}
    except ValueError:
        params = {}
    if isinstance(params, dict) and params:
        keep = ("pool_length", "pool_width", "start_s", "end_s", "team_a_color", "team_b_color", "team_a_defends_left",
                "halftime_s", "ocr", "overlay", "ball_color")
        out = {k: params[k] for k in keep if params.get(k) is not None}
        out["from"] = "previous"
        return out
    match = _linked_match(db, user, job)
    if match is not None:
        try:
            from tracking_routes import _pool
            pool = _pool(match, db)
            out = {"pool_length": float(pool.length), "pool_width": float(pool.width), "from": "match"}
        except Exception:  # noqa: BLE001 - application réduite : défauts du formulaire
            out = {}
    return out


def _suggested_halftime(db: Session, user, job) -> dict | None:
    """P2-185 : mi-temps pré-remplie quand la tâche est rattachée à un match dont le codage la situe ET que le
    décalage entre les deux vidéos a été saisi. Sinon None (jamais deviné)."""
    try:
        match = _linked_match(db, user, job)
        if match is None:
            return None
        from match_stats_routes import _coding
        from services.tactics_link import timeline_alignment
        from services.tracking_setup import halftime_from_coding, job_halftime_from_match
        from tracking_routes import _tactics_link
        coding = _coding(db, match.id)
        match_ht = halftime_from_coding(coding.csv_text if coding else "")
        if match_ht is None:
            return None
        link = _tactics_link(db, match.id)
        if link is None or link.job_id != job.id:
            return None
        # Seul un décalage SAISI cale le temps du fichier suivi sur la vidéo du match (une même vidéo YouTube ne dit
        # rien du fichier importé pour le suivi, qui peut commencer ailleurs).
        alignment = timeline_alignment(offset_s=link.offset_s, same_match_file=job_uses_match_video(job, match))
        if alignment.get("mode") not in ("offset", "same_file"):
            return None
        value = job_halftime_from_match(match_ht, alignment.get("offset_s"), job.duration_s)
        if value is None:
            return None
        return {"value": value, "label": f"pré-remplie depuis le codage du match rattaché ({alignment.get('label')}) — à vérifier"}
    except Exception:  # noqa: BLE001 - application réduite (pas de codage / de rattachement) : pas de suggestion
        return None


class StartPayload(BaseModel):
    start_s: float = Field(0.0, ge=0)
    end_s: float | None = None
    team_a_name: str = Field("", max_length=40)
    team_a_color: str = "blanc"
    team_b_name: str = Field("", max_length=40)
    team_b_color: str = "bleu"
    team_a_defends_left: bool = True
    halftime_s: float | None = Field(None, ge=0)   # instant vidéo de la mi-temps (changement de côté, P1-97)
    ocr: bool = True
    overlay: bool = True
    ball_color: str = "jaune"
    # Calibration toujours automatique (aucun repère cliqué, caméra fixe ou mobile) : seules les
    # dimensions du bassin sont demandées.
    pool_length: float = Field(25.0, ge=10, le=40)
    pool_width: float = Field(20.0, ge=8, le=30)


# R51 : 2 Go était une marge prise après le plantage (7 fils de détection + 6 processus de calibration). Avec
# 2 fils, une file de 4 images (≈ 25 Mo) et l'analyse à 5 i/s, 1,2 Go libres suffisent ; en dessous, mode économe.
MIN_FREE_RAM_GB = 1.2
ECO_FREE_RAM_GB = 0.8


def _ram_gb():
    """(totale, libre) en Go, ou (None, None) si inconnu. Windows : GlobalMemoryStatusEx ; sinon /proc/meminfo."""
    try:
        import ctypes
        if os.name == "nt":
            class _MS(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            m = _MS()
            m.dwLength = ctypes.sizeof(_MS)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
                return m.ullTotalPhys / 1e9, m.ullAvailPhys / 1e9
        else:
            info = {}
            for line in open("/proc/meminfo", encoding="utf-8"):
                k, v = line.split(":", 1)
                info[k] = float(v.split()[0]) * 1024 / 1e9
            return info.get("MemTotal"), info.get("MemAvailable")
    except Exception:  # noqa: BLE001
        pass
    return None, None


def _free_ram_gb():
    return _ram_gb()[1]


@router.get("/tracking-3d/memoire")
def ram_status(request: Request, db: Session = Depends(get_db)):
    """Mémoire vive du PC (Go) et seuil demandé pour lancer une analyse."""
    _user(request, db)
    tot, free = _ram_gb()
    return {"totale_go": round(tot, 1) if tot else None, "libre_go": round(free, 1) if free else None,
            "minimum_pour_analyser_go": MIN_FREE_RAM_GB}


@router.get("/tracking-3d/processus")
def top_processes(request: Request, db: Session = Depends(get_db)):
    """Programmes qui occupent le plus de mémoire vive (Mo, regroupés par nom) — lecture seule."""
    _user(request, db)
    if os.name != "nt":
        return {"processus": []}
    import subprocess
    ps = ("Get-Process | Group-Object ProcessName | ForEach-Object { [pscustomobject]@{n=$_.Name;c=$_.Count;"
          "mo=[math]::Round(($_.Group | Measure-Object WorkingSet64 -Sum).Sum/1MB)} } | Sort-Object mo -Descending"
          " | Select-Object -First 15 | ConvertTo-Json -Compress")
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                           capture_output=True, text=True, timeout=60)
        rows = json.loads(r.stdout or "[]")
    except Exception as exc:  # noqa: BLE001
        return {"erreur": str(exc)[:200]}
    return {"processus": [{"nom": x["n"], "nb": x["c"], "mo": x["mo"]} for x in (rows if isinstance(rows, list) else [rows])]}


_REFINE = {}


@router.post("/tracking-3d/jobs/{job_id}/affiner-calibration")
def refine_calibration(job_id: int, request: Request, budget: int = 2400, complet: int = 0, densifier: int = 0, db: Session = Depends(get_db)):
    """R49 : affine la calibration enregistrée à 1280 px (bord de l'eau + plots), en tâche de fond, un seul fil.
    L'ancienne calibration est gardée dans camera_track_avant_affinage.json."""
    import shutil
    import threading
    from tracking3d.calib_check import load_track
    from tracking3d.world_fit import densify_keyframes, refine_keyframes
    job = _job(db, _user(request, db), job_id)
    if _REFINE.get(job_id, {}).get("etat") == "en cours":
        return _REFINE[job_id]
    if job.id in _ACTIVE:
        raise HTTPException(status_code=409, detail="Une analyse est en cours sur cette vidéo.")
    free = _free_ram_gb()
    if free is not None and free < 0.6:
        raise HTTPException(status_code=409, detail=f"Mémoire vive libre insuffisante ({free:.1f} Go).")
    d = _dir(job)
    tf = d / "camera_track.json"
    params = json.loads(job.params_json or "{}")
    L, W = float(params.get("pool_length", 25)), float(params.get("pool_width", 20))
    video = _video_path(job)
    st = _REFINE[job_id] = {"etat": "en cours", "progression": 0, "message": "démarrage"}

    def run():
        try:
            saved = json.loads(tf.read_text(encoding="utf-8"))
            tr = load_track(saved)
            bk = d / ("camera_track_avant_densification.json" if densifier else
                      "camera_track_avant_recalage.json" if complet else "camera_track_avant_affinage.json")
            if not bk.exists():
                shutil.copyfile(tf, bk)
            if densifier:
                tr = densify_keyframes(tr, video, L, W, budget_s=float(budget),
                                       progress=lambda p, m: st.update(progression=p, message=m),
                                       log=lambda m: st.update(message=m))
                out = tr.to_dict()
                out.update({k: v for k, v in saved.items() if k not in out})
                tf.write_text(json.dumps(out), encoding="utf-8")
                st.update(etat="fini", progression=100, resultat=tr.check.get("densification"))
                return
            tr = refine_keyframes(tr, video, L, W, budget_s=float(budget), exhaustive=bool(complet),
                                  progress=lambda p, m: st.update(progression=p, message=m),
                                  log=lambda m: st.update(message=m))
            out = tr.to_dict()
            out.update({k: v for k, v in saved.items() if k not in out})
            tf.write_text(json.dumps(out), encoding="utf-8")
            st.update(etat="fini", progression=100, resultat=tr.check.get("affinage_1280"))
        except Exception as exc:  # noqa: BLE001
            st.update(etat="erreur", message=str(exc)[:500])

    threading.Thread(target=run, daemon=True, name="t3d-affinage").start()
    return st


@router.get("/tracking-3d/jobs/{job_id}/affiner-calibration")
def refine_calibration_state(job_id: int, request: Request, db: Session = Depends(get_db)):
    _job(db, _user(request, db), job_id)
    return _REFINE.get(job_id, {"etat": "aucun"})


@router.get("/tracking-3d/jobs/{job_id}/mesure-vitesse")
def speed_probe(job_id: int, request: Request, n: int = 12, db: Session = Depends(get_db)):
    """R50 : temps de calcul par image de chaque étape de l'analyse, mesuré sur ce PC (objectif : analyser à la
    vitesse de lecture, x1). Un seul fil, quelques images : sans risque pour la mémoire."""
    import copy
    import time as _t
    import cv2
    import numpy as np
    from dataclasses import replace as _rep
    from tracking3d import ball_learn, cap_learn
    from tracking3d.detect import Detector
    from tracking3d.video import open_video
    from tracking3d.world_fit import undistort_image
    job = _job(db, _user(request, db), job_id)
    params = json.loads(job.params_json or "{}")
    track, k1, cfg = ball_learn.job_context(_dir(job), copy.deepcopy(_config_from_params(params)))
    sorter = cap_learn.load_sorter(_dir(job))
    bs = ball_learn.load_sorter(ball_learn.choose_model(_dir(job), params.get("ball_color", "jaune")))
    cap = open_video(_video_path(job))
    fps = float(cap.get(5) or 25.0)
    total = int(cap.get(7) or 0)
    W0, H0 = int(cap.get(3)), int(cap.get(4))
    T = {"seek_lecture": 0.0, "lecture_suivante": 0.0, "redressement": 0.0, "camera": 0.0, "detection": 0.0,
         "tri_ballon": 0.0}
    nb = nd = 0
    prof = {}
    for f in np.linspace(0.1 * total, 0.9 * total, n).astype(int):
        t0 = _t.perf_counter()
        cap.set(1, int(f))
        ok, img = cap.read()
        t1 = _t.perf_counter()
        ok2, _ = cap.read()
        t2 = _t.perf_counter()
        if not ok:
            continue
        img = undistort_image(img, k1)
        t3 = _t.perf_counter()
        cam = track.camera_at(f / fps)
        det = Detector(cam, cfg)
        det.cap_sorter = sorter
        det._prof = prof
        t4 = _t.perf_counter()
        dets, balls = det.detect_raw(img)
        t5 = _t.perf_counter()
        tb = _t.perf_counter()
        det.detect_raw(img, hints="ballon")
        T["balle_seule"] = T.get("balle_seule", 0.0) + _t.perf_counter() - tb
        t5 = _t.perf_counter()
        if len(dets) >= 4:
            det.detect_raw(img, hints=[(x.u, x.v, x.r_px) for x in dets])
            T["detection_legere"] = T.get("detection_legere", 0.0) + _t.perf_counter() - t5
            nl = T.get("_nl", 0) + 1
            T["_nl"] = nl
        t5 = _t.perf_counter()
        if balls and bs is not None:
            bs.score(img, balls, [ball_learn.ball_radius(cam, cfg, b) for b in balls])
        t6 = _t.perf_counter()
        T["seek_lecture"] += t1 - t0
        T["lecture_suivante"] += t2 - t1
        T["redressement"] += t3 - t2
        T["camera"] += t4 - t3
        T["detection"] += t5 - t4
        T["tri_ballon"] += t6 - t5
        nb += len(balls)
        nd += len(dets)
    cap.release()
    m = max(1, n)
    nl = T.pop("_nl", 0)
    leg = T.pop("detection_legere", 0.0)
    per = {k: round(1000 * v / m, 1) for k, v in T.items()}
    per["detection_legere"] = round(1000 * leg / max(1, nl), 1)
    work = per["lecture_suivante"] + per["redressement"] + per["camera"] + per["detection"] + per["tri_ballon"]
    det_parts = {k: (round(1000 * v / m, 1) if not k.startswith("n_") else round(v / m)) for k, v in prof.items()}
    return {"ms_par_image": per, "detail_detection": det_parts, "video": [W0, H0, round(fps, 2)], "images": n, "bonnets_moy": round(nd / m, 1),
            "ballons_candidats_moy": round(nb / m, 1), "ms_traitement_image": round(work, 1),
            "images_par_seconde_possibles": round(1000 / max(work, 1e-3), 2),
            "lecture_seule_ips": round(1000 / max(per["lecture_suivante"], 1e-3), 1)}


_NUMEXP = {}


@router.post("/tracking-3d/jobs/{job_id}/exporter-numeros")
def export_number_set(job_id: int, request: Request, size: int = 64, db: Session = Depends(get_db)):
    """R51 : jeu de vignettes de bonnets NUMÉROTÉS pour entraîner le lecteur de numéros : ancres des numéros
    lus (planches, figer-numeros) + numéros saisis sur la page de test. Vignette en pleine résolution autour du
    bonnet (2,2 rayons), mise à size×size. Écrit dans le dossier de l'application (_donnees/) ; tâche de fond,
    images lues dans l'ordre, une à la fois (mémoire)."""
    import threading
    import cv2
    import numpy as np
    from tracking3d import num_learn
    from tracking3d.ball_review import _read
    job = _job(db, _user(request, db), job_id)
    if _NUMEXP.get(job_id, {}).get("etat") == "en cours":
        return _NUMEXP[job_id]
    d = _dir(job)
    params = json.loads(job.params_json or "{}")
    video = _video_path(job)
    cols = {"A": params.get("team_a_color", "blanc"), "B": params.get("team_b_color", "noir")}
    names = {params.get("team_a_name", ""): "A", params.get("team_b_name", ""): "B"}
    items = []
    for a in num_learn._raw_labels(d).values():
        if not isinstance(a.get("numero"), int):
            continue
        team = names.get(a.get("equipe"), a.get("equipe"))
        for fr, u, v, r in a.get("ancres") or []:
            items.append((int(fr), float(u), float(v), float(r), int(a["numero"]), str(team), "ancre", str(a.get("id"))))
    tf = d / "test_complet.jsonl"
    if tf.exists():
        for line in tf.read_text(encoding="utf-8").splitlines():
            try:
                a = json.loads(line)
            except ValueError:
                continue
            for x in a.get("dets", []):
                if isinstance(x.get("numero"), int) and not x.get("faux"):
                    items.append((int(a["frame"]), float(x["u"]), float(x["v"]), float(x["r"]), int(x["numero"]),
                                  str(x.get("cls")), "test", ""))
    st = _NUMEXP[job_id] = {"etat": "en cours", "fait": 0, "total": len(items)}
    out_dir = Path(__file__).resolve().parent / "_donnees"
    out_dir.mkdir(exist_ok=True)

    def run():
        try:
            from tracking3d.ball_learn import job_context
            import copy
            track, k1, cfg = job_context(d, copy.deepcopy(_config_from_params(params)))
            X, M = [], []
            by = {}
            for it in items:
                by.setdefault(it[0], []).append(it)
            for i, fr in enumerate(sorted(by)):
                img, _, _ = _read(video, fr, k1)
                st["fait"] = i + 1
                if img is None:
                    continue
                H, W = img.shape[:2]
                for (_, u, v, r, num, team, src, pid) in by[fr]:
                    half = int(max(6, 2.2 * r))
                    x0, y0 = int(u) - half, int(v) - half
                    if x0 < 0 or y0 < 0 or x0 + 2 * half > W or y0 + 2 * half > H:
                        continue
                    X.append(cv2.resize(img[y0:y0 + 2 * half, x0:x0 + 2 * half], (size, size),
                                        interpolation=cv2.INTER_AREA if half * 2 > size else cv2.INTER_CUBIC))
                    M.append([fr, u, v, r, num])
                    st.setdefault("meta", []).append([team, src, pid])
            np.savez_compressed(out_dir / f"numeros_job{job_id}.npz", X=np.array(X, np.uint8).reshape(-1, size, size, 3),
                                meta=np.array(M, np.float32).reshape(-1, 5),
                                info=np.array(st.get("meta", []), dtype=object).reshape(-1, 3).astype(str))
            st.pop("meta", None)
            st.update(etat="fini", vignettes=len(X), fichier=str(out_dir / f"numeros_job{job_id}.npz"))
        except Exception as exc:  # noqa: BLE001
            st.pop("meta", None)
            st.update(etat="erreur", message=str(exc)[:400])

    st["fait"] = 0
    threading.Thread(target=run, daemon=True, name="t3d-export-numeros").start()
    return {k: v for k, v in st.items() if k != "meta"}


@router.post("/tracking-3d/jobs/{job_id}/exporter-bonnets-proches")
def export_near_caps(job_id: int, request: Request, n: int = 400, rmin: float = 12.0, size: int = 64,
                     db: Session = Depends(get_db)):
    """R51 : vignettes des bonnets PROCHES de la caméra (rayon >= rmin px), sur n images réparties sur le
    quart-temps : c'est là que le numéro est lisible. Sert à étiqueter (Claude / l'utilisatrice) et à entraîner le
    lecteur. Un seul fil, tâche de fond ; écrit _donnees/bonnets_proches_job{id}.npz."""
    import copy
    import threading
    import cv2
    import numpy as np
    from tracking3d import ball_learn, cap_learn
    from tracking3d.ball_review import _read
    from tracking3d.detect import Detector
    job = _job(db, _user(request, db), job_id)
    key = ("proches", job_id)
    if _NUMEXP.get(key, {}).get("etat") == "en cours":
        return _NUMEXP[key]
    d = _dir(job)
    params = json.loads(job.params_json or "{}")
    video = _video_path(job)
    st = _NUMEXP[key] = {"etat": "en cours", "fait": 0, "total": int(n)}
    out_dir = Path(__file__).resolve().parent / "_donnees"
    out_dir.mkdir(exist_ok=True)

    def run():
        try:
            track, k1, cfg = ball_learn.job_context(d, copy.deepcopy(_config_from_params(params)))
            sorter = cap_learn.load_sorter(d)
            bs = ball_learn.load_sorter(ball_learn.choose_model(d, params.get("ball_color", "jaune")))
            _, fps, total = _read(video, 0, k1)
            X, M = [], []
            for i, fr in enumerate(np.linspace(0.01 * total, 0.99 * total, int(n)).astype(int)):
                st["fait"] = i + 1
                img, _, _ = _read(video, int(fr), k1)
                if img is None:
                    continue
                cam = track.camera_at(fr / fps)
                det = Detector(cam, cfg)
                det.cap_sorter = sorter
                dets, balls = det.detect_raw(img)
                if balls and bs is not None:
                    from dataclasses import replace as _rep
                    ps = bs.score(img, balls, [ball_learn.ball_radius(cam, cfg, b) for b in balls])
                    dets = Detector.drop_caps_on_ball(dets, [_rep(b, score=p) for b, p in zip(balls, ps)])
                H, W = img.shape[:2]
                for dd in dets:
                    r = float(dd.r_px)
                    if r < rmin or float(dd.score) < 0.8:
                        continue
                    half = int(max(6, 2.2 * r))
                    x0, y0 = int(dd.u) - half, int(dd.v) - half
                    if x0 < 0 or y0 < 0 or x0 + 2 * half > W or y0 + 2 * half > H:
                        continue
                    X.append(cv2.resize(img[y0:y0 + 2 * half, x0:x0 + 2 * half], (size, size), interpolation=cv2.INTER_AREA))
                    M.append([fr, dd.u, dd.v, r, {"A": 0, "B": 1, "GK": 2}.get(dd.cls, 3)])
            np.savez_compressed(out_dir / f"bonnets_proches_job{job_id}.npz", X=np.array(X, np.uint8).reshape(-1, size, size, 3),
                                meta=np.array(M, np.float32).reshape(-1, 5))
            st.update(etat="fini", vignettes=len(X))
        except Exception as exc:  # noqa: BLE001
            st.update(etat="erreur", message=str(exc)[:400])

    threading.Thread(target=run, daemon=True, name="t3d-bonnets-proches").start()
    return st


@router.get("/tracking-3d/jobs/{job_id}/exporter-bonnets-proches")
def export_near_caps_state(job_id: int, request: Request, db: Session = Depends(get_db)):
    _job(db, _user(request, db), job_id)
    return _NUMEXP.get(("proches", job_id), {"etat": "aucun"})


@router.post("/tracking-3d/jobs/{job_id}/exporter-ballons")
def export_ball_set(job_id: int, request: Request, n: int = 160, top: int = 8, size: int = 64,
                    db: Session = Depends(get_db)):
    """R52 : jeu d'étiquetage du ballon : sur n images réparties sur le quart-temps, l'image réduite (1280 px) et
    les `top` meilleurs candidats ballon (vignette pleine résolution, 2,5 rayons) avec leur note actuelle.
    Écrit _donnees/ballons_job{id}.npz (tâche de fond, un seul fil)."""
    import copy
    import threading
    import cv2
    import numpy as np
    from tracking3d import ball_learn, cap_learn
    from tracking3d.ball_review import _read
    from tracking3d.detect import Detector
    job = _job(db, _user(request, db), job_id)
    key = ("ballons", job_id)
    if _NUMEXP.get(key, {}).get("etat") == "en cours":
        return _NUMEXP[key]
    d = _dir(job)
    params = json.loads(job.params_json or "{}")
    video = _video_path(job)
    st = _NUMEXP[key] = {"etat": "en cours", "fait": 0, "total": int(n)}
    out_dir = Path(__file__).resolve().parent / "_donnees"
    out_dir.mkdir(exist_ok=True)

    def run():
        try:
            track, k1, cfg = ball_learn.job_context(d, copy.deepcopy(_config_from_params(params)))
            sorter = cap_learn.load_sorter(d)
            bs = ball_learn.load_sorter(ball_learn.choose_model(d, params.get("ball_color", "jaune")))
            _, fps, total = _read(video, 0, k1)
            X, M, J = [], [], []
            rng = np.random.default_rng(0)
            frames = np.sort(rng.choice(np.arange(int(0.02 * total), int(0.98 * total)), int(n), replace=False))
            for i, fr in enumerate(frames):
                st["fait"] = i + 1
                img, _, _ = _read(video, int(fr), k1)
                if img is None:
                    continue
                cam = track.camera_at(fr / fps)
                det = Detector(cam, cfg)
                det.cap_sorter = sorter
                _, balls = det.detect_raw(img, hints="ballon")
                if not balls:
                    sc = []
                else:
                    sc = bs.score(img, balls, [ball_learn.ball_radius(cam, cfg, b) for b in balls]) if bs is not None \
                        else [0.0] * len(balls)
                order = np.argsort(-np.asarray(sc))[:top] if len(sc) else []
                H, W = img.shape[:2]
                small = cv2.resize(img, (1280, int(H * 1280 / W)), interpolation=cv2.INTER_AREA)
                J.append(np.frombuffer(cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 80])[1].tobytes(), np.uint8))
                for rank, j in enumerate(order):
                    b = balls[int(j)]
                    r = float(ball_learn.ball_radius(cam, cfg, b))
                    half = int(max(8, 2.5 * r))
                    x0, y0 = int(b.u) - half, int(b.v) - half
                    pad = cv2.copyMakeBorder(img, half, half, half, half, cv2.BORDER_REFLECT)
                    crop = pad[y0 + half:y0 + 3 * half, x0 + half:x0 + 3 * half]
                    X.append(cv2.resize(crop, (size, size), interpolation=cv2.INTER_AREA if 2 * half > size else cv2.INTER_CUBIC))
                    M.append([fr, b.u, b.v, r, float(sc[int(j)]), rank, len(J) - 1])
            jp = np.empty(len(J), dtype=object)
            jp[:] = J
            np.savez_compressed(out_dir / f"ballons_job{job_id}.npz", X=np.array(X, np.uint8).reshape(-1, size, size, 3),
                                meta=np.array(M, np.float32).reshape(-1, 7), jpg=jp, frames=np.array(frames))
            st.update(etat="fini", vignettes=len(X), images=len(J))
        except Exception as exc:  # noqa: BLE001
            st.update(etat="erreur", message=str(exc)[:400])

    threading.Thread(target=run, daemon=True, name="t3d-export-ballons").start()
    return st


@router.get("/tracking-3d/jobs/{job_id}/exporter-ballons")
def export_ball_state(job_id: int, request: Request, db: Session = Depends(get_db)):
    _job(db, _user(request, db), job_id)
    return _NUMEXP.get(("ballons", job_id), {"etat": "aucun"})


@router.post("/tracking-3d/jobs/{job_id}/politique-identites")
async def identity_policy(job_id: int, request: Request, db: Session = Depends(get_db)):
    """R96 : politique de numérotation propre à ce quart-temps (ex. {"no_link_p": 0.9}) ; {} = politique générale.
    Prise en compte à la prochaine relecture (« rejouer-ballon »)."""
    job = _job(db, _user(request, db), job_id)
    body = await request.json()
    f = _dir(job) / "politique_identites.json"
    if body:
        f.write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")
    elif f.exists():
        f.unlink()
    return {"politique": body}


@router.post("/tracking-3d/jobs/{job_id}/essai-lecteur")
def reader_trial(job_id: int, request: Request, lecteur: str = "lecteur_numeros_v12.npz", db: Session = Depends(get_db)):
    """R113 : essai sûr d'un lecteur de numéros sur ce quart-temps (mesure avant / après sur les bonnets lus à l'œil,
    relecture, puis garde ou retour à l'état d'avant). Long : relit les bonnets dans la vidéo (~6 min)."""
    import traceback
    from tracking3d import essai_lecteur
    from tracking3d.pipeline import replay_ball
    job = _job(db, _user(request, db), job_id)
    ref = Path(__file__).resolve().parent / "tracking3d" / "data" / "reperes_bonnets_21dec.json"
    anchors = json.loads(ref.read_text(encoding="utf-8")).get(str(job_id)) if ref.exists() else None
    if not anchors:
        raise HTTPException(status_code=404, detail="aucun repère lu à l'œil pour ce quart-temps")
    res = _dir(job) / "resultats"

    def replay(reread):
        replay_ball(res, log=lambda *a: None, numbers=None, effectif=True, reread=bool(reread))
    try:
        return essai_lecteur.try_reader(_dir(job), Path(lecteur).name, anchors, replay)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=traceback.format_exc()[-1500:]) from exc


@router.get("/tracking-3d/jobs/{job_id}/diag-echantillon")
def identity_sample(job_id: int, request: Request, n: int = 48, graine: int = 1, rmin: float = 14.0,
                    db: Session = Depends(get_db)):
    """R92 (diagnostic) : bonnets tirés au hasard dans tout le quart-temps (toutes pistes, répondues ou non), pour
    les relire à la main et mesurer la justesse réelle des numéros affichés (route diag-identites)."""
    import pickle
    import numpy as np
    job = _job(db, _user(request, db), job_id)
    c = pickle.loads((_dir(job) / "resultats" / "etape_ballon.pkl").read_bytes())
    rng = np.random.default_rng(graine)
    pool = []
    for pid, p in c["players"].items():
        px = p.get("pix")
        if px is None or np.asarray(px).shape[1] < 3:
            continue
        px = np.asarray(px, float)
        for k in np.where(np.isfinite(px[:, 0]) & (px[:, 2] >= rmin))[0]:
            pool.append((int(k), float(px[k, 0]), float(px[k, 1]), float(px[k, 2])))
    if not pool:
        return []
    pick = rng.choice(len(pool), size=min(n, len(pool)), replace=False)
    return [[c["f_start"] + pool[i][0] * c["stride"], pool[i][1], pool[i][2], pool[i][3]] for i in sorted(pick)]


@router.post("/tracking-3d/jobs/{job_id}/diag-identites")
async def identity_diag(job_id: int, request: Request, db: Session = Depends(get_db)):
    """R92 (diagnostic) : justesse des numéros affichés. Corps : {"ancres": [[image, u, v, r, numéro attendu], ...]}
    (bonnets relus à la main). Chaque ancre est rattachée à la piste de l'étape qui passe à cet endroit de l'image,
    puis à la joueuse des trajectoires actuelles la plus proche dans le bassin à cet instant : renvoie son étiquette."""
    import csv as _csv
    import pickle
    import numpy as np
    from tracking3d.identity import _interp_pix
    job = _job(db, _user(request, db), job_id)
    d = _dir(job) / "resultats"
    body = await request.json()
    fp = d / "pix_joueuses.npz"
    if fp.exists():   # joueuses finales de la dernière relecture : rattachement direct, sans passer par le bassin
        z = np.load(fp)
        Xf = np.stack([_interp_pix(np.asarray(px, float)[:, :2]) for px in z["pix"]])
        labs, fs, st = [str(v) for v in z["labels"]], int(z["f_start"]), int(z["stride"])
        res_ = []
        for fr, u, v, r, lab in body.get("ancres") or []:
            k = int(round((float(fr) - fs) / st))
            if not 0 <= k < Xf.shape[1]:
                res_.append(None)
                continue
            dd = np.hypot(Xf[:, k, 0] - float(u), Xf[:, k, 1] - float(v))
            if not np.isfinite(dd).any() or np.nanmin(dd) > max(20.0, 1.5 * float(r)):
                res_.append({"attendu": lab, "affiche": None, "raison": "pas de piste"})
                continue
            res_.append({"attendu": lab, "affiche": labs[int(np.nanargmin(dd))], "d_px": round(float(np.nanmin(dd)), 1)})
        if body.get("enregistrer"):   # mesure gardée pour le rapport complet (colonne « Justesse »)
            num = [o for o in res_ if o and o.get("affiche") and any(ch.isdigit() for ch in o["affiche"]) and "?" not in o["affiche"]]

            def _same(o):
                # même numéro ET même équipe : attendu « A11 » / « B11 » (équipe A / B) ; affiché « B11 » (blanc =
                # équipe A), « N11 » (noir = équipe B), « GB1 » / « GN1 » (gardiennes)
                a, f = o["attendu"], o["affiche"].lstrip("G")
                same_num = "".join(ch for ch in a if ch.isdigit()) == "".join(ch for ch in f if ch.isdigit())
                same_team = {"A": "B", "B": "N"}.get(a[:1]) == f[:1]
                return same_num and same_team
            ok = sum(_same(o) for o in num)
            (d / f"diag_identites_{body.get('enregistrer')}.json").write_text(json.dumps(
                {"bonnets": len(res_), "numerotes": len(num), "justes": ok, "quand": time.strftime("%Y-%m-%d %H:%M")},
                ensure_ascii=False), encoding="utf-8")
        return res_
    c = pickle.loads((d / "etape_ballon.pkl").read_bytes())
    players, f_start, stride = c["players"], c["f_start"], c["stride"]
    ids = [pid for pid, p in players.items() if p.get("pix") is not None]
    X = np.stack([_interp_pix(np.asarray(players[i]["pix"], float)[:, :2]) for i in ids])
    want = {}
    out = []
    for fr, u, v, r, lab in body.get("ancres") or []:
        k = int(round((float(fr) - f_start) / stride))
        if not 0 <= k < X.shape[1]:
            out.append(None)
            continue
        dd = np.hypot(X[:, k, 0] - float(u), X[:, k, 1] - float(v))
        if not np.isfinite(dd).any() or np.nanmin(dd) > max(20.0, 1.5 * float(r)):
            out.append({"attendu": lab, "affiche": None, "raison": "pas de piste"})
            continue
        j = ids[int(np.nanargmin(dd))]
        tr = np.asarray(players[j]["traj"], float)
        kk = next((k + o for o in (0, 1, -1, 2, -2, 3, -3) if 0 <= k + o < len(tr) and np.isfinite(tr[k + o, 0])), None)
        if kk is None:
            out.append({"attendu": lab, "affiche": None, "raison": "pas de position"})
            continue
        want.setdefault(f_start + k * stride, []).append((len(out), float(tr[kk, 0]), float(tr[kk, 1]), lab, str(j)))
        out.append({"attendu": lab, "affiche": None, "raison": "pas de joueuse proche"})
    with open(d / "trajectoires.csv", encoding="utf-8", newline="") as fh:
        rows = {}
        for r_ in _csv.DictReader(fh):
            f_ = int(float(r_["frame"]))
            if f_ in want:
                rows.setdefault(f_, []).append(r_)
    for f_, lst in want.items():
        for i, x, y, lab, pid in lst:
            same = [r_ for r_ in rows.get(f_, []) if str(r_.get("id")) == pid]
            if same:          # même piste (identifiant conservé par la relecture)
                out[i] = {"attendu": lab, "affiche": same[0]["joueuse"], "equipe": same[0]["equipe"], "d_m": 0.0, "piste": pid}
                continue
            cand = [(np.hypot(float(r_["x_m"]) - x, float(r_["y_m"]) - y), r_) for r_ in rows.get(f_, [])]
            if cand:
                dist, best = min(cand, key=lambda t: t[0])
                if dist <= 1.5:
                    out[i] = {"attendu": lab, "affiche": best["joueuse"], "equipe": best["equipe"], "d_m": round(dist, 2)}
    return out


@router.post("/tracking-3d/jobs/{job_id}/copier-etape")
def copy_stage(job_id: int, request: Request, db: Session = Depends(get_db)):
    """R52 (diagnostic) : copie l'étape « ballon » de l'analyse (etape_ballon.pkl), le calage caméra et les
    réglages dans _donnees/ pour rejouer la reconstruction du ballon hors du PC."""
    import shutil
    job = _job(db, _user(request, db), job_id)
    d = _dir(job)
    out = Path(__file__).resolve().parent / "_donnees" / f"etape_job{job_id}"
    out.mkdir(parents=True, exist_ok=True)
    copied = []
    for src in (d / "resultats" / "etape_ballon.pkl", d / "camera_track.json", d / "resultats" / "evenements.csv",
                d / "resultats" / "resume.json", d / "resultats" / "effectif.json",
                d / "actions_avis.jsonl", d / "joueuses_avis.jsonl", d / "numeros_avis.jsonl",
                d / "ballon_avis.jsonl", d / "test_complet.jsonl"):
        if src.exists():
            shutil.copyfile(src, out / src.name)
            copied.append([src.name, src.stat().st_size])
    (out / "params.json").write_text(job.params_json or "{}", encoding="utf-8")
    return {"dossier": str(out), "fichiers": copied}


@router.get("/tracking-3d/jobs/{job_id}/exporter-numeros")
def export_number_state(job_id: int, request: Request, db: Session = Depends(get_db)):
    _job(db, _user(request, db), job_id)
    return {k: v for k, v in _NUMEXP.get(job_id, {"etat": "aucun"}).items() if k != "meta"}


@router.get("/tracking-3d/jobs/{job_id}/test-reponses")
def full_test_rows(job_id: int, request: Request, db: Session = Depends(get_db)):
    """R51 : réponses brutes de la page de test (pour les analyser)."""
    job = _job(db, _user(request, db), job_id)
    f = _dir(job) / "test_complet.jsonl"
    rows = []
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            try:
                rows.append(json.loads(line))
            except ValueError:
                pass
    return {"reponses": rows, "bilan": _full_test_score(_dir(job))}


@router.get("/tracking-3d/jobs/{job_id}/mesure-numeros")
def measure_numbers(job_id: int, request: Request, db: Session = Depends(get_db)):
    """R51 : % de numéros justes, mesuré sur les vignettes lues par Claude (tracking3d/data/numeros_etiquettes_*.json) :
    à chaque instant où une joueuse au numéro lisible est vue, la joueuse suivie à cet endroit porte-t-elle ce
    numéro (et la bonne équipe) ? Donne aussi le détail par numéro et l'avis du lecteur sur chaque piste."""
    import pickle
    import numpy as np
    job = _job(db, _user(request, db), job_id)
    d = _dir(job)
    pk = d / "resultats" / "etape_ballon.pkl"
    lab = Path(__file__).resolve().parent / "tracking3d" / "data" / "numeros_etiquettes_q2.json"
    if not pk.exists() or not lab.exists():
        raise HTTPException(status_code=404, detail="analyse ou étiquettes absentes")
    c = pickle.loads(pk.read_bytes())
    f0, st = c["f_start"], c["stride"]
    eff = {}
    ef = d / "resultats" / "effectif.json"
    if ef.exists():
        try:
            for p in json.loads(ef.read_text(encoding="utf-8")).get("joueuses", []):
                for tid in p.get("track_ids", []) or []:
                    eff[int(tid)] = p
        except Exception:  # noqa: BLE001
            eff = {}
    rows = json.loads(lab.read_text(encoding="utf-8"))["vignettes"]
    tot = ok = bad = none = team_bad = nobody = 0
    per = {}
    for r in rows:
        if not r.get("lu") or r["lu"][0] not in "AB":
            continue
        k = int(round((r["frame"] - f0) / st))
        best = None
        for pid, p in c["players"].items():
            P = p.get("pix")
            if P is None:
                continue
            P = np.asarray(P, float)
            # instant analysé le plus proche (analyse à 5 i/s : l'image étiquetée peut tomber entre deux)
            for kk in (k, k - 1, k + 1):
                if 0 <= kk < len(P) and np.isfinite(P[kk, 0]):
                    dist = float(np.hypot(P[kk, 0] - r["u"], P[kk, 1] - r["v"]))
                    if dist < 1.5 * max(r["r"], 8.0) and (best is None or dist < best[0]):
                        best = (dist, pid, p)
        tot += 1
        want_team, want = r["lu"][0], int(r["lu"][1:])
        key = r["lu"]
        per.setdefault(key, [0, 0])
        per[key][1] += 1
        if best is None:
            none += 1
            nobody += 1
            continue
        p = best[2]
        num = p.get("number")
        cls = p.get("cls")
        if num is None:
            none += 1
        elif int(num) == want and (cls == want_team or cls == "GK"):
            ok += 1
            per[key][0] += 1
        else:
            bad += 1
            team_bad += cls not in (want_team, "GK")
    mm = {}
    mi = d / "resultats" / "meilleurs_moments" / "index.json"
    if mi.exists():
        idx = json.loads(mi.read_text(encoding="utf-8"))
        mm = {"pistes_avec_moments": len(idx), "pistes_numerotees": sum(1 for x in idx if x.get("numero") is not None),
              "marges": [x.get("marge") for x in sorted(idx, key=lambda x: -(x.get("marge") or 0))[:30]],
              "lus_exemples": [[x.get("equipe"), x.get("numero"), x.get("lus")] for x in idx[:25]]}
    nplayers = len(c["players"])
    numbered = sum(1 for p in c["players"].values() if p.get("number") is not None)
    return {"instants_lisibles": tot, "aucune_joueuse_suivie_a_cet_endroit": nobody, "joueuses": nplayers,
            "joueuses_numerotees": numbered, "meilleurs_moments": mm,
            "numero_juste_pct": round(100 * ok / max(1, tot), 1),
            "numero_faux_pct": round(100 * bad / max(1, tot), 1), "sans_numero_pct": round(100 * none / max(1, tot), 1),
            "precision_quand_numero_pct": round(100 * ok / max(1, ok + bad), 1), "equipe_fausse": team_bad,
            "par_numero": {k: f"{a}/{b}" for k, (a, b) in sorted(per.items())}}


def _events_rows(d):
    import csv as _csv
    f = d / "resultats" / "evenements.csv"
    if not f.exists():
        return []
    with open(f, encoding="utf-8-sig") as fh:
        return list(_csv.DictReader(fh, delimiter=";"))


@router.get("/tracking-3d/jobs/{job_id}/action-clip")
def action_clip(job_id: int, request: Request, i: int = -1, k0: int = -1, k1: int = -1, n_img: int = 36,
                filtre: str = "", db: Session = Depends(get_db)):
    """R52 : courte séquence d'images autour d'une action candidate (passe, tir, perte…) pour la valider.
    i = -1 : la prochaine action pas encore jugée."""
    import base64
    import pickle
    import cv2
    import numpy as np
    job = _job(db, _user(request, db), job_id)
    d = _dir(job)
    rows = _events_rows(d)
    if k0 >= 0 and k1 >= k0:
        rows = [{"type": "segment", "frame_debut": k0, "frame_fin": k1, "t_debut_s": 0}]
        i = 0
    if not rows:
        raise HTTPException(status_code=404, detail="aucune action (analyse à faire)")
    # R53 : une action déjà jugée est reconnue par son instant (la liste change à chaque recalcul)
    judged = [int(a["frame_debut"]) for a in _jsonl(d / "actions_avis.jsonl") if a.get("frame_debut") not in (None, "")]
    done = {k for k, r in enumerate(rows) if any(abs(int(r.get("frame_debut") or -99) - f) <= 3 for f in judged)} \
        if k0 < 0 else set()
    if i < 0:
        # tirs d'abord (les plus importants), puis le reste, dans l'ordre du temps
        order = sorted(range(len(rows)), key=lambda k: (rows[k].get("type") != "tir", float(rows[k].get("t_debut_s") or 0)))
        if filtre:                     # R58 : juger un type d'action en priorité (contres, contre-fautes…)
            def _hit(r):
                for w in filtre.lower().split(","):
                    w = w.strip()
                    if ":" in w:           # R81 : « tir:arrêt » = exactement ce type et cette issue
                        t_, is_ = w.split(":", 1)
                        if str(r.get("type") or "").lower() == t_ and str(r.get("issue") or "").lower() == is_:
                            return True
                    elif w and w in " ".join(str(r.get(c) or "") for c in ("type", "issue", "source")).lower():
                        return True
                return False
            order = [k for k in order if _hit(rows[k])]
        i = next((k for k in order if k not in done), -1)
        if i < 0:
            return {"fini": True, "bilan": _actions_score(d)}
        if filtre:
            sel_total, sel_done = len(order), sum(1 for k in order if k in done)
    e = rows[i]
    c = pickle.loads((d / "resultats" / "etape_ballon.pkl").read_bytes())
    f0, st, fs = c["f_start"], c["stride"], c["fps_src"]
    a, b = int(f0 + int(e["frame_debut"]) * st), int(f0 + int(e["frame_fin"]) * st)
    # R53 : 3 s de contexte avant et après (demande de l'utilisatrice), 30 images
    # R54 : ne pas couper en pleine action : la séquence couvre toute la phase de jeu (actions enchaînées
    # du même numéro de séquence), plus 3 s avant et 4 s après ; 36 images au plus
    seq = e.get("sequence") if k0 < 0 else None
    if seq not in (None, ""):
        ends = [int(r.get("frame_fin") or 0) for r in rows if r.get("sequence") == seq]
        if ends:
            b = max(b, int(f0 + max(ends) * st))
    if k0 >= 0:                                  # fenêtre exacte demandée (situations de référence)
        a0, b1 = a, b
        frames = np.linspace(a0, b1, max(6, min(int(n_img), 72))).astype(int)
    else:
        # R66 (avis) : voir l'action qui mène au sifflet, le geste de l'arbitre et la reprise du jeu :
        # 6 s avant, 8 s après, 48 images
        b = min(b, a + int(20 * fs))
        a0, b1 = max(0, a - int(6.0 * fs)), b + int(8.0 * fs)
        frames = np.linspace(a0, b1, 48).astype(int)
    from tracking3d.video import open_video
    cap = open_video(_video_path(job))
    imgs = []
    cap.set(cv2.CAP_PROP_POS_FRAMES, int(frames[0]))
    pos = int(frames[0])
    for fr in frames:
        while pos < fr:
            cap.grab()
            pos += 1
        ok, img = cap.read()
        pos += 1
        if not ok:
            break
        small = cv2.resize(img, (720, int(img.shape[0] * 720 / img.shape[1])), interpolation=cv2.INTER_AREA)
        if a <= fr <= b:
            cv2.rectangle(small, (0, 0), (small.shape[1] - 1, small.shape[0] - 1), (0, 200, 255), 4)
        imgs.append(base64.b64encode(cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 80])[1].tobytes()).decode())
    cap.release()
    fl = {"rang_filtre": sel_done + 1, "total_filtre": sel_total} if (filtre and k0 < 0 and i >= 0 and "sel_total" in locals()) else {}
    return {**fl, "i": i, "total": len(rows), "jugees": len(done), "action": e, "images": imgs,
            "frames_analyse": [round((int(fr) - f0) / st) for fr in frames[:len(imgs)]],
            "t_video_s": [round(int(fr) / fs, 1) for fr in frames[:len(imgs)]],
            "equipes": {"A": job.team_a_name, "B": job.team_b_name}, "bilan": _actions_score(d)}


def _jsonl(f):
    out = []
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
    return out


def _actions_score(d):
    """% d'actions justes par type proposé, et issue des tirs juste, d'après les avis enregistrés."""
    by = {}
    for a in _jsonl(d / "actions_avis.jsonl"):
        t = a.get("type_propose") or "?"
        x = by.setdefault(t, {"jugees": 0, "justes": 0, "issue_juste": 0, "issue_jugee": 0})
        x["jugees"] += 1
        x["justes"] += a.get("type_reel") == t
        if t == "tir" and a.get("issue_reelle"):
            x["issue_jugee"] += 1
            x["issue_juste"] += a.get("issue_reelle") == a.get("issue_proposee")
    reels = {}
    for a in _jsonl(d / "actions_avis.jsonl"):
        reels[a.get("type_reel") or "?"] = reels.get(a.get("type_reel") or "?", 0) + 1
    for x in by.values():
        x["justes_pct"] = round(100 * x["justes"] / max(1, x["jugees"]))
        if x["issue_jugee"]:
            x["issue_juste_pct"] = round(100 * x["issue_juste"] / x["issue_jugee"])
    by["_reel"] = reels
    tj = [a for a in _jsonl(d / "actions_avis.jsonl") if a.get("equipe_reelle") in ("A", "B")]
    if tj:
        by["_equipe"] = {"jugees": len(tj), "justes": sum(a.get("equipe_proposee") == a["equipe_reelle"] for a in tj)}
        by["_equipe"]["justes_pct"] = round(100 * by["_equipe"]["justes"] / len(tj))
    return by


@router.post("/tracking-3d/jobs/{job_id}/action-avis")
async def action_answer(job_id: int, request: Request, db: Session = Depends(get_db)):
    import time as _time
    job = _job(db, _user(request, db), job_id)
    b = await request.json()
    rows = _events_rows(_dir(job))
    i = int(b["i"])
    e = rows[i] if 0 <= i < len(rows) else {}
    row = {"i": i, "quand": _time.strftime("%Y-%m-%d %H:%M:%S"), "frame_debut": e.get("frame_debut"),
           "type_propose": e.get("type"), "issue_proposee": e.get("issue") or None,
           "type_reel": b.get("type_reel"), "issue_reelle": b.get("issue_reelle"), "note": b.get("note"),
           "equipe_proposee": e.get("equipe") or None, "equipe_reelle": b.get("equipe_reelle"),
           "enchainement": e.get("enchainement") or None,
           # R81 : joueuse (gardienne qui arrête, auteure de l'action) proposée et réelle
           "joueuse_proposee": e.get("arret_par") or e.get("de") or None, "joueuse_reelle": b.get("joueuse_reelle")}
    with open(_dir(job) / "actions_avis.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    return _actions_score(_dir(job))


@router.get("/tracking-3d/jobs/{job_id}/diag-audio")
def audio_diag(job_id: int, request: Request, db: Session = Depends(get_db)):
    """R56 (diagnostic) : outils disponibles pour lire la piste son de la vidéo."""
    import importlib.util
    import shutil
    import subprocess
    job = _job(db, _user(request, db), job_id)
    out = {"ffmpeg_path": shutil.which("ffmpeg"), "ffprobe_path": shutil.which("ffprobe")}
    for mod in ("imageio_ffmpeg", "av", "soundfile", "scipy", "moviepy", "librosa", "pydub"):
        out[mod] = importlib.util.find_spec(mod) is not None
    exe = out["ffmpeg_path"]
    if not exe and out["imageio_ffmpeg"]:
        try:
            import imageio_ffmpeg
            exe = imageio_ffmpeg.get_ffmpeg_exe()
            out["ffmpeg_imageio"] = exe
        except Exception as exc:  # noqa: BLE001
            out["ffmpeg_imageio_err"] = str(exc)[:200]
    vp = _video_path(job)
    out["video"] = str(vp) if vp else None
    if exe and vp:
        try:
            r = subprocess.run([exe, "-hide_banner", "-i", str(vp)], capture_output=True, text=True, timeout=30)
            out["streams"] = [l.strip() for l in (r.stderr or "").splitlines() if "Stream" in l or "Duration" in l][:6]
        except Exception as exc:  # noqa: BLE001
            out["probe_err"] = str(exc)[:200]
    return out


@router.post("/tracking-3d/jobs/{job_id}/exporter-son")
def export_audio(job_id: int, request: Request, sr: int = 16000, db: Session = Depends(get_db)):
    """R56 (diagnostic) : piste son en mono 16 kHz (wav) dans _donnees/, pour étudier les coups de sifflet."""
    from tracking3d.audio import extract_audio
    job = _job(db, _user(request, db), job_id)
    out = Path(__file__).resolve().parent / "_donnees" / f"son_job{job_id}.wav"
    out.parent.mkdir(parents=True, exist_ok=True)
    n = extract_audio(_video_path(job), out, sr=sr)
    return {"fichier": str(out), "echantillons": n, "octets": out.stat().st_size}


@router.post("/tracking-3d/jobs/{job_id}/ballon-fin")
def refine_ball_route(job_id: int, request: Request, t: str = "", demi: float = 2.0, pas: int = 1,
                      db: Session = Depends(get_db)):
    """R67 (essai) : ballon relu à pleine cadence autour des instants t (s de vidéo, séparés par des virgules),
    ± demi secondes. Renvoie, par fenêtre, la part d'images où le ballon est vu à 60 i/s et à 15 i/s, et le
    trajet du ballon (x, y) sur le bassin."""
    import pickle
    import numpy as np
    from tracking3d import ball_learn
    from tracking3d.refine_ball import scan, ground_track
    job = _job(db, _user(request, db), job_id)
    if job.id in _ACTIVE:
        raise HTTPException(status_code=409, detail="Une analyse est en cours sur cette vidéo.")
    d = _dir(job)
    params = json.loads(job.params_json or "{}")
    ts = [float(x) for x in t.split(",") if x.strip()]
    wins = [(max(0.0, x - demi), x + demi) for x in ts]
    sp = ball_learn.choose_model(d, params.get("ball_color", "jaune"))
    dets, fps_v = scan(d, _video_path(job), wins, step=max(1, int(pas)), sorter_path=sp)
    c = pickle.loads((d / "resultats" / "etape_ballon.pkl").read_bytes())
    xy = ground_track(dets, fps_v, max(1, int(pas)), c["cfg"], c["vcam"],
                      start_min=0.8 if len(c["cfg"].ball.ranges) >= 2 else None)
    bxy = np.load(d / "resultats" / "ballon_sol.npy")
    fps_a, start_s = c["fps"], c["start_s"]
    from tracking3d.pipeline import _auto_sides
    _auto_sides(c["players"], c["cfg"])          # sens du jeu et gardiennes comme dans l'analyse
    out = []
    for (a, b), x in zip(wins, ts):
        fr = [f for f in sorted(xy) if a * fps_v <= f <= b * fps_v]
        seen = [bool(np.isfinite(xy[f][0])) for f in fr]
        ka, kb = int((a - start_s) * fps_a), int((b - start_s) * fps_a)
        seg = bxy[max(0, ka):max(0, kb)]
        from tracking3d.refine_ball import classify_window
        tr_ = [[f / fps_v, float(xy[f][0]), float(xy[f][1])] for f in fr if np.isfinite(xy[f][0])]
        from tracking3d.refine_ball import read_action
        out.append({"t": x, "lecture": read_action(tr_, c["players"], c["cfg"], fps_a, start_s, fps=fps_v / max(1, int(pas))),
                    "vu_60": round(100 * float(np.mean(seen)), 1) if seen else None,
                    "vu_15": round(100 * float(np.isfinite(seg[:, 0]).mean()), 1) if len(seg) else None,
                    "trajet": [[round(f / fps_v, 3), round(float(xy[f][0]), 2), round(float(xy[f][1]), 2)]
                               for f in fr if np.isfinite(xy[f][0])]})
    return {"fps_video": fps_v, "fenetres": out}


@router.get("/tracking-3d/jobs/{job_id}/reference")
def official_events(job_id: int, request: Request, periode: int = 1, db: Session = Depends(get_db)):
    """R56 : événements de la feuille de match officielle (FFN) pour cette période, placés dans la vidéo.
    Le chrono officiel ne tourne que pendant le jeu : on le cale sur les coups de sifflet (piste son) — début de
    période, sifflet de REPRISE après chaque but (le chrono repart au temps du but), sirène de fin — et sur le
    ballon (moment du but = dernier passage devant une cage avant la reprise). Les points donnés par
    l'utilisatrice (« c'est ici ») remplacent l'estimation de l'événement concerné."""
    import pickle
    import numpy as np
    from tracking3d.audio import extract_audio, read_wav, whistles
    from tracking3d.reference import load_reference, align_period
    job = _job(db, _user(request, db), job_id)
    d = _dir(job)
    f = d / "resultats" / "ballon_sol.npy"
    if not f.exists():
        raise HTTPException(status_code=409, detail="recalculer le ballon (rejouer-ballon) d'abord")
    sf = d / "resultats" / "sifflets.json"
    if not sf.exists():
        wav = d / "resultats" / "son.wav"
        if not wav.exists():
            extract_audio(_video_path(job), wav, sr=16000)
        x, sr = read_wav(wav)
        W, horn = whistles(x, sr)
        sf.write_text(json.dumps({"sifflets_s": W, "sirene_s": horn}), encoding="utf-8")
    sw = json.loads(sf.read_text(encoding="utf-8"))
    bxy = np.load(f).astype(float)
    c = pickle.loads((d / "resultats" / "etape_ballon.pkl").read_bytes())
    cfg, fps = c["cfg"], c["fps"]
    ref = load_reference()
    evs = [e for e in ref["evenements"] if e["periode"] == periode]
    placed, info = align_period(evs, sw["sifflets_s"], sw.get("sirene_s"), bxy, c["players"], cfg, fps)
    anchors = {}
    for a in _jsonl(d / "reference_ancrages.jsonl"):
        if a.get("periode") == periode and a.get("frame") is not None:
            anchors[a["temps_jeu_s"]] = int(a["frame"])
    effectifs = ref.get("effectifs") or {}
    out = []
    for e, p in zip(evs, placed):
        a = anchors.get(e["temps_jeu_s"])
        out.append({**e, **p, "t_video_s": round(a / fps, 1) if a is not None else p["t_video_s"],
                    "ancre": a is not None, "equipe_nom": {"A": job.team_a_name, "B": job.team_b_name}.get(e["equipe"])})
    return {"periode": periode, "fps": fps, "debut_periode_s": info["debut_s"], "fin_periode_s": info["fin_s"],
            "nb_sifflets": info["nb_sifflets"], "evenements": out, "nb_ancrages": len(anchors),
            "effectifs": effectifs}


@router.post("/tracking-3d/jobs/{job_id}/reference-ancrage")
async def official_anchor(job_id: int, request: Request, db: Session = Depends(get_db)):
    import time as _time
    job = _job(db, _user(request, db), job_id)
    b = await request.json()
    row = {"periode": int(b["periode"]), "temps_jeu_s": float(b["temps_jeu_s"]), "type": b.get("type"),
           "frame": (int(b["frame"]) if b.get("frame") is not None else None), "statut": b.get("statut", "ici"),
           "quand": _time.strftime("%Y-%m-%d %H:%M:%S")}
    with open(_dir(job) / "reference_ancrages.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    return {"ok": True}


_BUTS_HTML = """<!doctype html><html lang="fr"><head><meta charset="utf-8"><title>Situations de but (feuille officielle)</title>
<style>body{font-family:system-ui,sans-serif;margin:16px;background:#f4f7fa;color:#14212e;max-width:1100px}
button{font-size:15px;margin:3px;padding:7px 12px;border-radius:6px;border:1px solid #9ab;background:#fff;cursor:pointer}
button.on{background:#0a6ebd;color:#fff}.ev{padding:6px 8px;border-radius:6px;cursor:pointer;margin:2px 0}.ev:hover{background:#e3edf5}
.ev.cur{background:#0a6ebd;color:#fff}.ok{color:#1a8a4a;font-weight:600}#strip{display:grid;grid-template-columns:repeat(6,1fr);gap:3px}
#strip img{width:100%;border-radius:4px;cursor:pointer;border:3px solid transparent}#strip img.sel{border-color:#e63946}
#big{width:100%;border-radius:6px}.muted{color:#5b6b7a}.grid{display:grid;grid-template-columns:300px 1fr;gap:16px}</style></head><body>
<h2>Situations de but et d'exclusion — feuille de match officielle</h2>
<p class="muted">Le chrono officiel ne tourne que pendant le jeu : le moment dans la vidéo est <b>calé automatiquement</b>. Le placement vient des coups de sifflet (son de la vidéo) et du ballon. Regarde la séquence (12 s avant, 8 s après),
clique sur l'image où le ballon entre dans la cage (ou où l'arbitre signale l'exclusion), puis « C'est ici ». Chaque point donné recale tous les autres événements.</p>
<div class="grid"><div id="list">Chargement…</div>
<div><div id="info" style="font-weight:600"></div><img id="big"><div id="tv" class="muted"></div>
<div><button onclick="play()">▶ Lecture</button><button onclick="ici()" style="background:#1a8a4a;color:#fff">C'est ici</button>
<button onclick="invisible()">Pas visible dans la vidéo</button><button onclick="shift(-25)">◀ 25 s plus tôt</button><button onclick="shift(25)">25 s plus tard ▶</button></div>
<div id="strip"></div></div></div>
<script>
const JOB=__JOB__,PER=__PER__;let R=null,cur=null,C=null,sel=null,timer=null,off=0;
async function loadRef(){R=await (await fetch(`/tracking-3d/jobs/${JOB}/reference?periode=${PER}`)).json();
const L=document.getElementById('list');L.innerHTML=`<div class=muted>Période ${PER} · vidéo ${R.debut_periode_s}–${R.fin_periode_s} s · ${R.nb_sifflets} coups de sifflet entendus · ${R.nb_ancrages} point(s) corrigé(s)</div>`;
R.evenements.forEach((e,k)=>{const d=document.createElement('div');d.className='ev'+(cur===k?' cur':'');
d.innerHTML=`${e.chrono_restant} · <b>${e.type}</b> · ${e.equipe_nom||e.equipe} ${e.numero?'n°'+e.numero:''} ${e.nom} <span class=muted>(${e.t_video_s}s${e.reprise_s?' · reprise '+e.reprise_s+'s':''})</span> ${e.ancre?'<span class=ok>✓</span>':''}`;
d.onclick=()=>{cur=k;off=0;show();};L.appendChild(d);});}
async function show(){clearInterval(timer);[...document.querySelectorAll('.ev')].forEach((x,k)=>x.classList.toggle('cur',k===cur));
const e=R.evenements[cur];const t=e.t_video_s+off;const k0=Math.max(0,Math.round((t-12)*R.fps)),k1=Math.round((t+8)*R.fps);
document.getElementById('info').textContent=`${e.chrono_restant} — ${e.type} ${e.equipe_nom||''} n°${e.numero||'-'} ${e.nom} · estimé à ${t.toFixed(1)} s de vidéo`;
document.getElementById('strip').innerHTML='Chargement des images…';
C=await (await fetch(`/tracking-3d/jobs/${JOB}/action-clip?k0=${k0}&k1=${k1}&n_img=60`)).json();sel=null;
const S=document.getElementById('strip');S.innerHTML='';C.images.forEach((b,i)=>{const im=new Image();im.src='data:image/jpeg;base64,'+b;im.title=C.t_video_s[i]+' s';
im.onclick=()=>{sel=i;clearInterval(timer);big(i);[...S.children].forEach((x,j)=>x.classList.toggle('sel',j===i));};S.appendChild(im);});big(0);}
function big(i){document.getElementById('big').src='data:image/jpeg;base64,'+C.images[i];document.getElementById('tv').textContent='image '+(i+1)+'/'+C.images.length+' · '+C.t_video_s[i]+' s de vidéo';}
function play(){clearInterval(timer);let i=0;timer=setInterval(()=>{big(i%C.images.length);i++;},250);}
function shift(d){off+=d;show();}
async function post(body){await fetch(`/tracking-3d/jobs/${JOB}/reference-ancrage`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});}
async function ici(){if(sel===null){alert('Clique d abord sur l image du but');return;}const e=R.evenements[cur];
await post({periode:PER,temps_jeu_s:e.temps_jeu_s,type:e.type,frame:C.frames_analyse[sel],statut:'ici'});await loadRef();if(cur+1<R.evenements.length){cur++;off=0;show();}}
async function invisible(){const e=R.evenements[cur];await post({periode:PER,temps_jeu_s:e.temps_jeu_s,type:e.type,frame:null,statut:'invisible'});if(cur+1<R.evenements.length){cur++;off=0;show();}}
loadRef().then(()=>{cur=R.evenements.findIndex(e=>e.type.startsWith('but'));if(cur<0)cur=0;show();});
</script></body></html>"""


@router.get("/tracking-3d/buts-verif", response_class=HTMLResponse)
def official_goals_page(request: Request, job: int, periode: int = 1, db: Session = Depends(get_db)):
    _job(db, _user(request, db), job)
    return HTMLResponse(_BUTS_HTML.replace("__JOB__", str(int(job))).replace("__PER__", str(int(periode))))


_ACTIONS_HTML = """<!doctype html><html lang="fr"><head><meta charset="utf-8"><title>Vérifier les actions</title>
<style>body{font-family:system-ui,sans-serif;margin:16px;background:#f4f7fa;color:#14212e}
img{max-width:100%;border-radius:6px}button{font-size:15px;margin:3px;padding:7px 12px;border-radius:6px;border:1px solid #9ab;background:#fff;cursor:pointer}
button.on{background:#0a6ebd;color:#fff}.row{margin:8px 0}#info{font-weight:600}#sc{color:#5b6b7a}</style></head><body>
<h2>Vérifier les actions détectées</h2>
<p>La séquence passe en boucle ; le cadre orange = pendant l'action. Indique ce qui s'est vraiment passé, puis « Valider ».
Coup de sifflet : « faute (coup franc) » ou « exclusion » (joueuse sortie 20 s).</p>
<div id="info">Chargement…</div><img id="im" onclick="togglePlay()" style="cursor:pointer" title="Cliquer pour mettre en pause"><div id="pos"></div>
<div class="row"><button onclick="step(-1)">◀ image</button><button onclick="togglePlay()">⏯ pause / lecture</button><button onclick="step(1)">image ▶</button> <span class="muted" id="ttc"></span></div>
<div class="row">Action réelle : <span id="types"></span></div>
<div class="row">Équipe qui a le ballon : <span id="teams"></span></div>
<div class="row">Issue du tir : <span id="issues"></span></div>
<div class="row" id="gkrow" style="display:none">Gardienne qui arrête : <span id="gks"></span></div>
<div class="row"><button onclick="send()" style="background:#1a8a4a;color:#fff">Valider (Entrée)</button>
<button onclick="load()">Passer</button></div><div id="sc"></div>
<script>
const JOB=__JOB__,FILTRE=__FILTRE__;let D=null,ti=0,timer=null,typ=null,iss=null,team=null,gk=null;
const TYPES=['passe','tir','perte/interception','contre-attaque','faute (coup franc)','contre-faute','balle coulée','corner','renvoi','hors-jeu 2 m','exclusion','penalty','rien (fausse action)'],ISS=['but','arrêt','hors cadre','contré','autre'];
function mk(id,list,cb){const s=document.getElementById(id);s.innerHTML='';list.forEach(v=>{const b=document.createElement('button');b.textContent=v;b.onclick=()=>{cb(v);[...s.children].forEach(x=>x.classList.toggle('on',x===b));};s.appendChild(b);});}
async function load(){clearInterval(timer);document.getElementById('info').textContent='Chargement…';
const r=await fetch('/tracking-3d/jobs/'+JOB+'/action-clip?filtre='+encodeURIComponent(FILTRE));D=await r.json();
if(D.fini){document.getElementById('info').textContent=FILTRE?'Toutes les actions de ce filtre sont jugées.':'Toutes les actions sont jugées.';score(D.bilan);return;}
const a=D.action;typ=a.type;iss=a.issue||null;
const EQ=D.equipes||{A:'A',B:'B'};team=a.equipe||null;
document.getElementById('info').textContent=`${D.total_filtre?('À vérifier '+D.rang_filtre+'/'+D.total_filtre):('Action '+(D.i+1)+'/'+D.total)} — proposé : ${a.type}${a.issue?' ('+a.issue+')':''} · ${a.equipe?EQ[a.equipe]:'équipe ?'}${a.enchainement?' · '+a.enchainement:''} · ${a.vitesse_kmh?a.vitesse_kmh+' km/h · ':''}${a.t_debut_s}s`;
const ts=document.getElementById('teams');ts.innerHTML='';[['A',EQ.A],['B',EQ.B],[null,'je ne sais pas']].forEach(([k,lab])=>{const b=document.createElement('button');b.textContent=lab;b.classList.toggle('on',k===team);b.onclick=()=>{team=k;[...ts.children].forEach(x=>x.classList.toggle('on',x===b));};ts.appendChild(b);});
mk('types',TYPES,v=>typ=v);mk('issues',ISS,v=>iss=v);
gk=null;const gr=document.getElementById('gkrow');const prop=a.arret_par||'';gr.style.display=(a.type==='tir'&&a.issue==='arrêt')?'':'none';
if(a.type==='tir'&&a.issue==='arrêt'){const lab=(prop?('proposée : '+prop.replace(/^G?[A-Z]/,'n°')):'aucune proposée');const opts=[[prop||null,lab+' — juste'],['1','n°1'],['13','n°13'],['?','je ne sais pas']];
const gs=document.getElementById('gks');gs.innerHTML='';opts.forEach(([k,l])=>{const b=document.createElement('button');b.textContent=l;b.onclick=()=>{gk=k;[...gs.children].forEach(x=>x.classList.toggle('on',x===b));};gs.appendChild(b);});}
[...document.getElementById('types').children].forEach(b=>b.classList.toggle('on',b.textContent===typ));
[...document.getElementById('issues').children].forEach(b=>b.classList.toggle('on',b.textContent===iss));
ti=0;startPlay();score(D.bilan);}
function show(){const k=((ti%D.images.length)+D.images.length)%D.images.length;document.getElementById('im').src='data:image/jpeg;base64,'+D.images[k];const tt=document.getElementById('ttc');if(tt&&D.t_video_s)tt.textContent=D.t_video_s[k]+' s de vidéo'+(D.action&&D.action.t_debut_s?' · action à '+D.action.t_debut_s+' s':'');}
function startPlay(){clearInterval(timer);timer=setInterval(()=>{show();ti++;},300);}
function togglePlay(){if(timer){clearInterval(timer);timer=null;}else startPlay();}
function step(d){clearInterval(timer);timer=null;ti+=d;show();}
function score(b){b=Object.assign({},b||{});const R=b._reel;delete b._reel;const QE=b._equipe;delete b._equipe;document.getElementById('sc').textContent=(R?'Réel : '+Object.entries(R).map(([k,v])=>k+' '+v).join(', ')+' · ':'')+Object.entries(b).map(([k,v])=>`${k} : ${v.justes_pct}% justes (${v.jugees})`+(v.issue_juste_pct!=null?`, issue juste ${v.issue_juste_pct}%`:'')).join(' · ')+(QE?` · équipe juste ${QE.justes_pct}% (${QE.jugees})`:'');}
async function send(){if(!D||D.fini)return;await fetch('/tracking-3d/jobs/'+JOB+'/action-avis',{method:'POST',headers:{'Content-Type':'application/json'},
body:JSON.stringify({i:D.i,type_reel:typ==='rien (fausse action)'?'rien':(typ==='faute (coup franc)'?'faute':typ),issue_reelle:typ==='tir'?iss:null,equipe_reelle:team,joueuse_reelle:gk})});load();}
document.addEventListener('keydown',e=>{if(e.key==='Enter')send();});load();
</script></body></html>"""


@router.get("/tracking-3d/actions-verif", response_class=HTMLResponse)
def actions_page(request: Request, job: int, filtre: str = "", db: Session = Depends(get_db)):
    """R52 : page de validation des actions (passes, tirs et leur issue, pertes) sur de courtes séquences.
    R58 : ?filtre=contré,contre-faute,hors-jeu… pour juger ces actions en priorité."""
    _job(db, _user(request, db), job)
    return HTMLResponse(_ACTIONS_HTML.replace("__JOB__", str(int(job))).replace("__FILTRE__", json.dumps(filtre)))


@router.get("/tracking-3d/jobs/{job_id}/calage-essai")
def calib_trial(job_id: int, request: Request, frame: int, k1: float = None, cx: float = None, cy: float = None,
                cz: float = None, bouts: float = 0.0, complet: int = 0, brut: int = 0, db: Session = Depends(get_db)):
    """R49 (diagnostic) : recale UNE image avec une déformation d'objectif (k1) et/ou une position de caméra
    données, et renvoie l'image redressée, les lignes du bassin et les écarts (bord de l'eau, plots)."""
    import base64
    import cv2
    import numpy as np
    from scipy.spatial.transform import Rotation as Rot
    from tracking3d.calib_check import _outline, load_track
    from tracking3d.video import open_video
    from tracking3d.world_fit import SEG_STEP, _solve_frame, sample_frames
    job = _job(db, _user(request, db), job_id)
    saved = json.loads((_dir(job) / "camera_track.json").read_text(encoding="utf-8"))
    tr = load_track(saved)
    bq = ((getattr(tr.base, "quality", {}) or {}).get("bassin") or {})
    params = json.loads(job.params_json or "{}")
    L, W = float(params.get("pool_length", 25)), float(params.get("pool_width", 20))
    margins = tuple(bq.get("marges_eau_m") or (0, 0, 0, 0))
    goals = tuple(bq.get("lignes_de_but_m") or (0.0, L))
    cmap = bq.get("plots_appris")
    k1v = float(bq.get("distorsion_k1") or 0.0) if k1 is None else float(k1)
    C = np.asarray(tr.center if hasattr(tr, "center") else tr.base.center, float).copy()
    if cx is not None:
        C[0] = cx
    if cy is not None:
        C[1] = cy
    if cz is not None:
        C[2] = cz
    cap = open_video(_video_path(job))
    fps = float(cap.get(5) or 25.0)
    cap.release()
    t = frame / fps
    cam0 = tr.camera_at(t)
    frs = sample_frames(_video_path(job), [t], scale_w=1280, k1=k1v)
    if not frs:
        raise HTTPException(status_code=404, detail="image sans eau")
    _, fr, sc = frs[0]
    size = tuple(tr.image_size)
    outline = _outline(L, W, SEG_STEP, margins)
    if brut:
        # calage ENREGISTRÉ (sans recalage) : pour comparer
        from tracking3d.calib_check import edge_error
        from tracking3d.bench import marker_error
        from tracking3d.camera import Camera as _Cam
        R, f = cam0.R, float(cam0.K[0, 0])
        C = -cam0.R.T @ cam0.t
        _c = _Cam(cam0.K, R, cam0.t, size)
        e = edge_error(_c, fr, L, W, sc, margins)
        mk = marker_error(_c, fr, sc, L, W, margins, goals, cmap=cmap)
    else:
        R, f, e, mk = _solve_frame(fr, sc, C, size, cam0.R, cam0.K[0, 0], L, W, outline, margins, goals,
                                   search=True, f_ref=cam0.K[0, 0], cmap=cmap, end_w=float(bouts),
                                   exhaustive=bool(complet))
    from tracking3d.camera import Camera
    w, h = size
    cam = Camera(np.array([[f, 0, w / 2], [0, f, h / 2], [0, 0, 1.0]]), R, -R @ C, size)
    g0, g1 = goals
    xs = {"bord 0": 0.0, "but G": g0, "2 m G": g0 + 2, "5 m G": g0 + 5, "6 m G": g0 + 6, "milieu": (g0 + g1) / 2,
          "6 m D": g1 - 6, "5 m D": g1 - 5, "2 m D": g1 - 2, "but D": g1, f"bord {L:g}": L}
    lines, names = [], []
    for name, x in list(xs.items()) + [("côté caméra", None), ("côté opposé", None)]:
        if x is None:
            y = 0.0 if name == "côté caméra" else W
            pts = np.c_[np.linspace(0, L, 60), np.full(60, y), np.zeros(60)]
        else:
            pts = np.c_[np.full(40, x), np.linspace(0, W, 40), np.zeros(40)]
        Xc = pts @ cam.R.T + cam.t
        uv = cam.project(pts) * sc
        ok = (Xc[:, 2] > 0) & np.all(np.isfinite(uv), 1)
        if ok.sum() >= 2:
            lines.append(uv[ok].tolist())
            names.append(name)
    from tracking3d.world_fit import edge_points
    edge_pts = edge_points(fr)[::4]
    img = fr.img if hasattr(fr, "img") else None
    if img is None:
        cap = open_video(_video_path(job))
        cap.set(1, frame)
        ok, raw = cap.read()
        cap.release()
        from tracking3d.world_fit import undistort_image
        img = cv2.resize(undistort_image(raw, k1v), (fr.w, fr.h), interpolation=cv2.INTER_AREA)
    okj, jpg = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 85])
    kt = np.asarray(getattr(tr, "kt", []), float)
    near = []
    if len(kt):
        j = int(np.searchsorted(kt, t))
        for i in range(max(0, j - 2), min(len(kt), j + 2)):
            near.append([round(float(kt[i]), 2), round(float(tr.errs[i]), 2)])
    return {"k1": k1v, "centre": C.tolist(), "t": t, "images_cles_proches": near,
            "type": type(tr).__name__,
            "corrections_non_nulles": int(((np.abs(np.asarray(getattr(tr, "rotvecs", np.zeros((0, 3))))).sum(1) > 0)
                                           | (np.asarray(getattr(tr, "logfs", [])) != 0)).sum()) if hasattr(tr, "logfs") else None,
            "centre_base": np.asarray(getattr(tr.base, "center", [0, 0, 0]), float).tolist() if hasattr(tr, "base") else None, "ecart_bord_px_1280": round(float(e), 2),
            "ecart_plots_m": None if mk is None else round(float(mk), 2), "focale": round(float(f), 1),
            "lignes": lines, "noms": names, "img": base64.b64encode(jpg.tobytes()).decode(),
            "bord_eau": edge_pts.tolist(),
            "plots_vus": [[float(a), float(b), int(c)] for a, b, c in (getattr(fr, "markers", None) if getattr(fr, "markers", None) is not None else [])]}


@router.get("/tracking-3d/jobs/{job_id}/calibration-info")
def calib_info(job_id: int, request: Request, db: Session = Depends(get_db)):
    """La calibration enregistrée sera-t-elle réutilisée (sinon l'analyse la recalcule, ce qui coûte de la mémoire) ?"""
    import numpy as np
    job = _job(db, _user(request, db), job_id)
    f = _dir(job) / "camera_track.json"
    if not f.exists():
        return {"existe": False}
    try:
        saved = json.loads(f.read_text(encoding="utf-8"))
        times = saved.get("times") or saved.get("t") or []
        ce = saved.get("correction_eau") or {}
        q = {k: v for k, v in (ce.get("quality") or {}).items() if not isinstance(v, (list, dict))}
        errs = np.asarray(ce.get("errs") or [], float)
        kt = np.asarray(ce.get("times") or [], float)
        bad = [round(float(t), 1) for t, e in zip(kt, errs) if e > float(q.get("seuil_px", 99))]
        bq = (((saved.get("base") or {}).get("quality") or {}).get("bassin") or {})
        return {"existe": True, "controle": q, "geometrie": {k: v for k, v in bq.items() if k != "plots_appris"},
                "images_cles": len(kt), "images_cles_fausses": len(bad),
                "instants_faux_s": bad[:200], "version": saved.get("version"), "version_attendue": CALIB_VERSION,
                "bassin": saved.get("bassin"), "debut_s": times[0] if times else None,
                "fin_s": times[-1] if times else None, "cles": sorted(saved)[:12]}
    except Exception as exc:  # noqa: BLE001
        return {"existe": True, "illisible": str(exc)}


@router.post("/tracking-3d/jobs/{job_id}/start")
def tracking_start(job_id: int, payload: StartPayload, request: Request, db: Session = Depends(get_db)):
    user = _user(request, db)
    job = _job(db, user, job_id)
    if job.mode == "youtube":
        raise HTTPException(status_code=409, detail="Ce chemin n'a pas de fichier vidéo à analyser.")
    if job.status in ("queued", "running") and job.id in _ACTIVE:
        raise HTTPException(status_code=409, detail="Analyse déjà en cours.")
    if payload.team_a_color not in CAP_COLORS or payload.team_b_color not in CAP_COLORS:
        raise HTTPException(status_code=400, detail="Couleur de bonnet inconnue.")
    if payload.team_a_color == payload.team_b_color:
        raise HTTPException(status_code=400, detail="Les deux équipes doivent avoir des bonnets de couleurs différentes.")
    if payload.ball_color not in BALL_COLORS:
        raise HTTPException(status_code=400, detail="Couleur de ballon inconnue.")
    if payload.ball_color == "jaune" and "jaune" in (payload.team_a_color, payload.team_b_color):
        raise HTTPException(status_code=400, detail="Bonnets jaunes et ballon jaune se confondent : indiquer la vraie couleur du ballon.")
    free_gb = _free_ram_gb()
    econome = free_gb is not None and ECO_FREE_RAM_GB <= free_gb < MIN_FREE_RAM_GB
    if free_gb is not None and free_gb < MIN_FREE_RAM_GB and not econome:
        # R45 : sur le PC de l'utilisateur, une analyse lancée avec trop peu de mémoire vive a bloqué le
        # navigateur puis fait planter le PC (« MemoryError », « Could not allocate memory »)
        raise HTTPException(status_code=409, detail=(
            f"Mémoire vive libre insuffisante : {free_gb:.1f} Go (il faut au moins {ECO_FREE_RAM_GB:.1f} Go). "
            "Fermer des onglets ou des logiciels, puis relancer."))
    start = min(payload.start_s, max(0.0, job.duration_s - 1))
    end = payload.end_s if payload.end_s and payload.end_s > start else job.duration_s
    end = min(end, job.duration_s or end, start + MAX_SEGMENT_S)
    # Mêmes noms d'équipes pour les deux sources : Gemini « for » = équipe A, « against » = équipe B.
    job.team_a_name = _clean_name(payload.team_a_name, job.team_a_name)
    job.team_b_name = _clean_name(payload.team_b_name, job.team_b_name)
    params = payload.model_dump()
    params.update(start_s=start, end_s=end, team_a_name=job.team_a_name, team_b_name=job.team_b_name)
    if econome:
        # R47 : mode économe (1 à 2 Go libres) : un seul fil de détection, calibration sans processus séparés,
        # pas de lecture automatique des numéros. Plus lent, mais le PC reste utilisable.
        params.update(econome=True, ocr=False)
    job.params_json = json.dumps(params)
    try:
        (_dir(job) / "titre.txt").write_text(job.title or "", encoding="utf-8")   # R58 : période lue dans le titre
    except OSError:
        pass
    job.status, job.progress = "queued", 0
    job.message = f"En file d'attente (segment {start:.0f}–{end:.0f} s)"
    db.commit()
    _submit_job(job.id)
    return {"ok": True, "status_url": f"/tracking-3d/jobs/{job.id}/status", "start_s": start, "end_s": end,
            "econome": bool(econome)}


@router.post("/tracking-3d/jobs/{job_id}/stop")
def tracking_stop(job_id: int, request: Request, db: Session = Depends(get_db)):
    """Arrête une analyse en file (elle ne démarrera pas) ; une analyse en cours s'arrête au prochain
    redémarrage du logiciel et n'est alors pas reprise. La calibration déjà calculée reste gardée."""
    user = _user(request, db)
    job = _job(db, user, job_id)
    if job.status in ("queued", "running"):
        job.status, job.message = "stopped", "Arrêtée (calibration déjà calculée gardée ; relancer pour reprendre)"
        db.commit()
    return {"ok": True, "status": job.status}


@router.get("/tracking-3d/jobs/{job_id}/status")
def tracking_status(job_id: int, request: Request, db: Session = Depends(get_db)):
    user = _user(request, db)
    job = _job(db, user, job_id)
    return _job_dict(job, _gemini_run(db, job))


@router.post("/tracking-3d/jobs/{job_id}/gemini/resume")
def tracking_gemini_resume(job_id: int, request: Request, db: Session = Depends(get_db)):
    """Reprend uniquement les séquences Gemini manquantes ou en échec (aucune action en double)."""
    user = _user(request, db)
    job = _job(db, user, job_id)
    run = _gemini_run(db, job)
    if not run:
        raise HTTPException(status_code=404)
    st = _gemini_state(run)
    if st["active"]:
        raise HTTPException(status_code=409, detail="Analyse Gemini déjà en cours.")
    run.status, run.message, run.updated_at = "queued", "Reprise des séquences manquantes", time.time()
    db.commit()
    _submit_gemini(job.id)
    return RedirectResponse(f"/tracking-3d/jobs/{job.id}", status_code=303)


@router.post("/tracking-3d/jobs/{job_id}/offset")
def tracking_offset(job_id: int, request: Request, offset: str = Form(""), db: Session = Depends(get_db)):
    """Décalage entre les chronologies : t_youtube = t_fichier + décalage. Vide = estimation automatique."""
    from tracking3d.youtube import parse_clock
    user = _user(request, db)
    job = _job(db, user, job_id)
    raw = offset.strip()
    if not raw:
        job.offset_s = None
    else:
        try:
            val = parse_clock(raw.lstrip("+-"))
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from None
        job.offset_s = -val if raw.startswith("-") else val
    db.commit()
    return RedirectResponse(f"/tracking-3d/jobs/{job.id}#fusion", status_code=303)


def _fusion_for(job, run):
    from tracking3d.fusion import fuse
    return fuse(_tracking_events(job), _gemini_actions(run) if run else None, offset=job.offset_s,
                team_names=(job.team_a_name or "Équipe A", job.team_b_name or "Équipe B"))


@router.get("/tracking-3d/jobs/{job_id}", response_class=HTMLResponse)
def tracking_result(job_id: int, request: Request, db: Session = Depends(get_db)):
    user = _user(request, db)
    job = _job(db, user, job_id)
    run = _gemini_run(db, job)
    if job.mode != "youtube" and job.status in ("uploaded", "calibrated", "error") and not job.params_json \
            and not run:
        return RedirectResponse(f"/tracking-3d/jobs/{job.id}/calibrate", status_code=303)
    out = _dir(job) / "resultats"
    tracking_done = job.mode != "youtube" and job.status == "done"
    summary = {}
    if tracking_done and (out / "resume.json").exists():
        summary = json.loads((out / "resume.json").read_text(encoding="utf-8"))
    base = f"/tracking-3d/jobs/{job.id}/files/"
    files = {k: base + k for k in RESULT_FILES if tracking_done and (out / k).exists() and k.endswith((".csv", ".json"))}
    for k in ("joueuses.csv", "evenements.csv"):  # P3-619 : version lisible par Excel français (virgule décimale)
        if k in files:
            files[f"{k[:-4]} (Excel FR)"] = base + k + "?excel=1"
    gemini = _gemini_state(run)
    fusion = _fusion_for(job, run) if (tracking_done or (gemini and gemini["completed"])) else None
    linked_match = _linked_match(db, user, job)
    if fusion and fusion["events"]:
        files["actions_fusionnees.csv"] = f"/tracking-3d/jobs/{job.id}/fusion.csv"
        files["actions_fusionnees.json"] = f"/tracking-3d/jobs/{job.id}/fusion.json"
    return _render(request, "tracking3d_result.html", user=user, job=job, demo=False, summary=summary,
                   fusion=fusion, gemini=gemini, has_tracking=job.mode != "youtube", has_gemini=run is not None,
                   tracking_done=tracking_done, linked_match=linked_match,
                   local_matches=_local_matches(db, user, job.id),
                   addable_local_matches=_addable_local_matches(db, user, job),
                   link_matches=[] if linked_match else _owned_matches(db, user, job.id),
                   scene_url=base + "scene3d.json" if tracking_done and (out / "scene3d.json").exists() else None,
                   files=files,
                   heatmap_url=base + "cartes_chaleur.png" if tracking_done and (out / "cartes_chaleur.png").exists() else None,
                   video_url=base + "video_annotee_web.mp4" if tracking_done and (out / "video_annotee_web.mp4").exists() else None)


FUSION_COLUMNS = ["t_fichier", "t_youtube", "type", "equipe", "acteur", "acteur_suggere", "receveur", "bonnet_gemini",
                  "vitesse_kmh", "hauteur_max_m", "distance_m", "cadre", "zone", "geste", "source", "compte",
                  "confiance", "preuve", "note"]


@router.get("/tracking-3d/jobs/{job_id}/fusion.csv")
def tracking_fusion_csv(job_id: int, request: Request, db: Session = Depends(get_db)):
    from analytics.csv_safe import safe_dict
    user = _user(request, db)
    job = _job(db, user, job_id)
    fusion = _fusion_for(job, _gemini_run(db, job))
    buf = io.StringIO()
    wr = csv.DictWriter(buf, fieldnames=FUSION_COLUMNS, delimiter=";", extrasaction="ignore")
    wr.writeheader()
    for r in fusion["events"]:
        # P1-163 : notes / preuves (texte IA) jamais exécutées comme formules à l'ouverture du CSV.
        # P3-614 : « ; » + BOM = Excel français, qui lit « 41.2 » comme une date ou du texte : virgule décimale
        # (fusion.json garde les nombres bruts pour un usage programmatique).
        row = {k: (format(v, "g").replace(".", ",") if isinstance(v, float) else v) for k, v in r.items()}
        wr.writerow(safe_dict({**row, "source": {"both": "les deux", "tracking": "tracking", "gemini": "gemini"}[r["source"]]}))
    return Response("﻿" + buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="actions_fusionnees.csv"'})


@router.get("/tracking-3d/jobs/{job_id}/fusion.json")
def tracking_fusion_json(job_id: int, request: Request, db: Session = Depends(get_db)):
    user = _user(request, db)
    job = _job(db, user, job_id)
    return _fusion_for(job, _gemini_run(db, job))


@router.get("/tracking-3d/jobs/{job_id}/files/{name}")
def tracking_file(job_id: int, name: str, request: Request, db: Session = Depends(get_db), excel: int = 0):
    user = _user(request, db)
    job = _job(db, user, job_id)
    if name not in RESULT_FILES:
        raise HTTPException(status_code=404)
    path = (_dir(job) / name) if name == "frame.jpg" else (_dir(job) / "resultats" / name)
    if not path.exists():
        raise HTTPException(status_code=404)
    if name in ("joueuses.csv", "evenements.csv"):
        # P1-616 : noms d'équipes saisis (« =HYPERLINK(…) ») jamais exécutés comme formules à l'ouverture (P1-163) ;
        # le fichier sur disque reste la donnée brute relue par le calcul.
        from analytics.csv_safe import excel_fr_csv_text, safe_csv_text
        if excel:  # P3-619 : variante Excel français (virgule décimale), le brut reste téléchargeable tel quel
            return Response(excel_fr_csv_text(path.read_text(encoding="utf-8"), ";"),
                            media_type="text/csv; charset=utf-8",
                            headers={"Content-Disposition":
                                     f'attachment; filename="{name[:-4]}_excel_job_{job.id}.csv"'})
        return Response(safe_csv_text(path.read_text(encoding="utf-8"), ";"), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})
    if name in ("trajectoires.csv", "ballon.csv"):
        # P1-620 : « equipe » / « joueuse » / « porteuse » = noms saisis (« =HYPERLINK(…) ») : neutralisés à l'envoi
        # comme P1-616 ; le fichier sur disque reste la donnée brute.
        from analytics.csv_safe import safe_csv_text
        return Response(safe_csv_text(path.read_text(encoding="utf-8"), ","), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})
    # .html téléchargé (s'ouvre hors du site : ses scripts intégrés ne sont pas bloqués par la politique de sécurité)
    return FileResponse(path, media_type=RESULT_FILES[name],
                        filename=name if name.endswith((".csv", ".html")) else None)


@router.post("/tracking-3d/jobs/{job_id}/delete")
def tracking_delete(job_id: int, request: Request, db: Session = Depends(get_db)):
    user = _user(request, db)
    job = _job(db, user, job_id)
    run = _gemini_run(db, job)
    if job.status in ("queued", "running") or (run and _gemini_state(run)["active"]):
        raise HTTPException(status_code=409, detail="Analyse en cours.")
    shutil.rmtree(_dir(job), ignore_errors=True)
    if run:
        db.delete(run)
    _drop_match_links(db, user, job.id)
    _drop_local_match_parts(db, user, job)
    db.delete(job)
    db.commit()
    return RedirectResponse("/tracking-3d", status_code=303)


def _drop_match_links(db: Session, user, job_id: int) -> None:
    """P1-598 : rattachements de matchs à la tâche supprimée retirés (sinon lien orphelin, et une base qui réutilise le
    numéro — SQLite après suppression de la dernière ligne — rattacherait en silence une AUTRE analyse au match)."""
    try:
        from match_stats_models import MatchTacticsLink
        for link in db.scalars(select(MatchTacticsLink).where(MatchTacticsLink.job_id == job_id,
                                                              MatchTacticsLink.owner_id == user.id)).all():
            if getattr(link, "local_match_id", None) is None:  # match local entier (P2-32) : chaîne propre, gardée
                db.delete(link)
    except Exception:  # noqa: BLE001 - table absente (application réduite) : rien à retirer
        pass


def _local_matches(db: Session, user, job_id: int) -> list:
    """Matchs locaux (plusieurs fichiers, P2-32) dont cette analyse est une partie ; [] si le module est absent."""
    try:
        import local_start_routes as local
        return local.matches_with_job(db, user.id, job_id)
    except Exception:  # noqa: BLE001 - application réduite sans mode local
        return []


def _addable_local_matches(db: Session, user, job) -> list:
    """P2-606 : logiciel local seulement — matchs locaux auxquels ajouter cette analyse comme partie."""
    if os.getenv("AQUAMETRIC_LOCAL", "0") != "1":
        return []
    try:
        import local_start_routes as local
        return local.addable_matches(db, user.id, job)
    except Exception:  # noqa: BLE001 - application réduite sans mode local
        return []


def _drop_local_match_parts(db: Session, user, job) -> None:
    """P1-600 : la partie supprimée reste nommée dans le match local (durée gardée), jamais un numéro orphelin."""
    try:
        import local_start_routes as local
        local.forget_job(db, user.id, job)
    except ImportError:
        pass


# ------------------------------------------------------------------ worker tracking
def _update(job_id, **fields):
    db = SESSION_FACTORY()
    try:
        job = db.get(Tracking3DJob, job_id)
        if job:
            for k, v in fields.items():
                setattr(job, k, v)
            db.commit()
    finally:
        db.close()


_CAP_LETTERS = {"blanc": "B", "noir": "N", "bleu": "Bl", "rouge": "R", "jaune": "J", "vert": "V", "orange": "O",
                "rose": "Ro", "gris": "Gr", "violet": "Vi"}


def _cap_letter(color):
    return _CAP_LETTERS.get(str(color or "").lower(), str(color or "?")[:1].upper() or "?")


def _config_from_params(params: dict):
    from tracking3d.config import ColorRange, Config, PoolConfig, TeamConfig
    cfg = Config()
    cfg.pool = PoolConfig(length=float(params.get("pool_length", 25)), width=float(params.get("pool_width", 20)))
    # R48 : joueuses nommées par la couleur du bonnet puis le numéro (B6 = bonnet blanc n°6, N6 = noir n°6,
    # GB1 = gardienne de l'équipe blanche) ; P / D si les deux couleurs commencent par la même lettre
    la, lb = _cap_letter(params.get("team_a_color", "blanc")), _cap_letter(params.get("team_b_color", "bleu"))
    if la == lb:
        la, lb = "P", "D"
    cfg.team_a = TeamConfig(params.get("team_a_name") or "Équipe A", la,
                            ColorRange(CAP_COLORS[params.get("team_a_color", "blanc")]),
                            bool(params.get("team_a_defends_left", True)))
    cfg.team_b = TeamConfig(params.get("team_b_name") or "Équipe B", lb,
                            ColorRange(CAP_COLORS[params.get("team_b_color", "bleu")]),
                            not bool(params.get("team_a_defends_left", True)))
    cfg.ball = ColorRange(BALL_COLORS.get(params.get("ball_color", "jaune"), BALL_COLORS["jaune"]))
    ht = params.get("halftime_s")
    cfg.halftime_s = float(ht) if ht not in (None, "") else None
    # P0-887 : réglages du logiciel local (mesurés sur un vrai match, PC de l'utilisatrice) ; le site garde les siens.
    local = os.getenv("AQUAMETRIC_LOCAL", "0") == "1"
    cfg.profil = "local" if local else "site"
    # R50 : objectif « vitesse de lecture du match » (x1) sur le PC de l'utilisatrice : détection ≈ 440 ms par
    # image et par fil, 2 fils -> ~5 images analysées par seconde de match. Une joueuse bouge de 0,4 m au plus en
    # 0,2 s : le suivi relie sans peine. Réglable par analyse (analysis_fps).
    # R50 : 6 images par seconde de match (ballon un peu plus suivi), dont 1 complète sur 3 : les 2 autres
    # ne cherchent les bonnets qu'autour des joueuses déjà suivies (≈ 3 fois moins de calcul)
    # R52 : à 6 i/s le ballon n'était presque plus suivi (2 vols sur Q2, aucun tir) : 15 i/s pour le ballon,
    # bonnets 1 image sur 3 (5 i/s), dont 1 complète sur 6 (2,5 i/s) et les autres autour des joueuses suivies
    cfg.analysis_fps = float(params.get("analysis_fps", 15.0 if local else cfg.analysis_fps))
    cfg.caps_every = int(params.get("caps_every", 3 if local else 1))
    cfg.full_every = int(params.get("full_every", 6 if local else 1))
    return cfg


@router.post("/tracking-3d/jobs/{job_id}/jeu-apprentissage")
def export_training_set(job_id: int, request: Request, n: int = 400, db: Session = Depends(get_db)):
    """R38 : jeu d'apprentissage du ballon tiré de CE match, sans annotation à la main. Chaque candidat jaune
    (seuils de couleur de l'analyse) est découpé en vignette 32 × 32 et étiqueté par l'analyse déjà faite :
    « ballon » s'il tombe sur le ballon retenu (filtres monde + trajectoire), « pas ballon » s'il en est loin.
    Enregistré dans models/ pour entraîner un tri appris du ballon."""
    import traceback
    from tracking3d import ball_learn
    job = _job(db, _user(request, db), job_id)
    cfg = _config_from_params(json.loads(job.params_json or "{}"))
    out = Path(__file__).resolve().parent / "models" / f"jeu_ballon_{job_id}.npz"
    try:
        return ball_learn.export_set(_dir(job), _video_path(job), cfg, out, n=n)
    except Exception as exc:  # diagnostic lisible plutôt qu'une erreur 500 muette
        raise HTTPException(status_code=500, detail=traceback.format_exc()[-1500:]) from exc


@router.post("/tracking-3d/apprendre-ballon")
def learn_ball(request: Request, jobs: str, n: int = 400, auto: int = 1, db: Session = Depends(get_db)):
    """Apprend le tri du ballon sur les quarts d'UN match (jobs=10,11,12,13), quelle que soit la couleur du
    ballon : vignettes auto-étiquetées par l'analyse déjà faite, puis modèle écrit dans chaque quart
    (ballon_tri.npz), utilisé à la prochaine analyse de ces fichiers."""
    import traceback
    from tracking3d import ball_learn
    user = _user(request, db)
    ids = [int(x) for x in jobs.split(",") if x.strip().isdigit()]
    try:
        sets, info = [], {}
        for jid in ids if auto else []:
            job = _job(db, user, jid)
            cfg = _config_from_params(json.loads(job.params_json or "{}"))
            out = _dir(job) / "jeu_ballon.npz"
            res = _dir(job) / "resultats" / "ballon.csv"
            if out.exists() and res.exists() and out.stat().st_mtime > res.stat().st_mtime:
                import numpy as np
                y_ = np.load(out)["y"]
                info[jid] = {"fichier": str(out), "reutilise": True, "ballon": int(y_.sum()), "vignettes": len(y_)}
            else:
                info[jid] = ball_learn.export_set(_dir(job), _video_path(job), cfg, out, n=n)
            if info[jid]["ballon"] >= 5:
                sets.append(out)
        from tracking3d import ball_review
        mX, my = [], []
        for jid in ids:
            job = _job(db, user, jid)
            x_, y_ = ball_review.manual_set(_dir(job), _video_path(job),
                                            _config_from_params(json.loads(job.params_json or "{}")))
            mX.append(x_); my.append(y_)
        import numpy as np
        manual = (np.concatenate(mX), np.concatenate(my)) if mX else None
        if not sets and (manual is None or int(manual[1].sum()) < 5):
            raise HTTPException(status_code=409, detail="Pas assez de ballons (analyse ou avis) pour apprendre.")
        clf, stats = ball_learn.train(sets, manual=manual)
        stats["avis_a_la_main"] = int(len(manual[1])) if manual is not None else 0
        for jid in ids:
            clf.save(_dir(_job(db, user, jid)) / "ballon_tri.npz")
        return {"quarts": info, "modele": stats}
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=traceback.format_exc()[-1500:]) from exc


_VERIF_HTML = r"""<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8"><title>Vérifier le ballon</title>
<style>
body{font-family:system-ui,sans-serif;margin:0;background:#0f1720;color:#e8eef4}
header{padding:10px 16px;background:#16212d;display:flex;gap:16px;align-items:center;flex-wrap:wrap}
#img{display:block;max-width:100%;cursor:crosshair;margin:0 auto}
.bar{display:flex;gap:10px;justify-content:center;padding:12px;flex-wrap:wrap}
button{font-size:17px;padding:10px 16px;border:0;border-radius:8px;cursor:pointer;color:#fff}
.ok{background:#1f9d55}.ko{background:#c0392b}.in{background:#64748b}.ap{background:#2563eb}
#msg{padding:4px 16px;color:#fbbf24;text-align:center;min-height:22px}
.k{opacity:.7;font-size:13px}
</style></head><body>
<header><b>Vérifier le ballon</b><span id="info"></span><span id="score"></span>
<button class="ap" onclick="apprendre()">Réapprendre avec mes réponses</button></header>
<div id="msg">Chargement des images…</div>
<img id="img" alt="">
<div class="bar">
<button class="ok" onclick="send('bon')">✅ C'est le ballon <span class="k">(B)</span></button>
<button class="ko" onclick="send('faux')">❌ Pas le ballon <span class="k">(X)</span></button>
<button class="in" onclick="send('invisible')">🚫 Ballon pas visible <span class="k">(I)</span></button>
</div>
<div style="text-align:center" class="k">Si le cercle n'est pas sur le ballon et que tu le vois : <b>clique sur le ballon</b> dans l'image.
Le zoom en haut à droite montre le candidat. Retour arrière impossible : en cas d'erreur, continue, une erreur isolée ne gêne pas.</div>
<script>
const JOBS = "__JOBS__".split(",").map(Number);
const MODE = new URLSearchParams(location.search).get('mode') || 'image';
let queue = [], cur = null, busy = false;
const W = 1280;
async function fill(){
  while (queue.length < 4){
    const j = JOBS[Math.floor(Math.random()*JOBS.length)];
    const r = await fetch(`/tracking-3d/jobs/${j}/ballon-echantillon?n=3&mode=${MODE}`);
    if (!r.ok){ document.getElementById('msg').textContent = 'Erreur : ' + (await r.text()).slice(0,300); return; }
    (await r.json()).forEach(s => { s.job = j; queue.push(s); });
  }
}
function src(s){ const b = s.best; let q = `/tracking-3d/jobs/${s.job}/ballon-image?frame=${s.frame}`;
  if (b) q += `&u=${b.u}&v=${b.v}&r=${b.r}`; return q; }
async function next(){
  if (!queue.length){ document.getElementById('msg').textContent = 'Chargement des images…'; await fill(); }
  cur = queue.shift();
  const img = document.getElementById('img'); img.src = src(cur);
  document.getElementById('info').textContent = `${cur.titre || ('Fichier ' + cur.job)} · ${Math.floor(cur.t/60)} min ${Math.round(cur.t%60)} s`;
  document.getElementById('msg').textContent = (cur.suivi && cur.best) ? `Analyse complète : le ballon est suivi ici (cercle orange, état « ${cur.best.etat} »).`
     : cur.suivi ? "Analyse complète : pas de ballon suivi à cet instant. Clique dessus si tu le vois, sinon « pas visible »."
     : cur.best ? `Le détecteur pense que le ballon est dans le cercle orange (sûr à ${Math.round(cur.best.p*100)} %).`
     : "Le détecteur ne trouve pas de ballon sur cette image. Clique dessus si tu le vois, sinon « pas visible ».";
  busy = false; fill(); score();
}
async function send(verdict, u, v){
  if (busy || !cur) return; busy = true;
  await fetch(`/tracking-3d/jobs/${cur.job}/ballon-avis`, {method:'POST', headers:{'Content-Type':'application/json'},
    body: JSON.stringify({frame: cur.frame, verdict, candidat: cur.best, u, v, mode: MODE})});
  next();
}
document.getElementById('img').addEventListener('click', e => {
  if (!cur) return; const im = e.target, k = cur.w / im.clientWidth;
  send('ici', e.offsetX * k, e.offsetY * k);
});
document.addEventListener('keydown', e => { const m = {b:'bon', x:'faux', i:'invisible'}[e.key.toLowerCase()]; if (m) send(m); });
const DEBUT = new Date(Date.now() - new Date().getTimezoneOffset()*60000).toISOString().slice(0,19).replace('T',' ');
async function score(){ const r = await fetch(`/tracking-3d/ballon-bilan?jobs=${JOBS}&mode=${MODE}&depuis=${encodeURIComponent(DEBUT)}`); if (!r.ok) return; const s = await r.json();
  document.getElementById('score').textContent = s.total ? `cette série : ${s.total} réponses · juste ${s.justes_pct} %` : ''; }
async function apprendre(){
  document.getElementById('msg').textContent = 'Apprentissage en cours (quelques minutes)…';
  const r = await fetch(`/tracking-3d/apprendre-ballon?jobs=${JOBS}&auto=${new URLSearchParams(location.search).get('auto') || 0}`, {method:'POST'});
  document.getElementById('msg').textContent = r.ok ? 'Modèle réappris : les nouvelles images utilisent tes réponses.' : 'Erreur : ' + (await r.text()).slice(0,300);
  queue = []; next();
}
next();
</script></body></html>"""


@router.get("/tracking-3d/ballon-verif", response_class=HTMLResponse)
def ball_review_page(request: Request, jobs: str, db: Session = Depends(get_db)):
    """Page interactive : la personne dit si le cercle est sur le ballon, ou clique dessus."""
    user = _user(request, db)
    ids = [int(x) for x in jobs.split(",") if x.strip().isdigit()]
    for jid in ids:
        _job(db, user, jid)
    return HTMLResponse(_VERIF_HTML.replace("__JOBS__", ",".join(map(str, ids))))


@router.get("/tracking-3d/jobs/{job_id}/ballon-echantillon")
def ball_review_sample(job_id: int, request: Request, n: int = 3, mode: str = "image", db: Session = Depends(get_db)):
    from tracking3d import ball_review
    job = _job(db, _user(request, db), job_id)
    params = json.loads(job.params_json or "{}")
    if mode == "suivi":
        out = ball_review.sample_tracked(_dir(job), _video_path(job), _config_from_params(params), n=min(max(n, 1), 8))
        return [dict(x, titre=job.title or "") for x in out]
    out = ball_review.sample(_dir(job), _video_path(job), _config_from_params(params), n=min(max(n, 1), 8),
                             ball_color=params.get("ball_color", "jaune"))
    return [dict(x, titre=job.title or "") for x in out]


@router.get("/tracking-3d/jobs/{job_id}/ballon-image")
def ball_review_image(job_id: int, request: Request, frame: int, u: float | None = None, v: float | None = None,
                      r: float | None = None, db: Session = Depends(get_db)):
    from tracking3d import ball_review
    job = _job(db, _user(request, db), job_id)
    jpg = ball_review.picture(_dir(job), _video_path(job), _config_from_params(json.loads(job.params_json or "{}")),
                              frame, u, v, r)
    if jpg is None:
        raise HTTPException(status_code=404, detail="Image illisible.")
    return Response(content=jpg, media_type="image/jpeg")


@router.post("/tracking-3d/jobs/{job_id}/ballon-avis")
async def ball_review_answer(job_id: int, request: Request, db: Session = Depends(get_db)):
    from tracking3d import ball_review
    job = _job(db, _user(request, db), job_id)
    body = await request.json()
    if body.get("verdict") not in ("bon", "faux", "invisible", "ici"):
        raise HTTPException(status_code=422, detail="Réponse inconnue.")
    entry = {k: body.get(k) for k in ("frame", "verdict", "candidat", "u", "v", "mode")}
    entry["frame"] = int(entry["frame"])
    return ball_review.record(_dir(job), entry)


@router.get("/tracking-3d/ballon-bilan")
def ball_review_summary(request: Request, jobs: str, mode: str | None = None, depuis: str | None = None,
                        db: Session = Depends(get_db)):
    from tracking3d import ball_review
    user = _user(request, db)
    ids = [int(x) for x in jobs.split(",") if x.strip().isdigit()]
    return ball_review.summary([_dir(_job(db, user, j)) for j in ids], mode=mode, since=depuis)


@router.get("/tracking-3d/ballon-diagnostic")
def ball_review_diagnostic(request: Request, jobs: str, planche: int = 0, essai: str | None = None,
                           db: Session = Depends(get_db)):
    """Analyse des avis donnés à la main : ce que le détecteur avait près du vrai ballon. planche=1 : image JPEG
    (vert = clic sur le vrai ballon, rouge = candidat retenu à tort)."""
    from tracking3d import ball_review
    user = _user(request, db)
    rows, tiles = [], []
    for jid in [int(x) for x in jobs.split(",") if x.strip().isdigit()]:
        job = _job(db, user, jid)
        params = json.loads(job.params_json or "{}")
        r_, t_ = ball_review.diagnose(_dir(job), _video_path(job), _config_from_params(params),
                                      params.get("ball_color", "jaune"), essai=essai if essai in BALL_COLORS else None)
        rows += [dict(x, job=jid) for x in r_]
        tiles += t_
    if planche:
        jpg = ball_review.montage(tiles)
        if jpg is None:
            raise HTTPException(status_code=404, detail="Aucun avis.")
        return Response(content=jpg, media_type="image/jpeg")
    return rows


def _boards_dir(keep=30):
    """Dossier des planches. Les images (JPEG, NPZ) ne servent qu'à être lues une fois : on ne garde que les
    `keep` plus récentes ; les .json (petits, nécessaires pour enregistrer les réponses) restent."""
    out = Path(__file__).resolve().parent / "models" / "planches"
    out.mkdir(parents=True, exist_ok=True)
    imgs = sorted([f for f in out.iterdir() if f.suffix in (".jpg", ".npz")], key=lambda f: f.stat().st_mtime)
    for f in imgs[:-keep] if keep else imgs:
        try:
            f.unlink()
        except OSError:
            pass
    return out


@router.post("/tracking-3d/nettoyer")
def cleanup_storage(request: Request, db: Session = Depends(get_db)):
    """Supprime les fichiers de travail inutiles : images des planches, images entières des clics sur le ballon,
    modèle YOLO désactivé. Les réponses (jsonl des matchs, .json des planches) et les modèles appris restent."""
    _user(request, db)
    models = Path(__file__).resolve().parent / "models"
    freed, n = 0, 0
    targets = [models / "clics_ballon_images.pkl", models / "yolo11n.onnx"]
    pl = models / "planches"
    if pl.exists():
        targets += [f for f in pl.iterdir() if f.suffix in (".jpg", ".npz")]
    for f in targets:
        try:
            if f.exists():
                freed += f.stat().st_size
                f.unlink()
                n += 1
        except OSError:
            pass
    return {"fichiers_supprimes": n, "mo_liberes": round(freed / 1e6, 1)}


@router.post("/tracking-3d/ballon-clics-export")
def ball_clicks_export(request: Request, jobs: str, db: Session = Depends(get_db)):
    """Exporte dans models/clics_ballon.npz des découpes 96×96 (pleine résolution) autour des ballons cliqués et
    des candidats refusés, pour régler la détection hors application."""
    import numpy as np
    from tracking3d import ball_learn, ball_review
    user = _user(request, db)
    C, L, M = [], [], []
    for jid in [int(x) for x in jobs.split(",") if x.strip().isdigit()]:
        job = _job(db, user, jid)
        cfg = _config_from_params(json.loads(job.params_json or "{}"))
        _, k1, _ = ball_learn.job_context(_dir(job), cfg)
        for a in ball_review.avis(_dir(job)):
            img, _, _ = ball_review._read(_video_path(job), a["frame"], k1)
            if img is None:
                continue
            pts = []
            if a["verdict"] == "ici" and a.get("u") is not None:
                pts.append((a["u"], a["v"], 1))
            if a.get("candidat"):
                pts.append((a["candidat"]["u"], a["candidat"]["v"], 1 if a["verdict"] == "bon" else 0))
            for u, v, lab in pts:
                x0, y0 = int(u) - 48, int(v) - 48
                if x0 < 0 or y0 < 0 or x0 + 96 > img.shape[1] or y0 + 96 > img.shape[0]:
                    continue
                C.append(img[y0:y0 + 96, x0:x0 + 96]); L.append(lab); M.append([jid, a["frame"], u, v])
    out = Path(__file__).resolve().parent / "models" / "clics_ballon.npz"
    np.savez_compressed(out, X=np.array(C, np.uint8), y=np.array(L, np.int8), meta=np.array(M, np.float32))
    return {"fichier": str(out), "n": len(L)}


@router.post("/tracking-3d/jobs/{job_id}/couleur-ballon")
def set_ball_color(job_id: int, request: Request, c: str, db: Session = Depends(get_db)):
    """Change la couleur du ballon d'un fichier (prise en compte par la vérification et la prochaine analyse)."""
    if c not in BALL_COLORS:
        raise HTTPException(status_code=422, detail="Couleur de ballon inconnue.")
    job = _job(db, _user(request, db), job_id)
    params = json.loads(job.params_json or "{}")
    params["ball_color"] = c
    job.params_json = json.dumps(params)
    db.commit()
    return {"job": job_id, "ball_color": c}


@router.post("/tracking-3d/jobs/{job_id}/planches")
def ball_boards(job_id: int, request: Request, nb: int = 4, lignes: int = 6, cases: int = 10, graine: int = 0,
                suivi: int = 0, joueuses: int = 0, detection: int = 0, db: Session = Depends(get_db)):
    """Génère nb planches d'étiquetage (lignes images × cases candidats) dans models/planches/ (JPEG + JSON)."""
    import traceback
    from tracking3d import ball_review
    job = _job(db, _user(request, db), job_id)
    params = json.loads(job.params_json or "{}")
    out = _boards_dir()
    out.mkdir(parents=True, exist_ok=True)
    made = []
    try:
        for i in range(min(max(nb, 1), 10)):
            if detection:
                jpg, meta = ball_review.make_detection_board(_dir(job), _video_path(job), _config_from_params(params),
                                                             n_frames=min(max(lignes, 1), 4),
                                                             seed=graine * 1000 + i + job_id * 7919)
            elif joueuses:
                jpg, meta = ball_review.make_players_board(_dir(job), _video_path(job), _config_from_params(params),
                                                           n_frames=min(max(lignes, 1), 6),
                                                           seed=graine * 1000 + i + job_id * 7919)
            elif suivi:
                jpg, meta = ball_review.make_track_board(_dir(job), _video_path(job), _config_from_params(params),
                                                         n_frames=min(max(lignes, 1), 10),
                                                         seed=graine * 1000 + i + job_id * 7919)
            else:
                jpg, meta = ball_review.make_board(_dir(job), _video_path(job), _config_from_params(params),
                                                   n_frames=min(max(lignes, 1), 10), k=min(max(cases, 2), 14),
                                                   seed=graine * 1000 + i + job_id * 7919,
                                                   ball_color=params.get("ball_color", "jaune"))
            if jpg is None:
                continue
            name = f"j{job_id}_{'d' if detection else 'p' if joueuses else 's' if suivi else 'g'}{graine}_{i}"
            (out / f"{name}.jpg").write_bytes(jpg)
            (out / f"{name}.json").write_text(json.dumps(meta), encoding="utf-8")
            made.append(name)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=traceback.format_exc()[-1500:]) from exc
    return {"planches": made, "dossier": str(out)}


@router.post("/tracking-3d/jobs/{job_id}/exporter-avis-joueuses")
def export_player_answers(job_id: int, request: Request, source: str = "joueuses", db: Session = Depends(get_db)):
    """Images entières des réponses de la page joueuses-verif (+ les réponses) vers models/planches, pour
    réapprendre le tri des bonnets hors du PC."""
    import traceback
    from tracking3d import ball_review
    job = _job(db, _user(request, db), job_id)
    f = _dir(job) / ("test_complet.jsonl" if source == "test" else "joueuses_avis.jsonl")
    pre = "tc" if source == "test" else "av"
    if not f.exists():
        return {"images": []}
    rows = [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines() if x.strip()]
    out = _boards_dir(keep=200)
    params = json.loads(job.params_json or "{}")
    try:
        names = ball_review.export_frames(_dir(job), _video_path(job), _config_from_params(params), out,
                                          prefix=f"{pre}{job_id}", forced=[r["frame"] for r in rows])
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=traceback.format_exc()[-1500:]) from exc
    (out / f"{pre}{job_id}_reponses.json").write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    return {"images": names, "reponses": len(rows)}


@router.post("/tracking-3d/jobs/{job_id}/exporter-images")
def export_images(job_id: int, request: Request, nb: int = 6, graine: int = 0, db: Session = Depends(get_db)):
    """R44 : images entières + masque de l'eau + rayon attendu + détections actuelles (models/planches/*.npz)."""
    import traceback
    from tracking3d import ball_review
    job = _job(db, _user(request, db), job_id)
    params = json.loads(job.params_json or "{}")
    out = _boards_dir()
    out.mkdir(parents=True, exist_ok=True)
    try:
        names = ball_review.export_frames(_dir(job), _video_path(job), _config_from_params(params), out,
                                          n=min(max(nb, 1), 30), seed=graine + job_id * 7919, prefix=f"ex{job_id}")
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=traceback.format_exc()[-1500:]) from exc
    return {"images": names}


@router.post("/tracking-3d/jobs/{job_id}/planche-avis")
async def ball_board_answers(job_id: int, request: Request, db: Session = Depends(get_db)):
    """{"planche": nom, "choix": [3, null, "?", 0, …]} : enregistre les choix d'une planche comme avis."""
    from tracking3d import ball_review
    job = _job(db, _user(request, db), job_id)
    body = await request.json()
    name = "".join(ch for ch in str(body.get("planche", "")) if ch.isalnum() or ch in "_-")
    f = Path(__file__).resolve().parent / "models" / "planches" / f"{name}.json"
    if not f.exists():
        raise HTTPException(status_code=404, detail="Planche inconnue.")
    meta = json.loads(f.read_text(encoding="utf-8"))
    n = ball_review.record_board(_dir(job), meta, body.get("choix") or [], source=body.get("source", "claude"))
    return {"enregistres": n}


@router.post("/tracking-3d/jobs/{job_id}/rejouer-ballon")
def replay_ball_route(job_id: int, request: Request, seuil: float | None = None, depart: float = 0.8,
                      numeros: int = 1, effectif: int = 1, relire: int = 0, db: Session = Depends(get_db)):
    """Rejoue la reconstruction du ballon d'une analyse terminée (quelques secondes, sans refaire le suivi)."""
    import traceback
    from tracking3d.pipeline import replay_ball
    job = _job(db, _user(request, db), job_id)
    res = _dir(job) / "resultats"
    if not (res / "etape_ballon.pkl").exists():
        raise HTTPException(status_code=409, detail="Analyse antérieure à la sauvegarde d'étape : relancer l'analyse.")
    try:
        (_dir(job) / "titre.txt").write_text(job.title or "", encoding="utf-8")   # R58 : période lue dans le titre
    except OSError:
        pass
    try:
        from tracking3d import num_learn
        nums = None
        if numeros:
            # numéros lus sur les pistes (page « Numéros des joueuses », planches) : réunion des pistes par numéro
            nums = {pid: a.get("numero") for pid, a in num_learn.labels(_dir(job)).items()}
        out = replay_ball(res, log=lambda *a: None, min_score=seuil, start_min=depart, numbers=nums,
                          effectif=bool(effectif), reread=bool(relire))   # relire=1 : bonnets relus (nouveau lecteur)
        out["joueuses"] = len(json.loads((res / "resume.json").read_text(encoding="utf-8")).get("joueuses", []))
        out["numeros_appliques"] = sum(isinstance(v, int) for v in (nums or {}).values())
        return out
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=traceback.format_exc()[-1500:]) from exc


@router.post("/tracking-3d/jobs/{job_id}/planches-bonnets")
def cap_boards(job_id: int, request: Request, nb: int = 3, lignes: int = 5, cases: int = 12, graine: int = 0,
               actuel: int = 0, classe: str | None = None, db: Session = Depends(get_db)):
    """Planches d'étiquetage des bonnets (A / B / gardienne / rien) dans models/planches/."""
    import traceback
    from tracking3d import ball_review
    job = _job(db, _user(request, db), job_id)
    params = json.loads(job.params_json or "{}")
    out = _boards_dir()
    out.mkdir(parents=True, exist_ok=True)
    made = []
    try:
        for i in range(min(max(nb, 1), 10)):
            jpg, meta = ball_review.make_cap_board(_dir(job), _video_path(job), _config_from_params(params),
                                                   n_frames=min(max(lignes, 1), 8), k=min(max(cases, 2), 14),
                                                   seed=graine * 1000 + i + job_id * 7919, current=bool(actuel),
                                                   only=classe if classe in ("A", "B", "GK") else None)
            if jpg is None:
                continue
            name = f"b{job_id}_{'c' if actuel else 'g'}{graine}{classe or ''}_{i}"
            (out / f"{name}.jpg").write_bytes(jpg)
            (out / f"{name}.json").write_text(json.dumps(meta), encoding="utf-8")
            made.append(name)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=traceback.format_exc()[-1500:]) from exc
    return {"planches": made}


@router.post("/tracking-3d/jobs/{job_id}/planche-bonnets-avis")
async def cap_board_answers(job_id: int, request: Request, db: Session = Depends(get_db)):
    """{"planche": nom, "lignes": ["AB-A?G", …]} : une lettre par case."""
    from tracking3d import ball_review
    job = _job(db, _user(request, db), job_id)
    body = await request.json()
    name = "".join(ch for ch in str(body.get("planche", "")) if ch.isalnum() or ch in "_-")
    f = Path(__file__).resolve().parent / "models" / "planches" / f"{name}.json"
    if not f.exists():
        raise HTTPException(status_code=404, detail="Planche inconnue.")
    meta = json.loads(f.read_text(encoding="utf-8"))
    return {"enregistres": ball_review.record_cap_board(_dir(job), meta, body.get("lignes") or [])}


@router.post("/tracking-3d/apprendre-bonnets")
def learn_caps(request: Request, jobs: str, db: Session = Depends(get_db)):
    """Apprend le tri des bonnets sur les étiquettes des quarts d'un match ; modèle écrit dans chaque quart."""
    import traceback
    import numpy as np
    from tracking3d import cap_learn
    user = _user(request, db)
    ids = [int(x) for x in jobs.split(",") if x.strip().isdigit()]
    try:
        Xs, ys, gs = [], [], []
        for jid in ids:
            job = _job(db, user, jid)
            X, y, g = cap_learn.labelled_set(_dir(job), _video_path(job),
                                             _config_from_params(json.loads(job.params_json or "{}")), with_groups=True)
            Xs.append(X); ys.append(y); gs.append(g + jid * 1_000_000)
        X, y, g = np.concatenate(Xs), np.concatenate(ys), np.concatenate(gs)
        if len(y) < 30:
            raise HTTPException(status_code=409, detail="Pas assez d'étiquettes de bonnets.")
        # validation croisée par image : exactitude et précision par classe (avant d'écrire le modèle)
        pred = cap_learn.cross_validate(X, y, g)
        cv = {"exactitude": round(float((pred == y).mean()), 3)}
        for c in ("A", "B", "GK"):
            sel = pred == c
            cv[c] = {"precision": round(float((y[sel] == c).mean()), 3) if sel.any() else None,
                     "rappel": round(float((pred[y == c] == c).mean()), 3) if (y == c).any() else None}
        s = cap_learn.train(X, y)
        for jid in ids:
            s.save(_dir(_job(db, user, jid)) / "bonnets_tri.npz")
        mdir = Path(__file__).resolve().parent / "models"
        s.save(mdir / "bonnets_tri_dernier.npz")                     # copie pour les essais hors application
        np.savez_compressed(mdir / "bonnets_jeu.npz", X=X, y=y, g=g)
        return {"etiquettes": {c: int((y == c).sum()) for c in ("A", "B", "GK", "-")}, "validation": cv}
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=traceback.format_exc()[-1500:]) from exc


@router.post("/tracking-3d/jobs/{job_id}/planches-numeros")
def number_boards(job_id: int, request: Request, nb: int = 2, lignes: int = 4, cases: int = 10, graine: int = 0,
                  db: Session = Depends(get_db)):
    """Planches de lecture des numéros de bonnet (zoom serré sur les bonnets retenus) dans models/planches/."""
    import traceback
    from tracking3d import ball_review
    job = _job(db, _user(request, db), job_id)
    params = json.loads(job.params_json or "{}")
    out = _boards_dir()
    out.mkdir(parents=True, exist_ok=True)
    made = []
    try:
        for i in range(min(max(nb, 1), 10)):
            jpg, meta = ball_review.make_number_board(_dir(job), _video_path(job), _config_from_params(params),
                                                      n_frames=min(max(lignes, 1), 8), k=min(max(cases, 2), 14),
                                                      seed=graine * 1000 + i + job_id * 7919)
            if jpg is None:
                continue
            name = f"n{job_id}_g{graine}_{i}"
            (out / f"{name}.jpg").write_bytes(jpg)
            (out / f"{name}.json").write_text(json.dumps(meta), encoding="utf-8")
            made.append(name)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=traceback.format_exc()[-1500:]) from exc
    return {"planches": made}


@router.post("/tracking-3d/jobs/{job_id}/planche-numeros-avis")
async def number_board_answers(job_id: int, request: Request, db: Session = Depends(get_db)):
    """{"planche": nom, "lignes": [["7","?","-","12"], …]}"""
    from tracking3d import ball_review
    job = _job(db, _user(request, db), job_id)
    body = await request.json()
    name = "".join(ch for ch in str(body.get("planche", "")) if ch.isalnum() or ch in "_-")
    f = Path(__file__).resolve().parent / "models" / "planches" / f"{name}.json"
    if not f.exists():
        raise HTTPException(status_code=404, detail="Planche inconnue.")
    meta = json.loads(f.read_text(encoding="utf-8"))
    return {"enregistres": ball_review.record_number_board(_dir(job), meta, body.get("lignes") or [])}


@router.get("/tracking-3d/evaluer-numeros")
def evaluate_numbers(request: Request, jobs: str, db: Session = Depends(get_db)):
    """Compare les variantes de lecture du numéro aux numéros lus à la main (numeros_avis.jsonl)."""
    import copy
    import traceback
    from collections import defaultdict
    from tracking3d import ball_learn
    from tracking3d.ball_review import _read
    from tracking3d.ocr import read_number_variants
    user = _user(request, db)
    score = defaultdict(lambda: [0, 0, 0])      # juste, faux, rien
    details = []
    try:
        for jid in [int(x) for x in jobs.split(",") if x.strip().isdigit()]:
            job = _job(db, user, jid)
            f = _dir(job) / "numeros_avis.jsonl"
            if not f.exists():
                continue
            cfg = _config_from_params(json.loads(job.params_json or "{}"))
            _, k1, _ = ball_learn.job_context(_dir(job), copy.deepcopy(cfg))
            for line in f.read_text(encoding="utf-8").splitlines():
                a = json.loads(line)
                if not isinstance(a.get("numero"), int):
                    continue
                img, _, _ = _read(_video_path(job), a["frame"], k1)
                if img is None:
                    continue
                res = read_number_variants(img, a["u"], a["v"], a["r"])
                for k, r in res.items():
                    score[k][0 if (r and r[0] == a["numero"]) else (1 if r else 2)] += 1
                details.append({"job": jid, "frame": a["frame"], "vrai": a["numero"],
                                "lu": {k: (r[0] if r else None) for k, r in res.items()}})
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=traceback.format_exc()[-1500:]) from exc
    return {"score": {k: {"juste": v[0], "faux": v[1], "rien": v[2]} for k, v in score.items()}, "details": details}


@router.post("/tracking-3d/jobs/{job_id}/planches-joueuses")
def player_boards(job_id: int, request: Request, nb: int = 2, lignes: int = 6, cases: int = 10, debut: int = 0,
                  db: Session = Depends(get_db)):
    """Planches « une ligne = une joueuse suivie » pour lire son numéro (models/planches/)."""
    import traceback
    from tracking3d import num_learn
    job = _job(db, _user(request, db), job_id)
    params = json.loads(job.params_json or "{}")
    out = _boards_dir()
    out.mkdir(parents=True, exist_ok=True)
    made = []
    try:
        for i in range(min(max(nb, 1), 10)):
            jpg, meta = num_learn.make_player_board(_dir(job), _video_path(job), _config_from_params(params),
                                                    n_players=min(max(lignes, 1), 8), k=min(max(cases, 2), 14),
                                                    offset=debut + i * lignes)
            if jpg is None:
                continue
            name = f"p{job_id}_{debut + i * lignes}"
            (out / f"{name}.jpg").write_bytes(jpg)
            (out / f"{name}.json").write_text(json.dumps(meta), encoding="utf-8")
            made.append(name)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=traceback.format_exc()[-1500:]) from exc
    return {"planches": made}


@router.post("/tracking-3d/jobs/{job_id}/planche-joueuses-avis")
async def player_board_answers(job_id: int, request: Request, db: Session = Depends(get_db)):
    """{"planche": nom, "lignes": ["7", "?", "x", "12"]} : numéro lu pour chaque joueuse de la planche."""
    from tracking3d import num_learn
    job = _job(db, _user(request, db), job_id)
    body = await request.json()
    name = "".join(ch for ch in str(body.get("planche", "")) if ch.isalnum() or ch in "_-")
    f = Path(__file__).resolve().parent / "models" / "planches" / f"{name}.json"
    if not f.exists():
        raise HTTPException(status_code=404, detail="Planche inconnue.")
    meta = json.loads(f.read_text(encoding="utf-8"))
    rows = []
    for m, tok in zip(meta, body.get("lignes") or []):
        tok = str(tok).strip()
        num = int(tok) if tok.isdigit() else ("melange" if tok == "x" else None)
        rows.append({"id": m["id"], "equipe": m["equipe"], "numero": num, "crops": m["crops"]})
    return {"enregistres": num_learn.record(_dir(job), rows)}


@router.post("/tracking-3d/apprendre-numeros")
def learn_numbers(request: Request, jobs: str, par_joueuse: int = 30, db: Session = Depends(get_db)):
    """Lecteur appris des numéros : vignettes des joueuses dont le numéro a été lu (numeros_joueuses.jsonl),
    évaluation « joueuse retirée », puis modèle écrit dans models/numeros_lecteur.npz. Ensuite, numéro proposé
    pour chaque joueuse non lue de ces fichiers."""
    import copy
    import traceback
    import numpy as np
    from tracking3d import ball_learn, num_learn
    user = _user(request, db)
    try:
        samples, others = [], []
        for jid in [int(x) for x in jobs.split(",") if x.strip().isdigit()]:
            job = _job(db, user, jid)
            cfg = _config_from_params(json.loads(job.params_json or "{}"))
            track, k1, cfg2 = ball_learn.job_context(_dir(job), copy.deepcopy(cfg))
            by = num_learn.player_rows(_dir(job))
            labs = num_learn.labels(_dir(job))
            for pid, a in labs.items():
                if not isinstance(a.get("numero"), int) or pid not in by:
                    continue
                team = "A" if a.get("equipe") == cfg.team_a.name else "B"
                for c in num_learn.player_crops(_dir(job), _video_path(job), cfg2, by[pid], k=par_joueuse,
                                                track=track, k1=k1):
                    samples.append((c["img"], f"{team}{a['numero']}", f"{jid}:{pid}"))
            others.append((jid, job, cfg, cfg2, track, k1, by, labs))
        if len({s[2] for s in samples}) < 4:
            raise HTTPException(status_code=409, detail="Pas assez de joueuses lues.")
        lpo = num_learn.leave_player_out(samples)
        mes = [r for r in lpo if r[2] is not None or r[3] > 0]
        ok = sum(1 for r in lpo if r[2] == r[1])
        reader = num_learn.train(samples)
        reader.save(Path(__file__).resolve().parent / "models" / "numeros_lecteur.npz")
        props = []
        for jid, job, cfg, cfg2, track, k1, by, labs in others:
            for pid in sorted(by, key=lambda p: -len(by[p]))[:40]:
                if pid in labs:
                    continue
                team = "A" if by[pid][0]["equipe"] == cfg.team_a.name else "B"
                crops = num_learn.player_crops(_dir(job), _video_path(job), cfg2, by[pid], k=15, track=track, k1=k1)
                pred, conf = reader.predict_player([c["img"] for c in crops], team=team)
                props.append({"job": jid, "id": pid, "joueuse": by[pid][0]["joueuse"], "propose": pred,
                              "conf": round(conf, 3)})
        return {"vignettes": len(samples), "joueuses": len({s[2] for s in samples}),
                "joueuse_retiree": {"justes": ok, "total": len(lpo),
                                    "detail": [{"joueuse": r[0], "vrai": r[1], "lu": r[2], "conf": round(r[3], 3)} for r in lpo]},
                "propositions": props}
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=traceback.format_exc()[-1500:]) from exc


_NUM_HTML = r"""<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8"><title>Numéros des joueuses</title>
<style>
body{font-family:system-ui,sans-serif;margin:0;background:#0f1720;color:#e8eef4}
header{padding:10px 16px;background:#16212d;display:flex;gap:16px;align-items:center;flex-wrap:wrap}
#grid{display:flex;flex-wrap:wrap;gap:6px;justify-content:center;padding:10px}
#grid img{width:170px;height:170px;border-radius:6px;background:#000}
.bar{display:flex;gap:10px;justify-content:center;align-items:center;padding:10px;flex-wrap:wrap}
button{font-size:17px;padding:10px 16px;border:0;border-radius:8px;cursor:pointer;color:#fff}
input{font-size:22px;width:90px;padding:8px;border-radius:8px;border:0;text-align:center}
.ok{background:#1f9d55}.ko{background:#c0392b}.in{background:#64748b}.pr{background:#2563eb}
#msg{padding:4px 16px;color:#fbbf24;text-align:center;min-height:22px}
.k{opacity:.7;font-size:13px}
</style></head><body>
<header><b>Numéros des joueuses</b><span id="info"></span><span id="score"></span></header>
<div id="msg">Chargement…</div>
<div id="grid"></div>
<div class="bar">
<span>Numéro lu :</span><input id="num" inputmode="numeric" autocomplete="off">
<button class="ok" onclick="send(document.getElementById('num').value)">Valider <span class="k">(Entrée)</span></button>
<button class="pr" id="prop" onclick="send(cur.propose_num)" style="display:none"></button>
<button class="in" onclick="send('?')">Illisible <span class="k">(I)</span></button>
<button class="ko" onclick="send('x')">Plusieurs joueuses <span class="k">(X)</span></button>
</div>
<div style="text-align:center" class="k">Chaque ligne d'images = UNE joueuse suivie par le logiciel à différents moments du quart-temps.
Tape le numéro du bonnet s'il est lisible sur au moins une image. « Plusieurs joueuses » si les images montrent des bonnets différents.</div>
<script>
const JOBS = "__JOBS__".split(",").map(Number);
let cur = null, next = null, done = 0, ok = 0, busy = false;
async function fetchOne(){
  for (const j of JOBS){
    const r = await fetch(`/tracking-3d/jobs/${j}/joueuse-suivante`);
    if (r.status === 204) continue;
    if (!r.ok){ document.getElementById('msg').textContent = 'Erreur : ' + (await r.text()).slice(0,300); return null; }
    const d = await r.json(); d.job = j; return d;
  }
  return null;
}
async function show(){
  if (!next) next = await fetchOne();
  cur = next; next = null;
  if (!cur){ document.getElementById('msg').textContent = 'Plus de joueuse à lire. Merci !'; document.getElementById('grid').innerHTML=''; return; }
  document.getElementById('grid').innerHTML = cur.vignettes.map(v => `<img src="data:image/jpeg;base64,${v}">`).join('');
  document.getElementById('info').textContent = `${cur.titre} · piste ${cur.id} · ${cur.equipe}`;
  const p = document.getElementById('prop');
  if (cur.propose_num){ p.style.display=''; p.textContent = `Le logiciel propose ${cur.propose_num} : c'est juste`; } else p.style.display='none';
  document.getElementById('msg').textContent = cur.propose_num ? `Le logiciel pense que c'est le ${cur.propose_num}. Confirme ou tape le bon numéro.` : 'Le logiciel ne sait pas : tape le numéro si tu le lis.';
  const n = document.getElementById('num'); n.value=''; n.focus();
  busy = false;
  fetchOne().then(d => { if (!next) next = d; });
}
async function send(val){
  if (busy || !cur) return; busy = true;
  val = String(val ?? '').trim(); if (!val) { busy=false; return; }
  await fetch(`/tracking-3d/jobs/${cur.job}/joueuse-avis`, {method:'POST', headers:{'Content-Type':'application/json'},
    body: JSON.stringify({id: cur.id, equipe: cur.equipe, numero: val, propose: cur.propose_num, source: 'utilisateur'})});
  done++; if (cur.propose_num && val === String(cur.propose_num)) ok++;
  document.getElementById('score').textContent = `${done} joueuses lues · propositions justes : ${ok}`;
  if (next && next.job === cur.job && next.id === cur.id) next = null;
  show();
}
document.getElementById('num').addEventListener('keydown', e => { if (e.key==='Enter') send(e.target.value); });
document.addEventListener('keydown', e => { if (document.activeElement.id==='num') return; const m={i:'?',x:'x'}[e.key.toLowerCase()]; if (m) send(m); });
show();
</script></body></html>"""

_NUM_RESERVED: dict = {}


_DET_HTML = r"""<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8"><title>Joueuses reconnues</title>
<style>body{font-family:system-ui,sans-serif;margin:12px;background:#111;color:#eee}button{font-size:15px;margin:3px;padding:6px 12px;border-radius:6px;border:1px solid #666;background:#222;color:#eee;cursor:pointer}
button.on{background:#2a6;border-color:#2a6}#c{max-width:100%;cursor:crosshair;border:1px solid #444}.score{font-size:18px;margin:6px 0}small{color:#aaa}</style></head><body>
<h2>Joueuses reconnues par le logiciel</h2>
<div><small>Cercle blanc = Granville, noir = CNM, rouge = gardienne. <b>Clique sur un cercle faux</b> (écume, bras, mauvaise équipe…) : il devient rouge barré.
<b>Clique sur un bonnet oublié</b> après avoir choisi son équipe : une croix jaune apparaît. Puis « Valider ».</small></div>
<div>Bonnet oublié : <button id="bA" class="on" onclick="pick('A')">Blanc (Granville)</button><button id="bB" onclick="pick('B')">Foncé (CNM)</button><button id="bG" onclick="pick('GK')">Gardienne</button>
&nbsp; <button onclick="undo()">Annuler le dernier clic</button> <button onclick="send()" style="background:#264">Valider et image suivante</button></div>
<div class="score" id="sc">Chargement…</div><canvas id="c"></canvas>
<script>
const JOB=__JOB__;let D=null,img=new Image(),team='A',miss=[],hist=[];const cv=document.getElementById('c'),cx=cv.getContext('2d');
function pick(t){team=t;for(const [k,id] of [['A','bA'],['B','bB'],['GK','bG']])document.getElementById(id).className=k==t?'on':'';}
function draw(){cx.drawImage(img,0,0);for(const d of D.dets){cx.lineWidth=3;cx.strokeStyle=d.cls=='GK'?'#f22':d.cls=='A'?'#fff':'#000';cx.beginPath();cx.arc(d.u,d.v,Math.max(8,d.r*1.3),0,7);cx.stroke();
if(d.faux){cx.strokeStyle='#f00';cx.lineWidth=4;cx.beginPath();cx.moveTo(d.u-12,d.v-12);cx.lineTo(d.u+12,d.v+12);cx.stroke();}}
for(const m of miss){cx.strokeStyle='#ff0';cx.lineWidth=3;cx.beginPath();cx.moveTo(m.u-10,m.v);cx.lineTo(m.u+10,m.v);cx.moveTo(m.u,m.v-10);cx.lineTo(m.u,m.v+10);cx.stroke();cx.fillStyle='#ff0';cx.font='13px sans-serif';cx.fillText(m.label=='GK'?'G':m.label,m.u+8,m.v-8);}}
cv.onclick=e=>{const r=cv.getBoundingClientRect(),u=(e.clientX-r.left)*cv.width/r.width,v=(e.clientY-r.top)*cv.height/r.height;
let hit=D.dets.find(d=>Math.hypot(d.u-u,d.v-v)<Math.max(10,d.r*1.4));if(hit){hit.faux=!hit.faux;hist.push(['d',hit]);}else{const m={u,v,label:team};miss.push(m);hist.push(['m',m]);}draw();};
function undo(){const h=hist.pop();if(!h)return;if(h[0]=='d')h[1].faux=!h[1].faux;else miss.splice(miss.indexOf(h[1]),1);draw();}
async function load(){document.getElementById('sc').textContent='Image suivante…';const r=await fetch('/tracking-3d/jobs/'+JOB+'/joueuses-image');if(!r.ok){document.getElementById('sc').textContent='Erreur '+r.status;return;}
D=await r.json();miss=[];hist=[];img.onload=()=>{cv.width=img.width;cv.height=img.height;draw();show();};img.src='data:image/jpeg;base64,'+D.img;}
function show(){const s=D.bilan;document.getElementById('sc').innerHTML=s.images?`Jusqu'ici (${s.images} images) : <b>${s.justes_pct}%</b> des cercles sont justes · <b>${s.trouves_pct}%</b> des bonnets visibles sont trouvés`:'Première image : vérifie chaque cercle, puis clique sur les bonnets oubliés.';}
async function send(){const body={frame:D.frame,scale:D.scale,dets:D.dets.map(d=>({u:d.u,v:d.v,r:d.r,cls:d.cls,p:d.p,faux:!!d.faux})),oublies:miss};
await fetch('/tracking-3d/jobs/'+JOB+'/joueuses-avis',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});load();}
load();</script></body></html>"""


@router.get("/tracking-3d/joueuses-verif", response_class=HTMLResponse)
def players_check_page(request: Request, job: int, db: Session = Depends(get_db)):
    """R44 : page de test de la reconnaissance des joueuses (cercles faux, bonnets oubliés)."""
    _job(db, _user(request, db), job)
    return HTMLResponse(_DET_HTML.replace("__JOB__", str(int(job))))


def _players_check_score(job_dir):
    f = Path(job_dir) / "joueuses_avis.jsonl"
    ok = bad = miss = n = 0
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            try:
                a = json.loads(line)
            except ValueError:
                continue
            n += 1
            ok += sum(not d["faux"] for d in a["dets"])
            bad += sum(bool(d["faux"]) for d in a["dets"])
            miss += len(a["oublies"])
    return {"images": n, "justes_pct": round(100 * ok / max(1, ok + bad)), "trouves_pct": round(100 * ok / max(1, ok + miss)),
            "justes": ok, "faux": bad, "oublies": miss}


_TEST_HTML = r"""<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8"><title>Test complet AquaMetric</title>
<style>body{font-family:system-ui,sans-serif;margin:10px;background:#111;color:#eee}button{font-size:14px;margin:2px;padding:5px 10px;border-radius:6px;border:1px solid #666;background:#222;color:#eee;cursor:pointer}
button.on{background:#2a6;border-color:#2a6}#c{max-width:100%;cursor:crosshair;border:1px solid #444}.row{margin:4px 0}small{color:#aaa}#sc{font-size:16px;margin:6px 0}
input{font-size:15px;width:60px}</style></head><body>
<h2>Test complet : calibration, ballon, bonnets, équipes, numéros</h2>
<div class="row"><small>Lignes jaunes = bassin calculé (bords, 2 m, 5 m, 6 m, milieu, lignes de but). Cercle blanc = Granville (B), noir = CNM (N), rouge = gardienne, anneau jaune = ballon.<br>
<b>Clic sur un cercle</b> : il est sélectionné (cercle épais). Puis bouton <b>Faux</b> (touche F), <b>Mauvaise équipe</b> (touche E) ou <b>Juste</b> (touche J), et/ou tape son numéro puis Entrée.<br>
<b>Clic ailleurs</b> : bonnet oublié de l'équipe choisie. Un numéro déjà affiché vient du suivi (numéro lu sur la joueuse à un autre moment) : corrige-le s'il est faux.</small></div>
<div class="row">Bonnet oublié : <button id="bA" class="on" onclick="pick('A')">Blanc</button><button id="bB" onclick="pick('B')">Noir</button><button id="bG" onclick="pick('GK')">Gardienne</button>
<br>Cercle sélectionné : <button onclick="etat('faux')">Faux (F)</button><button onclick="etat('equipe')">Mauvaise équipe (E)</button><button onclick="etat('juste')">Juste (J)</button>
 numéro : <input id="num" placeholder="n°" onkeydown="if(event.key=='Enter'){setNum();event.preventDefault();}"> <button onclick="setNum()">OK</button> <button onclick="undo()">Annuler</button></div>
<div class="row">Lignes du bassin : <button id="c_ok" onclick="cal('juste')">justes</button><button id="c_dec" onclick="cal('decalees')">un peu décalées</button><button id="c_faux" onclick="cal('fausses')">fausses</button>
&nbsp; Ballon : <button id="b_ok" onclick="bal('juste')">bien placé</button><button id="b_faux" onclick="bal('faux')">mal placé / pas un ballon</button><button id="b_oub" onclick="bal('oublie')">ballon visible non trouvé</button><button id="b_none" onclick="bal('aucun')">pas de ballon visible</button>
&nbsp; <button onclick="send()" style="background:#264">Valider et image suivante</button></div>
<div id="sc">Chargement…</div><canvas id="c"></canvas>
<script>
const JOB=__JOB__;let D=null,img=new Image(),team='A',miss=[],hist=[],sel=null,calv=null,balv=null;const cv=document.getElementById('c'),cx=cv.getContext('2d');
const COL={A:'#fff',B:'#000',GK:'#f22'},LET={A:'B',B:'N',GK:'G'};
function pick(t){team=t;for(const [k,id] of [['A','bA'],['B','bB'],['GK','bG']])document.getElementById(id).className=k==t?'on':'';}
function cal(v){calv=v;for(const [k,id] of [['juste','c_ok'],['decalees','c_dec'],['fausses','c_faux']])document.getElementById(id).className=k==v?'on':'';}
function bal(v){balv=v;for(const [k,id] of [['juste','b_ok'],['faux','b_faux'],['oublie','b_oub'],['aucun','b_none']])document.getElementById(id).className=k==v?'on':'';}
function draw(){cx.drawImage(img,0,0);cx.lineWidth=1.5;cx.strokeStyle='rgba(255,230,0,.8)';
for(const L of D.lignes){cx.beginPath();L.forEach((p,i)=>i?cx.lineTo(p[0],p[1]):cx.moveTo(p[0],p[1]));cx.stroke();}
for(const b of D.ballons){cx.strokeStyle='#ff0';cx.lineWidth=3;cx.beginPath();cx.arc(b.u,b.v,Math.max(9,b.r*1.6),0,7);cx.stroke();}
for(const d of D.dets){const r=Math.max(8,d.r*1.3);cx.lineWidth=d===sel?5:3;cx.strokeStyle=d.etat=='equipe'?'#f90':COL[d.cls];cx.beginPath();cx.arc(d.u,d.v,r,0,7);cx.stroke();
if(d.etat=='faux'){cx.strokeStyle='#f00';cx.lineWidth=4;cx.beginPath();cx.moveTo(d.u-12,d.v-12);cx.lineTo(d.u+12,d.v+12);cx.stroke();}
cx.fillStyle='#ff0';cx.font='bold 14px sans-serif';cx.fillText((d.cls=='GK'?'G':LET[d.cls])+(d.numero||'?'),d.u+r+2,d.v-4);}
for(const m of miss){cx.strokeStyle='#ff0';cx.lineWidth=3;cx.beginPath();cx.moveTo(m.u-10,m.v);cx.lineTo(m.u+10,m.v);cx.moveTo(m.u,m.v-10);cx.lineTo(m.u,m.v+10);cx.stroke();cx.fillStyle='#ff0';cx.fillText(LET[m.label],m.u+8,m.v-8);}}
cv.onclick=e=>{const r=cv.getBoundingClientRect(),u=(e.clientX-r.left)*cv.width/r.width,v=(e.clientY-r.top)*cv.height/r.height;
let hit=D.dets.find(d=>Math.hypot(d.u-u,d.v-v)<Math.max(10,d.r*1.4));
if(hit){sel=hit;document.getElementById('num').value=hit.numero||'';}
else{const m={u,v,label:team};miss.push(m);hist.push(['m',m]);}draw();};
function etat(v){if(!sel)return;hist.push(['d',sel,sel.etat]);sel.etat=v;draw();}
document.addEventListener('keydown',e=>{if(e.target.tagName=='INPUT')return;const k=e.key.toLowerCase();if(k=='f')etat('faux');else if(k=='e')etat('equipe');else if(k=='j')etat('juste');});
function setNum(){if(!sel)return;const v=document.getElementById('num').value.trim();hist.push(['n',sel,sel.numero]);sel.numero=v?parseInt(v):null;draw();}
function undo(){const h=hist.pop();if(!h)return;if(h[0]=='d')h[1].etat=h[2];else if(h[0]=='n')h[1].numero=h[2];else miss.splice(miss.indexOf(h[1]),1);draw();}
async function load(){document.getElementById('sc').textContent='Image suivante…';const r=await fetch('/tracking-3d/jobs/'+JOB+'/test-image');if(!r.ok){document.getElementById('sc').textContent='Erreur '+r.status;return;}
D=await r.json();D.dets.forEach(d=>{d.etat='juste';d.numero=d.numero_suivi||null;});miss=[];hist=[];sel=null;cal(null);bal(null);img.onload=()=>{cv.width=img.width;cv.height=img.height;draw();show();};img.src='data:image/jpeg;base64,'+D.img;}
function show(){const s=D.bilan;document.getElementById('sc').innerHTML=s.images?`Jusqu'ici (${s.images} images) : cercles justes <b>${s.justes_pct}%</b> · bonnets trouvés <b>${s.trouves_pct}%</b> · bonne équipe <b>${s.equipe_pct}%</b> · lignes justes <b>${s.lignes_pct}%</b> · ballon juste <b>${s.ballon_pct}%</b> · numéros saisis ${s.numeros}`:'Première image : juge les lignes, le ballon, chaque cercle, puis valide.';}
async function send(){const body={frame:D.frame,scale:D.scale,lignes:calv,ballon:balv,dets:D.dets.map(d=>({u:d.u,v:d.v,r:d.r,cls:d.cls,p:d.p,faux:d.etat=='faux',mauvaise_equipe:d.etat=='equipe',numero:d.numero})),oublies:miss};
await fetch('/tracking-3d/jobs/'+JOB+'/test-avis',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});load();}
load();</script></body></html>"""


@router.get("/tracking-3d/test-complet", response_class=HTMLResponse)
def full_test_page(request: Request, job: int, db: Session = Depends(get_db)):
    """R48 : page de test de tout ce que le logiciel reconnaît sur une image (lignes du bassin, ballon, bonnets,
    équipes, numéros saisis par l'utilisatrice)."""
    _job(db, _user(request, db), job)
    return HTMLResponse(_TEST_HTML.replace("__JOB__", str(int(job))))


def _full_test_score(job_dir):
    f = Path(job_dir) / "test_complet.jsonl"
    ok = bad = miss = n = team_bad = nums = 0
    cal = {"juste": 0, "decalees": 0, "fausses": 0}
    ball = {"juste": 0, "faux": 0, "oublie": 0, "aucun": 0}
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            try:
                a = json.loads(line)
            except ValueError:
                continue
            n += 1
            for d in a["dets"]:
                if d.get("faux"):
                    bad += 1
                else:
                    ok += 1
                    team_bad += bool(d.get("mauvaise_equipe"))
                nums += d.get("numero") is not None
            miss += len(a["oublies"])
            if a.get("lignes") in cal:
                cal[a["lignes"]] += 1
            if a.get("ballon") in ball:
                ball[a["ballon"]] += 1
    nb = ball["juste"] + ball["faux"] + ball["oublie"]
    return {"images": n, "justes_pct": round(100 * ok / max(1, ok + bad)), "trouves_pct": round(100 * ok / max(1, ok + miss)),
            "equipe_pct": round(100 * (ok - team_bad) / max(1, ok)), "lignes_pct": round(100 * cal["juste"] / max(1, sum(cal.values()))),
            "ballon_pct": round(100 * ball["juste"] / max(1, nb)), "numeros": nums, "lignes": cal, "ballon": ball,
            "justes": ok, "faux": bad, "oublies": miss, "mauvaise_equipe": team_bad}


@router.get("/tracking-3d/jobs/{job_id}/test-image")
def full_test_image(job_id: int, request: Request, frame: int = -1, db: Session = Depends(get_db)):
    import base64
    import copy
    import random
    import cv2
    import numpy as np
    from dataclasses import replace as _rep
    from tracking3d import ball_learn, cap_learn
    from tracking3d.ball_review import _read
    from tracking3d.detect import Detector
    from tracking3d.world_fit import goal_lines
    job = _job(db, _user(request, db), job_id)
    params = json.loads(job.params_json or "{}")
    track, k1, cfg = ball_learn.job_context(_dir(job), copy.deepcopy(_config_from_params(params)))
    _, fps, total = _read(_video_path(job), 0, k1)
    sorter = cap_learn.load_sorter(_dir(job))
    bs = ball_learn.load_sorter(ball_learn.choose_model(_dir(job), params.get("ball_color", "jaune")))
    L, W = cfg.pool.length, cfg.pool.width
    # R49 : dans le repère du terrain (GoalFrameTrack), x = 0 EST déjà la ligne de but : ne pas rajouter le
    # décalage (les lignes étaient tracées 0,82 m trop loin) ; les bords de l'eau sont à -dx et Lw - dx
    dx = float(getattr(track, "dx", 0.0))
    Lw = float(params.get("pool_length", 25)) if dx else L
    g0, g1 = (0.0, L) if dx else goal_lines(track, L)
    xs = [-dx, Lw - dx, g0, g1, g0 + 2, g0 + 5, g0 + 6, (g0 + g1) / 2, g1 - 6, g1 - 5, g1 - 2]
    # R48 : identités du suivi (dernière analyse) : une joueuse dont le numéro a été lu une fois le porte à
    # chaque image où le suivi la retrouve
    import csv as _csv
    by_fr = {}
    tf = _dir(job) / "resultats" / "trajectoires.csv"
    if tf.exists():
        with open(tf, encoding="utf-8") as fh:
            for r in _csv.DictReader(fh):
                if r.get("present", "1") in ("1", "True", "true", ""):
                    by_fr.setdefault(int(r["frame"]), []).append(r)
    frames_tr = sorted(by_fr)
    for _try in range(6):
        fr = random.choice(frames_tr) if frames_tr else random.randint(int(0.02 * total), max(1, int(0.98 * total)))
        if frame >= 0:
            fr = frame
        img, _, _ = _read(_video_path(job), fr, k1)
        if img is None:
            continue
        cam = track.camera_at(fr / fps)
        det = Detector(cam, cfg)
        det.cap_sorter = sorter
        dets, balls = det.detect_raw(img)
        ident = {}
        for r in by_fr.get(fr, []):
            try:
                uv = cam.project(np.array([[float(r["x_m"]), float(r["y_m"]), cfg.cap_height_m]])).reshape(-1)
            except (KeyError, ValueError):
                continue
            if not np.all(np.isfinite(uv)):
                continue
            j = min(range(len(dets)), key=lambda i: np.hypot(dets[i].u - uv[0], dets[i].v - uv[1]), default=None)
            if j is not None and np.hypot(dets[j].u - uv[0], dets[j].v - uv[1]) < 3 * max(dets[j].r_px, 8):
                num = "".join(ch for ch in str(r.get("joueuse", "")) if ch.isdigit())
                if num and str(r.get("joueuse", ""))[-1:].isdigit() and "?" not in str(r.get("joueuse", "")):
                    ident[j] = int(num)
        sure = []
        if balls and bs is not None:
            try:
                ps = bs.score(img, balls, [ball_learn.ball_radius(cam, cfg, b) for b in balls])
                scored = [_rep(b, score=p) for b, p in zip(balls, ps)]
                dets = Detector.drop_caps_on_ball(dets, scored)
                sure = sorted([b for b in scored if b.score >= 0.8], key=lambda b: -b.score)[:1]
            except Exception:  # noqa: BLE001
                pass
        s = 1280 / img.shape[1]
        H, Wi = img.shape[:2]
        lines, names = [], []
        segs = [[(x, 0.0), (x, W)] for x in xs] + [[(-dx, y), (Lw - dx, y)] for y in (0.0, W)]
        nm = ["bord 0", f"bord {Lw:g}", "but G", "but D", "2 m G", "5 m G", "6 m G", "milieu", "6 m D", "5 m D", "2 m D",
              "côté caméra", "côté opposé"]
        for k_, ((xa, ya), (xb, yb)) in enumerate(segs):
            pts = np.c_[np.linspace(xa, xb, 40), np.linspace(ya, yb, 40), np.zeros(40)]
            Xc = pts @ cam.R.T + cam.t
            uv = cam.project(pts)
            ok = (Xc[:, 2] > 0) & np.all(np.isfinite(uv), 1) & (np.abs(uv[:, 0]) < 3 * Wi) & (np.abs(uv[:, 1]) < 3 * H)
            if ok.sum() >= 2:
                lines.append([[float(u * s), float(v * s)] for u, v in uv[ok]])
                names.append(nm[k_])
        small = cv2.resize(img, (1280, int(H * s)), interpolation=cv2.INTER_AREA)
        ok, jpg = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 88])
        return {"frame": fr, "scale": s, "img": base64.b64encode(jpg.tobytes()).decode(), "lignes": lines,
                "noms_lignes": names, "buts_m": [g0, g1],
                "ballons": [{"u": b.u * s, "v": b.v * s, "r": b.r_px * s, "p": round(float(b.score), 3)} for b in sure],
                "dets": [{"u": d.u * s, "v": d.v * s, "r": d.r_px * s, "cls": d.cls, "p": round(float(d.score), 3),
                          "numero_suivi": ident.get(i)} for i, d in enumerate(dets)],
                "bilan": _full_test_score(_dir(job))}
    raise HTTPException(status_code=500, detail="Image illisible.")


@router.post("/tracking-3d/jobs/{job_id}/test-avis")
async def full_test_answer(job_id: int, request: Request, db: Session = Depends(get_db)):
    import time as _time
    job = _job(db, _user(request, db), job_id)
    b = await request.json()
    s = float(b.get("scale") or 1.0)
    row = {"frame": int(b["frame"]), "quand": _time.strftime("%Y-%m-%d %H:%M:%S"), "lignes": b.get("lignes"),
           "ballon": b.get("ballon"),
           "dets": [{"u": d["u"] / s, "v": d["v"] / s, "r": d["r"] / s, "cls": d["cls"], "p": d.get("p"),
                     "faux": bool(d.get("faux")), "mauvaise_equipe": bool(d.get("mauvaise_equipe")),
                     "numero": d.get("numero") if isinstance(d.get("numero"), int) else None} for d in b.get("dets", [])],
           "oublies": [{"u": m["u"] / s, "v": m["v"] / s, "label": m["label"]} for m in b.get("oublies", [])
                       if m.get("label") in ("A", "B", "GK")]}
    with open(_dir(job) / "test_complet.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    return _full_test_score(_dir(job))


@router.get("/tracking-3d/jobs/{job_id}/joueuses-image")
def players_check_image(job_id: int, request: Request, db: Session = Depends(get_db)):
    """Une image du quart-temps au hasard et les bonnets reconnus (coordonnées à l'échelle de l'image envoyée)."""
    import base64
    import copy
    import random
    import cv2
    from tracking3d import ball_learn, cap_learn
    from tracking3d.ball_review import _read
    from tracking3d.detect import Detector
    job = _job(db, _user(request, db), job_id)
    params = json.loads(job.params_json or "{}")
    track, k1, cfg = ball_learn.job_context(_dir(job), copy.deepcopy(_config_from_params(params)))
    _, fps, total = _read(_video_path(job), 0, k1)
    sorter = cap_learn.load_sorter(_dir(job))
    for _try in range(6):
        fr = random.randint(int(0.02 * total), max(1, int(0.98 * total)))
        img, _, _ = _read(_video_path(job), fr, k1)
        if img is None:
            continue
        det = Detector(track.camera_at(fr / fps), cfg)
        det.cap_sorter = sorter
        dets, balls = det.detect_raw(img)
        bs = ball_learn.load_sorter(ball_learn.choose_model(_dir(job), params.get("ball_color", "jaune")))
        if balls and bs is not None:       # R48 : pas de bonnet sur le ballon (comme pendant l'analyse)
            try:
                from dataclasses import replace as _rep
                ps = bs.score(img, balls, [ball_learn.ball_radius(det.cam, cfg, b) for b in balls])
                dets = Detector.drop_caps_on_ball(dets, [_rep(b, score=p) for b, p in zip(balls, ps)])
            except Exception:  # noqa: BLE001
                pass
        s = 1280 / img.shape[1]
        small = cv2.resize(img, (1280, int(img.shape[0] * s)), interpolation=cv2.INTER_AREA)
        ok, jpg = cv2.imencode(".jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 88])
        return {"frame": fr, "scale": s, "img": base64.b64encode(jpg.tobytes()).decode(),
                "dets": [{"u": d.u * s, "v": d.v * s, "r": d.r_px * s, "cls": d.cls, "p": round(float(d.score), 3)} for d in dets],
                "bilan": _players_check_score(_dir(job))}
    raise HTTPException(status_code=500, detail="Image illisible.")


@router.post("/tracking-3d/jobs/{job_id}/joueuses-avis")
async def players_check_answer(job_id: int, request: Request, db: Session = Depends(get_db)):
    """Réponses de la page de test : enregistrées (coordonnées ramenées à l'image d'origine) pour l'apprentissage."""
    import time as _time
    job = _job(db, _user(request, db), job_id)
    b = await request.json()
    s = float(b.get("scale") or 1.0)
    row = {"frame": int(b["frame"]), "quand": _time.strftime("%Y-%m-%d %H:%M:%S"), "source": "utilisateur",
           "dets": [{"u": d["u"] / s, "v": d["v"] / s, "r": d["r"] / s, "cls": d["cls"], "p": d.get("p"), "faux": bool(d.get("faux"))}
                    for d in b.get("dets", [])],
           "oublies": [{"u": m["u"] / s, "v": m["v"] / s, "label": m["label"]} for m in b.get("oublies", [])
                       if m.get("label") in ("A", "B", "GK")]}
    with open(_dir(job) / "joueuses_avis.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")
    return _players_check_score(_dir(job))


@router.get("/tracking-3d/numeros-verif", response_class=HTMLResponse)
def numbers_page(request: Request, jobs: str, db: Session = Depends(get_db)):
    """Page interactive : lire le numéro de chaque joueuse suivie (une ligne d'images = une piste)."""
    user = _user(request, db)
    ids = [int(x) for x in jobs.split(",") if x.strip().isdigit()]
    for jid in ids:
        _job(db, user, jid)
    return HTMLResponse(_NUM_HTML.replace("__JOBS__", ",".join(map(str, ids))))


@router.get("/tracking-3d/jobs/{job_id}/joueuse-suivante")
def next_player(job_id: int, request: Request, db: Session = Depends(get_db)):
    """Prochaine joueuse suivie non lue (pistes les plus longues d'abord) : 10 vignettes du bonnet (JPEG base64)
    et la proposition du lecteur appris s'il existe."""
    import base64
    import copy
    import time as _t
    import traceback
    import cv2
    from tracking3d import ball_learn, num_learn
    job = _job(db, _user(request, db), job_id)
    d = _dir(job)
    try:
        cfg = _config_from_params(json.loads(job.params_json or "{}"))
        by = num_learn.player_rows(d)
        done = num_learn.labels(d)
        now = _t.time()
        res = _NUM_RESERVED.setdefault(job_id, {})
        for k in [k for k, v in res.items() if now - v > 300]:
            res.pop(k)
        # R45 : d'abord les pistes d'une joueuse de l'effectif dont le numéro n'est pas encore connu (une joueuse =
        # plusieurs pistes : on ne redemande pas une joueuse déjà lue). Gardiennes : 1 ou 13 (remplacement possible)
        slot_of, slot_num = {}, {}
        eff = d / "resultats" / "effectif.json"
        if eff.exists():
            comp = json.loads(eff.read_text(encoding="utf-8")).get("composition", {})
            for lab, pids in comp.items():
                for q in pids:
                    slot_of[str(q)] = lab
                    if isinstance(done.get(str(q), {}).get("numero"), int):
                        slot_num[lab] = True
        cand = [p for p in by if p not in done and p not in res and len(by[p]) >= 40]
        order = sorted(cand, key=lambda p: (slot_of.get(p) is None, slot_num.get(slot_of.get(p), False), -len(by[p])))
        if not order:
            return Response(status_code=204)
        track, k1, cfg2 = ball_learn.job_context(d, copy.deepcopy(cfg))
        crops, pid = [], None
        for pid in order[:6]:                     # pistes sans vue exploitable (bord d'image) : on passe
            res[pid] = now
            crops = num_learn.player_crops(d, _video_path(job), cfg2, by[pid], k=10, size=128, track=track, k1=k1)
            if len(crops) >= 3:
                break
            num_learn.record(d, [{"id": pid, "equipe": by[pid][0]["equipe"], "numero": None, "source": "sans_vue"}])
        if len(crops) < 3:
            return Response(status_code=204)
        team = "A" if by[pid][0]["equipe"] == cfg.team_a.name else "B"
        prop = None
        mp = Path(__file__).resolve().parent / "models" / "numeros_lecteur.npz"
        if mp.exists() and crops:
            try:
                k_, conf = num_learn.NumberReader.load(mp).predict_player([c["img"] for c in crops], team=team)
                prop = int(k_[1:]) if k_ else None
            except Exception:  # noqa: BLE001
                prop = None
        vign = [base64.b64encode(cv2.imencode(".jpg", c["img"], [cv2.IMWRITE_JPEG_QUALITY, 88])[1].tobytes()).decode()
                for c in crops]
        return {"id": pid, "joueuse": by[pid][0]["joueuse"], "equipe": by[pid][0]["equipe"], "titre": job.title or "",
                "vignettes": vign, "propose_num": prop,
                "crops": [{k: c[k] for k in ("frame", "u", "v", "r")} for c in crops]}
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=traceback.format_exc()[-1500:]) from exc


@router.post("/tracking-3d/jobs/{job_id}/joueuse-avis")
async def player_answer(job_id: int, request: Request, db: Session = Depends(get_db)):
    from tracking3d import num_learn
    job = _job(db, _user(request, db), job_id)
    b = await request.json()
    tok = str(b.get("numero", "")).strip()
    num = int(tok) if tok.isdigit() else ("melange" if tok.lower() == "x" else None)
    _NUM_RESERVED.get(job_id, {}).pop(str(b.get("id")), None)
    n = num_learn.record(_dir(job), [{"id": str(b.get("id")), "equipe": b.get("equipe"), "numero": num,
                                      "propose": b.get("propose"), "source": b.get("source", "")}])
    try:
        num_learn.freeze_labels(_dir(job))      # ancres : la lecture survit à une nouvelle analyse
    except Exception:  # noqa: BLE001
        pass
    return {"enregistres": n}


@router.post("/tracking-3d/jobs/{job_id}/figer-numeros")
def freeze_numbers(job_id: int, request: Request, db: Session = Depends(get_db)):
    """Ajoute des ancres (image, position) aux numéros lus, pour les reporter après une nouvelle analyse."""
    from tracking3d import num_learn
    job = _job(db, _user(request, db), job_id)
    n = num_learn.freeze_labels(_dir(job))
    lab = num_learn._raw_labels(_dir(job))
    return {"ancres_ajoutees": n, "lectures": len(lab),
            "numeros": sorted({(a.get("equipe"), a.get("numero")) for a in lab.values() if isinstance(a.get("numero"), int)},
                              key=str),
            "melange": sum(a.get("numero") == "melange" for a in lab.values()),
            "illisibles": sum(a.get("numero") is None for a in lab.values())}


@router.post("/tracking-3d/jobs/{job_id}/planches-vues")
def views_boards(job_id: int, request: Request, nb: int = 2, db: Session = Depends(get_db)):
    """Planches des pistes au numéro connu : le relecteur indique les vues où le numéro se lit."""
    import traceback
    from tracking3d import num_learn
    job = _job(db, _user(request, db), job_id)
    params = json.loads(job.params_json or "{}")
    out = _boards_dir()
    out.mkdir(parents=True, exist_ok=True)
    made = []
    try:
        jpg, meta = num_learn.make_views_board(_dir(job), _video_path(job), _config_from_params(params),
                                               n_players=6 * min(max(nb, 1), 4))
        if jpg is not None:
            # une seule image (plusieurs planches = plusieurs blocs de 6 lignes), méta commune
            name = f"v{job_id}_{int(time.time())}"
            (out / f"{name}.jpg").write_bytes(jpg)
            (out / f"{name}.json").write_text(json.dumps(meta), encoding="utf-8")
            made.append(name)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=traceback.format_exc()[-1500:]) from exc
    return {"planches": made}


@router.post("/tracking-3d/jobs/{job_id}/planche-vues-avis")
async def views_board_answers(job_id: int, request: Request, db: Session = Depends(get_db)):
    from tracking3d import num_learn
    job = _job(db, _user(request, db), job_id)
    body = await request.json()
    name = "".join(ch for ch in str(body.get("planche", "")) if ch.isalnum() or ch in "_-")
    f = Path(__file__).resolve().parent / "models" / "planches" / f"{name}.json"
    if not f.exists():
        raise HTTPException(status_code=404, detail="Planche inconnue.")
    return {"enregistres": num_learn.record_views(_dir(job), json.loads(f.read_text(encoding="utf-8")),
                                                  body.get("lignes") or [])}


@router.post("/tracking-3d/exporter-vues")
def export_views_route(request: Request, jobs: str, db: Session = Depends(get_db)):
    """Exporte les vues étiquetées (models/numeros_vues.npz) pour l'entraînement du lecteur."""
    import numpy as np
    from tracking3d import num_learn
    user = _user(request, db)
    Xs, ys, gs = [], [], []
    for jid in [int(x) for x in jobs.split(",") if x.strip().isdigit()]:
        job = _job(db, user, jid)
        X, y, g = num_learn.export_views(_dir(job), _video_path(job),
                                         _config_from_params(json.loads(job.params_json or "{}")))
        if len(y):
            Xs.append(X); ys.append(y); gs.append(np.array([f"{jid}:{v}" for v in g]))
    out = Path(__file__).resolve().parent / "models" / "numeros_vues.npz"
    np.savez_compressed(out, X=np.concatenate(Xs), y=np.concatenate(ys), g=np.concatenate(gs))
    return {"vues": int(sum(len(y) for y in ys)), "lisibles": int(sum((y > 0).sum() for y in ys))}


@router.get("/tracking-3d/fichier-modele/{nom}")
def model_file(nom: str, request: Request, db: Session = Depends(get_db)):
    """Télécharge un fichier de models/ (jeux d'apprentissage) pour l'entraînement hors application."""
    _user(request, db)
    nom = "".join(ch for ch in nom if ch.isalnum() or ch in "._-")
    f = Path(__file__).resolve().parent / "models" / nom
    if not f.is_file() or not nom.endswith(".npz"):
        raise HTTPException(status_code=404, detail="Fichier introuvable.")
    return Response(content=f.read_bytes(), media_type="application/octet-stream")


@router.get("/tracking-3d/jobs/{job_id}/ballon-test")
def ball_detector_test(job_id: int, request: Request, n: int = 40, debut: float = 30.0, fin: float = 600.0,
                       db: Session = Depends(get_db)):
    """Compare, sur n images du fichier, le détecteur de ballon par couleur et le réseau appris (R38)."""
    from tracking3d import ball_yolo
    from tracking3d.calib_check import load_track
    from tracking3d.detect import Detector
    from tracking3d.video import open_video
    from tracking3d.world_fit import track_k1, undistort_image
    import numpy as np
    job = _job(db, _user(request, db), job_id)
    tf = _dir(job) / "camera_track.json"
    track = load_track(json.loads(tf.read_text(encoding="utf-8")))
    yolo = ball_yolo.get()
    cfg = _config_from_params(json.loads(job.params_json or "{}"))
    cap = open_video(_video_path(job))
    fps = float(cap.get(5) or 25.0)
    k1 = track_k1(track)
    rows = []
    for t in np.linspace(debut, fin, n):
        cap.set(1, int(t * fps))
        ok, fr = cap.read()
        if not ok:
            continue
        fr = undistort_image(fr, k1)
        cam = track.camera_at(t)
        det = Detector(cam, cfg)
        caps, balls = det.detect_raw(fr)
        ctr = (float(np.median([c.u for c in caps])), float(np.median([c.v for c in caps]))) if caps else None
        yb = yolo.detect(fr, ctr) if yolo is not None else []
        rows.append({"t": round(float(t), 1), "couleur": len(balls), "reseau": len(yb),
                     "reseau_pos": [[round(u), round(v), round(sc, 2)] for u, v, _, sc in yb]})
    cap.release()
    return {"modele": yolo is not None, "images": len(rows),
            "couleur_pct": round(100 * sum(r["couleur"] > 0 for r in rows) / max(1, len(rows)), 1),
            "reseau_pct": round(100 * sum(r["reseau"] > 0 for r in rows) / max(1, len(rows)), 1),
            "union_pct": round(100 * sum((r["couleur"] > 0) or (r["reseau"] > 0) for r in rows) / max(1, len(rows)), 1),
            "detail": rows}


@router.get("/tracking-3d/jobs/{job_id}/diagnostic")
def tracking_diagnostic(job_id: int, request: Request, t: float = 60.0, masque: str = "",
                        a: str = "", b: str = "", ballon: str = "", brut: int = 0, variante: str = "",
                        db: Session = Depends(get_db)):
    """Image de contrôle à l'instant t : lignes du bassin projetées avec la calibration automatique (si déjà
    calculée), bonnets et ballon détectés avec les réglages de l'analyse. Sert à vérifier la précision sur
    la vraie vidéo. masque=A|B|GK|ball : affiche le masque de couleur brut à la place."""
    import cv2
    import numpy as np
    from tracking3d.detect import Detector
    user = _user(request, db)
    job = _job(db, user, job_id)
    params = json.loads(job.params_json or "{}")
    # essais de réglages sans relancer l'analyse : ?a=blanc&b=bleu_fonce&ballon=rose
    if a in CAP_COLORS:
        params["team_a_color"] = a
    if b in CAP_COLORS:
        params["team_b_color"] = b
    if ballon in BALL_COLORS:
        params["ball_color"] = ballon
    cfg = _config_from_params(params)
    cap = cv2.VideoCapture(str(_video_path(job)))
    cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, float(t)) * 1000)
    ok, frame = cap.read()
    cap.release()
    if not ok:
        raise HTTPException(status_code=404, detail="Image introuvable à cet instant.")
    if brut:
        # image d'origine, sans aucun tracé (réglage des détecteurs et de la lecture des numéros)
        _, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 92])
        return Response(content=buf.tobytes(), media_type="image/jpeg")
    cam = None
    track_file = _dir(job) / "camera_track.json"
    if variante:      # calibration d'essai du banc (tracking3d/bench.py)
        track_file = _dir(job) / "banc" / f"{''.join(ch for ch in variante if ch.isalnum() or ch in '_-')}.json"
    if track_file.exists():
        from tracking3d.calib_check import load_track
        track = load_track(json.loads(track_file.read_text(encoding="utf-8")))
        cam = track.camera_at(float(t))
    if cam is not None:
        from tracking3d.world_fit import track_k1, undistort_image
        frame = undistort_image(frame, track_k1(track))      # image redressée comme pour l'analyse (R37)
    img = frame.copy()
    if cam is not None:
        L, W = cfg.pool.length, cfg.pool.width
        from tracking3d.world_fit import goal_lines
        g0, g1 = goal_lines(track, L)
        lines = [[(x, 0), (x, W)] for x in (g0, g0 + 2, g0 + 5, g0 + 6, (g0 + g1) / 2, g1 - 6, g1 - 5, g1 - 2, g1)] + \
                [[(0, y), (L, y)] for y in (0, W)]
        for (x0, y0), (x1, y1) in lines:
            pts = np.array([[x0 + (x1 - x0) * k / 20, y0 + (y1 - y0) * k / 20, 0] for k in range(21)], float)
            P = cam.project(pts)
            ok_ = np.all(np.isfinite(P), axis=1) & (np.abs(P).max(axis=1) < 1e5)
            col = (0, 0, 255) if (x0 in (g0, g1, 0, L) and x0 == x1) or y0 == y1 else (0, 255, 255)
            for a, b in zip(P[:-1][ok_[:-1] & ok_[1:]], P[1:][ok_[:-1] & ok_[1:]]):
                cv2.line(img, tuple(int(v) for v in a), tuple(int(v) for v in b), col, 2)
        if masque == "plots":
            # banc de calibration : plots vus (ronds) et repères attendus (croix), image de 640 px agrandie
            from tracking3d.calib_check import water_mask
            from tracking3d.world_fit import _marker_points, find_markers, goal_lines
            sc = 640.0 / frame.shape[1]
            small = cv2.resize(frame, (640, int(round(frame.shape[0] * sc))), interpolation=cv2.INTER_AREA)
            mk = find_markers(small, water_mask(small))
            pal = {0: (0, 0, 255), 1: (0, 255, 255), 2: (0, 200, 0), 3: (255, 0, 255)}
            for x, y, c in mk:
                cv2.circle(img, (int(x / sc), int(y / sc)), 18, pal[int(c)], 3)
            for c in range(4):
                bq = (getattr(track, "quality", None) or {}).get("bassin") or {}
                for P in _marker_points(L, W, bq.get("marges_eau_m") or (1.0, 1.0, 0.3, 0.3), c, goal_lines(track, L),
                                        bq.get("plots_appris")):
                    q = cam.project(np.array([P]))[0]
                    if np.all(np.isfinite(q)) and abs(q[0]) < 1e5:
                        cv2.drawMarker(img, (int(q[0]), int(q[1])), pal[c], cv2.MARKER_CROSS, 22, 2)
        det = Detector(cam, cfg)
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        if masque in ("A", "B", "GK", "ball"):
            from tracking3d.detect import ColorSegmenter
            seg = ColorSegmenter({"A": cfg.team_a.cap, "B": cfg.team_b.cap, "GK": cfg.goalkeeper_cap, "ball": cfg.ball})
            m = seg.masks(hsv)[masque]
            img = cv2.addWeighted(img, 0.4, cv2.cvtColor(m, cv2.COLOR_GRAY2BGR), 0.6, 0)
        caps, balls = det.detect_raw(frame)
        colors = {"A": (0, 220, 255), "B": (255, 80, 0), "GK": (0, 0, 255), "ball": (255, 0, 255)}
        for d_ in list(caps) + list(balls):
            cv2.circle(img, (int(d_.u), int(d_.v)), int(max(6, 2 * d_.r_px)), colors.get(d_.cls, (255, 255, 255)), 2)
        cv2.putText(img, f"t={t:.1f}s  A={sum(d.cls == 'A' for d in caps)} B={sum(d.cls == 'B' for d in caps)} "
                    f"GK={sum(d.cls == 'GK' for d in caps)} ballon={len(balls)}",
                    (20, 40), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (255, 255, 255), 2)
    else:
        cv2.putText(img, "calibration pas encore calculee", (20, 40), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 0, 255), 2)
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 85])
    return Response(content=buf.tobytes(), media_type="image/jpeg")


def _eta_text(ref: dict, pct: float, now: float, window_s: float = 240.0) -> str:
    """Temps écoulé et temps restant estimé. La vitesse est mesurée sur les dernières minutes (les étapes
    n'avancent pas au même rythme : calibration, suivi, ballon) ; une reprise qui saute la calibration
    repart d'un pourcentage plus haut sans fausser l'estimation."""
    hist = ref.setdefault("hist", [])
    if "t0" not in ref:
        ref["t0"] = now
    if not hist or pct != hist[-1][1]:
        hist.append((now, pct))
    while len(hist) > 2 and now - hist[1][0] > window_s:
        hist.pop(0)
    el = now - ref["t0"]

    def fmt(sec):
        sec = int(sec)
        return f"{sec // 3600} h {sec % 3600 // 60:02d}" if sec >= 3600 else (f"{sec // 60} min" if sec >= 60 else f"{sec} s")
    t_a, p_a = hist[0]
    if el < 20 or pct - p_a < 1 or now - t_a < 15:
        return f"écoulé {fmt(el)}" if el >= 1 else ""
    rem = (now - t_a) * (100 - pct) / (pct - p_a)
    return f"écoulé {fmt(el)}, reste ~{fmt(rem)}"


def _submit_job(job_id: int):
    _ACTIVE.add(job_id)
    if RUN_SYNC:
        _run_job(job_id)
    else:
        EXECUTOR.submit(_run_job, job_id)


def resume_interrupted(db, owner_id: int) -> list[int]:
    """Analyses interrompues par un arrêt du logiciel : marquées « interrompue » (plus relancées automatiquement,
    R45). Retourne leurs identifiants."""
    rows = db.scalars(select(Tracking3DJob).where(Tracking3DJob.owner_id == owner_id,
                                                  Tracking3DJob.status.in_(("queued", "running")))
                      .order_by(Tracking3DJob.id)).all()
    out = []
    for job in rows:
        if job.id in _ACTIVE or not job.params_json:
            continue
        res = _dir(job) / "resultats"
        if job.status == "running" and (job.progress or 0) >= 92 and (res / "resume.json").exists() \
                and (res / "scene3d.json").exists():
            # interrompue pendant la vidéo annotée ou sa conversion : les résultats sont complets, on les garde
            job.status, job.progress, job.message = "done", 100, "Analyse terminée (vidéo annotée non produite)"
            db.commit()
            continue
        # R45 : plus de reprise automatique. Ouvrir la page du match relançait l'analyse interrompue à chaque
        # démarrage du logiciel ; sur le PC de l'utilisateur, ces relances successives ont saturé la mémoire vive
        # (navigateur bloqué, PC planté). L'analyse est marquée interrompue : on la relance à la main.
        job.status = "error"
        job.message = ("Analyse interrompue (logiciel arrêté). Relancer quand le PC est libre : "
                       "la calibration déjà faite sera réutilisée.")
        db.commit()
        out.append(job.id)
    return out


def _show_wait(job_id: int, ahead: int) -> None:
    from services.analysis_slots import waiting_message
    db = SESSION_FACTORY()
    try:
        job = db.get(Tracking3DJob, job_id)
        if job and job.status == "queued":  # arrêtée pendant l'attente : son message est gardé
            job.message = waiting_message(ahead)
            db.commit()
    finally:
        db.close()


def _run_job(job_id: int):
    from services.analysis_slots import analysis_slot
    try:
        with analysis_slot(lambda ahead: _show_wait(job_id, ahead)):  # P1-845
            _run_job_inner(job_id)
    finally:
        _ACTIVE.discard(job_id)


def _run_job_inner(job_id: int):
    from tracking3d.config import ColorRange, Config, PoolConfig, TeamConfig
    from tracking3d.pipeline import run

    db = SESSION_FACTORY()
    try:
        job = db.get(Tracking3DJob, job_id)
        if not job or job.status != "queued":       # arrêtée entre-temps (bouton Arrêter) : rien à faire
            return
        params = json.loads(job.params_json)
        d = _dir(job)
        video = _video_path(job)
    finally:
        db.close()
    _update(job_id, status="running", progress=1, message="Préparation")
    done_note = ""
    t_job_start = __import__("time").time()
    try:
        # P1-409 : le suivi date les images par « numéro / cadence » ; une vidéo à cadence variable est d'abord
        # ramenée à cadence fixe (copie de l'analyse seulement), sinon refus motivé — jamais d'instants décalés.
        from services.video_duration import ensure_constant_frame_rate
        _update(job_id, progress=1, message="Vérification de la cadence d'images")
        try:
            cadence = ensure_constant_frame_rate(video)
        except ValueError as e:
            raise RuntimeError(str(e)) from None
        if cadence["convertie"]:
            video = cadence["chemin"]
            (d / "camera_track.json").unlink(missing_ok=True)  # calibration datée sur l'ancienne numérotation
            ecart = f"{cadence['derive_s']:.1f}".replace(".", ",")
            done_note = (f" (vidéo à cadence d'images variable — écart jusqu'à {ecart} s — "
                         "convertie à cadence fixe : instants recalés sur la vidéo)")
        # P1-410 : pixels non carrés (HDV 1440×1080…) : le modèle de caméra suppose des pixels carrés (une focale).
        from services.video_duration import ensure_square_pixels
        try:
            pixels = ensure_square_pixels(video)
        except ValueError as e:
            raise RuntimeError(str(e)) from None
        if pixels["convertie"]:
            video = pixels["chemin"]
            (d / "camera_track.json").unlink(missing_ok=True)  # calibration calculée sur l'image écrasée
            done_note += (f" (pixels non carrés — rapport {pixels['rapport']} — "
                          "image convertie en pixels carrés pour la calibration)")
        cfg = _config_from_params(params)
        if params.get("econome"):
            cfg.detect_workers = 1
            os.environ["AQUAMETRIC_CALIB_PROCESSES"] = "0"
            os.environ["AQUAMETRIC_CALIB_WORKERS"] = "1"
        else:
            cfg.detect_workers = 2           # R51 : 2 fils (mémoire bornée ; ~5 i/s, vitesse du match)
            os.environ.pop("AQUAMETRIC_CALIB_PROCESSES", None)
            os.environ.pop("AQUAMETRIC_CALIB_WORKERS", None)
        last = {"p": -1}
        eta_ref = {}

        def progress(pct, msg):
            # Le message change aussi quand le pourcentage reste le même (ex. ajustement global de la
            # calibration, plusieurs minutes) : sinon la page semble bloquée. Au plus une écriture / 3 s.
            now = time.monotonic()
            eta = _eta_text(eta_ref, pct, now)
            msg = f"{msg} · {eta}" if eta else msg
            if pct != last["p"] or (msg != last.get("m") and now - last.get("t", 0.0) >= 3.0):
                last.update(p=pct, m=msg, t=now)
                _update(job_id, progress=min(99, pct), message=msg)

        # Calibration 100 % automatique (caméra fixe, panoramique ou zoom) : une caméra par image, sans aucun
        # repère cliqué (tracking3d/autocalib.py).
        # Le résultat est gardé : relancer un autre segment de la même vidéo ne le recalcule pas.
        from tracking3d.autocalib import AutoCalibError, auto_calibrate_long
        from tracking3d.calib_check import CorrectedTrack, correct_track, load_track
        track_file = d / "camera_track.json"
        cam = None
        if track_file.exists():
            try:
                saved = json.loads(track_file.read_text(encoding="utf-8"))
                tr = load_track(saved)
                if saved.get("bassin") == [cfg.pool.length, cfg.pool.width] and \
                        saved.get("version") == CALIB_VERSION and \
                        tr.times[0] <= params["start_s"] + 15 and tr.times[-1] >= params["end_s"] - 15:
                    # R51 : 15 s de tolérance — les dernières secondes de Q2 sont sans eau visible (aucune image
                    # clé possible) ; avec 2 s, la calibration affinée (2 411 images clés) était jetée et tout
                    # recalculé (≈ 1 h)
                    cam = tr
            except (ValueError, KeyError):
                cam = None
        if cam is None and os.getenv("AQUAMETRIC_KEYFRAMES", "1") != "0":
            # R36 : un autre fichier du match est déjà calé (même bassin, même trépied) : chaque seconde de ce
            # fichier est orientée directement sur le bord de l'eau et les plots, sans suivi du décor (plus
            # rapide, et juste même quand la caméra balaie tout le bassin).
            geo = _match_geometry(db, job, include_self=True)
            if geo is not None:
                try:
                    from tracking3d.world_fit import keyframe_calibrate
                    cam = keyframe_calibrate(video, cfg.pool.length, cfg.pool.width, geo, params["start_s"],
                                             params["end_s"],
                                             progress=lambda p, m: progress(int(min(p, 100) * 0.45), m))
                    # R49 : partout où la caméra zoome ou tourne vite entre deux images clés, images clés
                    # supplémentaires (valable pour tout match : contrôle sur le bord de l'eau et les plots,
                    # aucun réglage propre à un quart-temps). Désactivable : AQUAMETRIC_DENSIFY=0
                    if os.getenv("AQUAMETRIC_DENSIFY", "1") != "0":
                        try:
                            from tracking3d.world_fit import densify_keyframes
                            dur = float(params["end_s"]) - float(params["start_s"])
                            cam = densify_keyframes(cam, video, cfg.pool.length, cfg.pool.width,
                                                    budget_s=max(600.0, 2.0 * dur),
                                                    progress=lambda p, m: progress(45, m))
                        except Exception:  # noqa: BLE001 - on garde le calage par seconde
                            pass
                    saved = cam.to_dict()
                    saved["bassin"] = [cfg.pool.length, cfg.pool.width]
                    saved["version"] = CALIB_VERSION
                    track_file.write_text(json.dumps(saved), encoding="utf-8")
                except Exception:  # noqa: BLE001 - repli sur la calibration complète
                    cam = None
        if cam is None:
            try:
                cam = auto_calibrate_long(video, params["start_s"], params["end_s"], cfg.pool.length,
                                          cfg.pool.width, progress=lambda p, m: progress(int(p * 0.4), m))
            except AutoCalibError as e:
                raise RuntimeError(f"calibration automatique impossible : {e} Choisir un segment où les "
                                   "lignes et les buts du bassin sont visibles (plan large), ou vérifier "
                                   "les dimensions du bassin.") from None
            saved = cam.to_dict()
            saved["bassin"] = [cfg.pool.length, cfg.pool.width]
            saved["version"] = CALIB_VERSION
            track_file.write_text(json.dumps(saved), encoding="utf-8")
        world_done = False
        if not isinstance(cam, CorrectedTrack) and os.getenv("AQUAMETRIC_WORLD_FIT", "1") != "0":
            # R35 : calage du bassin sur le plan d'eau ET les plots colorés (longueur d'eau connue, lignes de
            # but retrouvées), puis réparation image par image des panoramiques rapides. Banc Q1 réel :
            # 97 % d'images justes (bord < 6 px, plots < 0,5 m) contre 75 % avant.
            try:
                from tracking3d.world_fit import calibrate_world
                cam, _goals, _q = calibrate_world(cam, video, cfg.pool.length, cfg.pool.width, params["start_s"],
                                                  params["end_s"],
                                                  progress=lambda p, m: progress(40 + int(p * 0.05), m),
                                                  center_hint=_sibling_center(db, job, geometry=True) or _sibling_center(db, job))
                saved = cam.to_dict()
                saved["bassin"] = [cfg.pool.length, cfg.pool.width]
                saved["version"] = CALIB_VERSION
                track_file.write_text(json.dumps(saved), encoding="utf-8")
                world_done = True
            except Exception:  # noqa: BLE001 - repli sur le contrôle R29
                world_done = False
        if not world_done and not isinstance(cam, CorrectedTrack) and \
                os.getenv("AQUAMETRIC_CALIB_CHECK", "1") != "0":
            # Contrôle par le plan d'eau (R29) : les instants mal calibrés sont corrigés, ou déclarés non
            # mesurables (aucune position produite) plutôt que de placer les joueuses hors du bassin.
            try:
                cam = correct_track(cam, video, cfg.pool.length, cfg.pool.width, params["start_s"],
                                    params["end_s"], progress=lambda p, m: progress(40 + int(p * 0.05), m),
                                    center_hint=_sibling_center(db, job))
                saved = cam.to_dict()
                saved["bassin"] = [cfg.pool.length, cfg.pool.width]
                saved["version"] = CALIB_VERSION
                track_file.write_text(json.dumps(saved), encoding="utf-8")
            except Exception:  # noqa: BLE001 - le contrôle ne doit jamais faire échouer l'analyse
                pass
        # P1-635 : longueur de bassin réglée contrôlée par la ligne d'eau (signalée, jamais appliquée)
        from services.tracking_setup import POOL_LENGTH_FIX_T3D, pool_length_note
        length_note = pool_length_note(getattr(cam, "quality", None), cfg.pool.length, POOL_LENGTH_FIX_T3D)
        if length_note:
            done_note += f" — {length_note}"
        # Repère du terrain : x = 0 sur la ligne de but retrouvée par les plots, longueur = distance entre
        # les lignes de but (les zones 2/5/6 m et les distances de tir partent des vraies lignes de but).
        try:
            from tracking3d.world_fit import GoalFrameTrack, goal_lines
            g0, g1 = goal_lines(cam, cfg.pool.length)
            if (g0, g1) != (0.0, float(cfg.pool.length)) and 15.0 < g1 - g0 <= cfg.pool.length:
                cam = GoalFrameTrack(cam, g0)
                cfg.pool = __import__("dataclasses").replace(cfg.pool, length=round(g1 - g0, 2))
        except Exception:  # noqa: BLE001
            pass
        t_calib_end = __import__("time").time()
        inner = progress
        progress = lambda p, m: inner(45 + int(p * 0.55), m)  # noqa: E731

        # Logiciel local avec le module IA installé : détection réseau (YOLO) fusionnée avec la couleur.
        yolo = os.getenv("AQUAMETRIC_YOLO_MODEL") or None
        from tracking3d import ball_learn
        sorter_path = ball_learn.choose_model(d, params.get("ball_color", "jaune"))
        run(video, cam, d / "resultats", cfg, start_s=params["start_s"], end_s=params["end_s"],
            overlay=params.get("overlay", True), ocr=params.get("ocr", True), yolo=yolo, log=lambda *a: None,
            progress=progress, ball_sorter=sorter_path)
        out = d / "resultats"
        raw = out / "video_annotee.mp4"
        t_conv = __import__("time").time()
        if raw.exists():
            _update(job_id, progress=96, message="Conversion de la vidéo annotée pour le navigateur")
            _transcode_for_web(raw, out / "video_annotee_web.mp4")
        summary = json.loads((out / "resume.json").read_text(encoding="utf-8"))
        try:   # temps de chaque étape, pour repérer ce qui ralentit l'analyse
            import time as _time
            summary.setdefault("durees_phases_s", {})["calibration_et_controle"] = round(t_calib_end - t_job_start, 1)
            summary["durees_phases_s"]["conversion_video"] = round(_time.time() - t_conv, 1) if raw.exists() else 0.0
            (out / "resume.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass
        brief = {k: summary.get(k) for k in ("duree_s", "nb_passes", "nb_tirs", "nb_pertes", "ballon_detecte_pct")}
        brief["nb_joueuses"] = len(summary.get("joueuses", []))
        _update(job_id, status="done", progress=100, message="Analyse terminée" + done_note, summary_json=json.dumps(brief))
    except Exception as e:  # noqa: BLE001 - message affiché au propriétaire
        _update(job_id, status="error", message=f"Échec de l'analyse : {e}")
        # Trace complète gardée dans le dossier de l'analyse (diagnostic d'une panne).
        try:
            import traceback
            (d / "erreur.txt").write_text(traceback.format_exc(), encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass


def _transcode_for_web(src: Path, dst: Path):
    """mp4v (OpenCV) n'est pas lisible par les navigateurs : conversion H.264 si ffmpeg est présent."""
    ff = shutil.which("ffmpeg")
    if not ff:
        try:
            import imageio_ffmpeg
            ff = imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            ff = None
    if ff:
        from services.media import encoder_threads, shrink_filter, small_server
        light = ["-filter_threads", "1", "-threads", "1"] if small_server() else []
        r = subprocess.run([ff, "-y", "-loglevel", "error", *light, "-i", str(src), *shrink_filter(), "-c:v", "libx264",
                            *encoder_threads(), "-preset", "veryfast",
                            "-crf", "27", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(dst)],
                           capture_output=True, timeout=1800)
        if r.returncode == 0 and dst.exists():
            src.unlink(missing_ok=True)
            return
    shutil.move(str(src), str(dst))


# ------------------------------------------------------------------ worker Gemini (lien YouTube)
def _submit_gemini(job_id: int):
    if RUN_SYNC:
        _run_gemini(job_id)
    else:
        GEMINI_EXECUTOR.submit(_run_gemini, job_id)


def _gemini_segment(url, segment, team, opponent):
    from services.video_action_provider import VideoActionError, analyze_youtube_segment
    from services.video_action_runner import normalize_observations
    try:
        payload = analyze_youtube_segment(url, segment["clip_start"], segment["clip_end"], team=team, opponent=opponent)
        return {"status": "complete", "result": normalize_observations(payload, segment)}
    except VideoActionError as exc:
        return {"status": "failed", "error_code": exc.code, "error": str(exc)}
    except Exception:
        return {"status": "failed", "error_code": "processing",
                "error": "Cette séquence n'a pas pu être traitée ; elle pourra être reprise."}


def _run_gemini(job_id: int):
    """Séquences de 60 s (+2 s de contexte) ; chaque action n'est retenue que dans la séquence
    qui « possède » son instant (normalize_observations), les séquences terminées sont gardées
    et une reprise ne relance que les manquantes."""
    from services.video_action_runner import segment_plan
    db = SESSION_FACTORY()
    try:
        job = db.get(Tracking3DJob, job_id)
        run = db.scalar(select(Tracking3DGeminiRun).where(Tracking3DGeminiRun.job_id == job_id))
        if not job or not run:
            return
        url, team, opponent = job.youtube_url, job.team_a_name, job.team_b_name
        start, end = job.yt_start_s, job.yt_end_s
        plan = json.loads(run.segments_json or "[]")
        cfg = _gemini_config()
        if not cfg.get("configured"):
            run.status, run.message, run.updated_at = "not_configured", cfg.get("message", ""), time.time()
            db.commit()
            return
        if not plan:
            plan, _ = segment_plan(end - start, {"source_start_second": start, "source_duration_seconds": end})
        for s in plan:
            if s.get("status") != "complete":
                s["status"] = "pending"
        run.status, run.message, run.segments_json, run.updated_at = "running", "Analyse Gemini de la vidéo YouTube", \
            json.dumps(plan), time.time()
        db.commit()
        pending = iter([s for s in plan if s["status"] != "complete"])
        stop = False
        with ThreadPoolExecutor(max_workers=2, thread_name_prefix="t3d-gemini-seg") as pool:
            active = {}
            while True:
                while not stop and len(active) < 2:
                    seg = next(pending, None)
                    if seg is None:
                        break
                    seg["status"] = "running"
                    active[pool.submit(_gemini_segment, url, dict(seg), team, opponent)] = seg
                if not active:
                    break
                done, _ = wait(active, timeout=5, return_when=FIRST_COMPLETED)
                for fut in done:
                    seg = active.pop(fut)
                    for k in ("error", "error_code", "result"):
                        seg.pop(k, None)
                    seg.update(fut.result())
                    if seg.get("error_code") in ("credentials", "quota", "not_configured"):
                        stop = True
                for s in plan:
                    if stop and s["status"] == "pending":
                        s["status"] = "failed"
                        s["error"] = "Non lancée : arrêt après une erreur bloquante (clé ou quota)."
                done_n = sum(s["status"] == "complete" for s in plan)
                run.segments_json, run.updated_at = json.dumps(plan), time.time()
                run.message = f"{done_n}/{len(plan)} séquences analysées"
                db.commit()
        done_n = sum(s["status"] == "complete" for s in plan)
        run.status = "complete" if done_n == len(plan) else ("partial" if done_n else "failed")
        errors = {s.get("error") for s in plan if s.get("status") == "failed" and s.get("error")}
        run.message = (f"{done_n}/{len(plan)} séquences analysées par Gemini."
                       + (" " + next(iter(errors)) if errors and done_n < len(plan) else ""))
        run.segments_json, run.updated_at = json.dumps(plan), time.time()
        db.commit()
    except Exception as e:  # noqa: BLE001
        db.rollback()
        run = db.scalar(select(Tracking3DGeminiRun).where(Tracking3DGeminiRun.job_id == job_id))
        if run:
            run.status, run.message, run.updated_at = "failed", f"Analyse Gemini interrompue : {e}", time.time()
            db.commit()
    finally:
        db.close()


# ---------------------------------------------------------------------------------------------------------
# R73 : « Renforcer les numéros » — étiquetage actif. Les joueuses suivies longtemps sans numéro sûr d'abord ;
# chaque bonnet nommé devient une réponse sûre (ancre) : le raisonnement 3D numérote toute sa chaîne de suivi
# et la vignette sert à réentraîner le lecteur de numéros.
# ---------------------------------------------------------------------------------------------------------

_RENF = {}


def _renf_done(d: Path) -> set:
    f = d / "renforcer_reponses.jsonl"
    out = set()
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            try:
                out.add(json.loads(line)["cle"])
            except Exception:  # noqa: BLE001
                pass
    return out


def _renf_key(t: dict) -> str:
    return f"{t['equipe']}-{t['debut_frame']}-{t['fin_frame']}"


@router.get("/tracking-3d/jobs/{job_id}/renforcer", response_class=HTMLResponse)
def reinforce_page(job_id: int, request: Request, db: Session = Depends(get_db)):
    job = _job(db, _user(request, db), job_id)
    params = json.loads(job.params_json or "{}")
    na, nb = params.get("team_a_name", "Équipe A"), params.get("team_b_name", "Équipe B")
    html = _RENF_HTML.replace("__JOB__", str(job_id)).replace("__TITRE__", (job.title or f"Analyse {job_id}"))
    html = html.replace("__NA__", na).replace("__NB__", nb)
    return HTMLResponse(html)


@router.get("/tracking-3d/jobs/{job_id}/renforcer/suivante")
def reinforce_next(job_id: int, request: Request, rang: int = 0, db: Session = Depends(get_db)):
    job = _job(db, _user(request, db), job_id)
    d = _dir(job)
    f = d / "resultats" / "chaines_a_etiqueter.json"
    if not f.exists():
        return {"fini": True, "raison": "Lancer « Appliquer mes réponses » une première fois pour préparer la liste."}
    todo = json.loads(f.read_text(encoding="utf-8"))
    done = _renf_done(d)
    rest = [t for t in todo if _renf_key(t) not in done]
    tot = sum(t["duree_s"] for t in todo) or 1.0
    gain = sum(t["duree_s"] for t in todo if _renf_key(t) in done)
    res = json.loads((d / "resultats" / "resume.json").read_text(encoding="utf-8")).get("identites_3d", {}) \
        if (d / "resultats" / "resume.json").exists() else {}
    head = {"restantes": len(rest), "repondues": len(todo) - len(rest), "temps_repondu_s": round(gain),
            "temps_a_etiqueter_s": round(tot), "part_temps_numerote_pct": res.get("part_temps_numerote_pct"),
            "etat_application": _RENF.get(job_id, {}).get("etat")}
    if not rest:
        return dict(head, fini=True)
    t = rest[min(max(0, rang), len(rest) - 1)]
    return dict(head, fini=False, cle=_renf_key(t), chaine=t)


@router.get("/tracking-3d/jobs/{job_id}/renforcer/vignette")
def reinforce_crop(job_id: int, request: Request, frame: int, u: float, v: float, r: float,
                   db: Session = Depends(get_db)):
    import copy
    import cv2
    from tracking3d import ball_learn
    from tracking3d.ball_review import _read
    job = _job(db, _user(request, db), job_id)
    params = json.loads(job.params_json or "{}")
    _track, k1, _cfg = ball_learn.job_context(_dir(job), copy.deepcopy(_config_from_params(params)))
    img, _, _ = _read(_video_path(job), int(frame), k1)
    if img is None:
        raise HTTPException(status_code=404, detail="Image illisible.")
    half = int(max(24, 3.2 * r))
    H, W = img.shape[:2]
    x0, y0 = max(0, int(u) - half), max(0, int(v) - half)
    x1, y1 = min(W, int(u) + half), min(H, int(v) + half)
    c = img[y0:y1, x0:x1].copy()
    c = cv2.resize(c, (240, int(240 * c.shape[0] / max(1, c.shape[1]))), interpolation=cv2.INTER_CUBIC)
    s = 240 / max(1, x1 - x0)
    cv2.circle(c, (int((u - x0) * s), int((v - y0) * s)), int(1.6 * r * s), (0, 255, 255), 1)
    ok, jpg = cv2.imencode(".jpg", c, [cv2.IMWRITE_JPEG_QUALITY, 90])
    return Response(content=jpg.tobytes(), media_type="image/jpeg", headers={"Cache-Control": "max-age=3600"})


@router.get("/tracking-3d/jobs/{job_id}/renforcer/planche")
def reinforce_sheet(job_id: int, request: Request, debut: int = 0, n: int = 6, db: Session = Depends(get_db)):
    """Planche de lecture : n joueuses restantes (à partir de la debut-ième) × 4 vignettes, numérotées j.i."""
    import copy
    import cv2
    import numpy as np
    from tracking3d import ball_learn
    from tracking3d.video import open_video
    from tracking3d.world_fit import undistort_image
    job = _job(db, _user(request, db), job_id)
    d = _dir(job)
    params = json.loads(job.params_json or "{}")
    todo = json.loads((d / "resultats" / "chaines_a_etiqueter.json").read_text(encoding="utf-8"))
    done = _renf_done(d)
    rest = [t for t in todo if _renf_key(t) not in done][debut:debut + n]
    _track, k1, _cfg = ball_learn.job_context(d, copy.deepcopy(_config_from_params(params)))
    want = sorted({q[0] for t in rest for q in t["vignettes"]})
    cap = open_video(str(_video_path(job)))
    imgs = {}
    for f in want:
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(f))
        ok, img = cap.read()
        if ok:
            imgs[f] = undistort_image(img, k1)
    cap.release()
    S = 230
    sheet = np.full((len(rest) * (S + 22) + 4, 4 * S + 120, 3), 255, np.uint8)
    for j, t in enumerate(rest):
        y0 = j * (S + 22)
        cv2.putText(sheet, f"{j} {t['equipe']}{'G' if t.get('gardienne') else ''}", (4, y0 + S // 2),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 180), 2)
        for i, (f, u, v, r) in enumerate(t["vignettes"]):
            img = imgs.get(f)
            if img is None:
                continue
            half = int(max(24, 3.2 * r))
            H, W = img.shape[:2]
            x0, yy0 = max(0, int(u) - half), max(0, int(v) - half)
            c = img[yy0:min(H, int(v) + half), x0:min(W, int(u) + half)]
            if c.size == 0:
                continue
            c = cv2.resize(c, (S, S), interpolation=cv2.INTER_CUBIC)
            sx = S / max(1, min(W, int(u) + half) - x0)
            cv2.circle(c, (int((u - x0) * sx), int((v - yy0) * sx)), int(1.6 * r * sx), (0, 255, 255), 1)
            xo = 120 + i * S
            sheet[y0:y0 + S, xo:xo + S] = c
            cv2.putText(sheet, f"{j}.{i}", (xo + 3, y0 + S + 16), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 1)
    ok, jpg = cv2.imencode(".jpg", sheet, [cv2.IMWRITE_JPEG_QUALITY, 88])
    return Response(content=jpg.tobytes(), media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@router.post("/tracking-3d/jobs/{job_id}/renforcer/reponse")
async def reinforce_answer(job_id: int, request: Request, db: Session = Depends(get_db)):
    """corps : {cle, equipe, reponses: [{frame,u,v,r, numero (int) | null (illisible) | "x" (pas une joueuse)}]}"""
    from tracking3d import num_learn
    job = _job(db, _user(request, db), job_id)
    d = _dir(job)
    body = await request.json()
    rows = []
    for i, a in enumerate(body.get("reponses") or []):
        num = a.get("numero")
        if (isinstance(num, int) and 1 <= num <= 14) or num == "annule":
            # « annule » : même identifiant, sans numéro -> remplace une réponse donnée par erreur
            rows.append({"id": f"R73-{body.get('cle')}-{i}", "numero": num if isinstance(num, int) else None,
                         "equipe": body.get("equipe"), "source": body.get("source", "renforcer"),
                         "ancres": [[int(a["frame"]), float(a["u"]), float(a["v"]), float(a["r"])]]})
    if rows:
        num_learn.record(d, rows)
    with open(d / "renforcer_reponses.jsonl", "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"cle": body.get("cle"), "equipe": body.get("equipe"), "source": body.get("source", "renforcer"),
                             "reponses": body.get("reponses"),
                             "quand": time.strftime("%Y-%m-%d %H:%M:%S")}, ensure_ascii=False) + "\n")
    return {"enregistrees": len(rows)}


@router.get("/tracking-3d/jobs/{job_id}/renforcer/reponses")
def reinforce_answers(job_id: int, request: Request, db: Session = Depends(get_db)):
    """Réponses déjà données (pour les revoir ou les corriger)."""
    job = _job(db, _user(request, db), job_id)
    f = _dir(job) / "renforcer_reponses.jsonl"
    out = []
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            try:
                out.append(json.loads(line))
            except Exception:  # noqa: BLE001
                pass
    return out


@router.get("/tracking-3d/jobs/{job_id}/renforcer/verifier", response_class=HTMLResponse)
def reinforce_verify_page(job_id: int, request: Request, db: Session = Depends(get_db)):
    """Propositions de Claude à vérifier : « Oui » valide tout, sinon taper le bon numéro (vide = illisible)."""
    job = _job(db, _user(request, db), job_id)
    return HTMLResponse(_VERIF_HTML.replace("__JOB__", str(job_id)).replace("__TITRE__", job.title or f"Analyse {job_id}"))


@router.get("/tracking-3d/jobs/{job_id}/renforcer/a-verifier")
def reinforce_to_verify(job_id: int, request: Request, db: Session = Depends(get_db)):
    job = _job(db, _user(request, db), job_id)
    f = _dir(job) / "renforcer_reponses.jsonl"
    last, checked = {}, set()
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            try:
                a = json.loads(line)
            except Exception:  # noqa: BLE001
                continue
            if a.get("source") == "verification":
                checked.add(a.get("cle"))
            else:
                last[a.get("cle")] = a
    return [a for k, a in last.items() if a.get("source") == "claude" and k not in checked]


@router.post("/tracking-3d/jobs/{job_id}/renforcer/exporter")
def reinforce_export(job_id: int, request: Request, par_reponse: int = 16, db: Session = Depends(get_db)):
    """R74 : jeu d'apprentissage du lecteur de numéros tiré de TOUTES les réponses (utilisatrice, Claude vérifié) :
    chaque bonnet nommé donne aussi les autres images de son morceau de suivi sûr (même joueuse, sans croisement),
    soit jusqu'à `par_reponse` vignettes par réponse. Écrit _donnees/renfort_job{id}.npz (X 64 px comme le lecteur,
    X96 avec plus de contexte, y = numéro, equipe, image, source)."""
    import copy
    import pickle
    import threading
    import cv2
    import numpy as np
    from tracking3d import ball_learn, identity, num_cnn, num_learn
    from tracking3d.video import open_video
    from tracking3d.world_fit import undistort_image
    job = _job(db, _user(request, db), job_id)
    key = ("renfort", job_id)
    if _NUMEXP.get(key, {}).get("etat") == "en cours":
        return _NUMEXP[key]
    d = _dir(job)
    params = json.loads(job.params_json or "{}")
    video = _video_path(job)
    st = _NUMEXP[key] = {"etat": "en cours", "fait": 0}

    def work():
        try:
            c = pickle.loads((d / "resultats" / "etape_ballon.pkl").read_bytes())
            players, fps, f0, stride = c["players"], c["fps"], c["f_start"], c["stride"]
            raw = num_learn._raw_labels(d)
            ev = identity.evidence_anchors(raw, players, f0, stride)
            srcs = {}
            for a in raw.values():
                for fr, u, v, r in a.get("ancres") or []:
                    srcs[int(round((float(fr) - f0) / stride))] = a.get("source", "utilisatrice")
            pieces = identity.build_pieces(players, fps)
            own = {}
            for pc in pieces:
                for k in pc["idx"]:
                    own[(pc["pid"], int(k))] = pc
            want = {}
            for e in ev:
                pc = own.get((e["pid"], int(e["k"])))
                if pc is None:
                    continue
                px = players[pc["pid"]]["pix"]
                ks = [int(k) for k in pc["idx"] if np.isfinite(px[k, 0]) and px[k, 2] >= 9]
                ks.sort(key=lambda k: abs(k - int(e["k"])))
                for k in ks[:par_reponse]:
                    want.setdefault(k, {})[pc["pid"]] = (e["numero"], players[pc["pid"]]["team"], srcs.get(int(e["k"]), ""))
            _track, k1, _cfg = ball_learn.job_context(d, copy.deepcopy(_config_from_params(params)))
            cap = open_video(str(video))
            X, X96, meta, info = [], [], [], []
            st["total"] = len(want)
            for i, k in enumerate(sorted(want)):
                f = int(f0 + k * stride)
                cap.set(cv2.CAP_PROP_POS_FRAMES, f)
                ok, img = cap.read()
                st["fait"] = i + 1
                if not ok:
                    continue
                img = undistort_image(img, k1)
                for pid, (num, team, src) in want[k].items():
                    u, v, r = (float(x) for x in players[pid]["pix"][k, :3])
                    a = num_cnn.crop(img, u, v, r)
                    b = num_cnn.crop(img, u, v, r * 1.45, size=96)
                    if a is None or b is None:
                        continue
                    X.append(a); X96.append(b)
                    meta.append([f, u, v, r, num]); info.append([team, src, str(pid)])
            cap.release()
            out = Path(__file__).resolve().parent / "_donnees"
            out.mkdir(exist_ok=True)
            np.savez_compressed(out / f"renfort_job{job_id}.npz", X=np.array(X, np.uint8), X96=np.array(X96, np.uint8),
                                meta=np.array(meta, np.float32), info=np.array(info, dtype="<U16"))
            st.update(etat="fini", vignettes=len(X), reponses=len(ev))
        except Exception as exc:  # noqa: BLE001
            st.update(etat="erreur", erreur=str(exc))
    threading.Thread(target=work, daemon=True).start()
    return st


@router.post("/tracking-3d/jobs/{job_id}/renforcer/appliquer")
def reinforce_apply(job_id: int, request: Request, db: Session = Depends(get_db)):
    """Rejoue le quart-temps avec les réponses (lectures de bonnets déjà en cache : 1 à 2 minutes), en tâche de fond."""
    import threading
    from tracking3d.pipeline import replay_ball
    job = _job(db, _user(request, db), job_id)
    if _RENF.get(job_id, {}).get("etat") == "en cours":
        return _RENF[job_id]
    res = _dir(job) / "resultats"
    try:
        (_dir(job) / "titre.txt").write_text(job.title or "", encoding="utf-8")
    except OSError:
        pass
    st = _RENF[job_id] = {"etat": "en cours"}

    def work():
        try:
            replay_ball(res, log=lambda *a: None)
            r = json.loads((res / "resume.json").read_text(encoding="utf-8")).get("identites_3d", {})
            st.update(etat="fini", **{k: r.get(k) for k in ("part_temps_numerote_pct", "joueuses_numerotees_3d",
                                                              "reponses_utilisatrice", "lectures")})
        except Exception as exc:  # noqa: BLE001
            st.update(etat="erreur", erreur=str(exc))
    threading.Thread(target=work, daemon=True).start()
    return st


@router.get("/tracking-3d/jobs/{job_id}/renforcer/etat")
def reinforce_state(job_id: int, request: Request, db: Session = Depends(get_db)):
    _job(db, _user(request, db), job_id)
    return _RENF.get(job_id, {"etat": "aucun"})


_VERIF_HTML = """<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8"><title>Vérifier les numéros proposés · __TITRE__</title>
<style>body{font-family:system-ui,sans-serif;margin:0;background:#f4f6f8}header{background:#14365c;color:#fff;padding:12px 20px}
header a{color:#cfe3ff}main{max-width:1100px;margin:0 auto;padding:16px}.row{background:#fff;border-radius:8px;padding:10px;margin-bottom:12px}
.vs{display:flex;gap:10px;flex-wrap:wrap}.v{text-align:center}.v img{width:220px;border-radius:4px;background:#ddd;min-height:150px}
.v b{font-size:1.5em;color:#1d6fd6}.v input{width:60px;font-size:1.2em;text-align:center}
button{font-size:1.05em;padding:6px 16px;border-radius:6px;cursor:pointer}.oui{background:#11803a;color:#fff;border:0}</style></head><body>
<header><b>Vérifier les numéros proposés par Claude</b> · __TITRE__ · <a href="/tracking-3d/jobs/__JOB__/renforcer">Renforcer</a> · <a href="/">Mes matchs</a></header>
<main><p id="info">Chargement…</p><div id="liste"></div></main>
<script>
const J=__JOB__;
async function charger(){
 const L=await (await fetch(`/tracking-3d/jobs/${J}/renforcer/a-verifier`)).json();
 document.getElementById('info').textContent=L.length?`${L.length} joueuse(s) à vérifier. Le numéro proposé est sous chaque bonnet (– = pas de proposition). « Oui » si tout est juste, sinon tape le bon numéro sous la vignette fausse (x = pas cette équipe, vide = illisible) puis « Corriger ».`:'Rien à vérifier pour le moment.';
 document.getElementById('liste').innerHTML=L.map((a,j)=>`<div class="row" id="r${j}"><div class="vs">${a.reponses.map((q,i)=>`<div class="v">
 <img src="/tracking-3d/jobs/${J}/renforcer/vignette?frame=${q.frame}&u=${q.u}&v=${q.v}&r=${q.r}"><div><b>${q.numero??'–'}</b>
 <input id="c${j}_${i}" placeholder="corr."></div></div>`).join('')}</div>
 <p><button class="oui" onclick="ok(${j})">Oui, tout est juste</button> <button onclick="corr(${j})">Corriger</button></p></div>`).join('');
 window._L=L;
}
async function envoyer(a,reps){
 await fetch(`/tracking-3d/jobs/${J}/renforcer/reponse`,{method:'POST',headers:{'Content-Type':'application/json'},
   body:JSON.stringify({cle:a.cle,equipe:a.equipe,source:'verification',reponses:reps})});
}
async function ok(j){const a=_L[j];await envoyer(a,a.reponses);document.getElementById('r'+j).style.opacity=.35}
async function corr(j){const a=_L[j];
 const reps=a.reponses.map((q,i)=>{const s=document.getElementById(`c${j}_${i}`).value.trim().toLowerCase();
   if(s==='')return q; if(s==='x')return {...q,numero:'annule'}; if(/^\\d+$/.test(s))return {...q,numero:parseInt(s)}; return q});
 await envoyer(a,reps);document.getElementById('r'+j).style.opacity=.35}
charger();
</script></body></html>"""


_RENF_HTML = """<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8"><title>Renforcer les numéros · __TITRE__</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
body{font-family:system-ui,sans-serif;margin:0;background:#f4f6f8;color:#1b2430}
header{background:#14365c;color:#fff;padding:12px 20px;display:flex;gap:16px;align-items:center;flex-wrap:wrap}
header a{color:#cfe3ff}
main{max-width:1100px;margin:0 auto;padding:16px}
.bar{display:flex;gap:18px;flex-wrap:wrap;background:#fff;border-radius:8px;padding:10px 14px;margin-bottom:12px}
.bar b{font-size:1.15em}
.card{background:#fff;border-radius:8px;padding:14px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:14px}
.v{border:1px solid #d5dbe3;border-radius:6px;padding:6px;text-align:center}
.v img{width:240px;max-width:100%;border-radius:4px;background:#ddd;min-height:160px}
.v input{width:70px;font-size:1.4em;text-align:center;margin-top:6px}
.v .alt{margin-top:4px;font-size:.85em}
.v .alt button{font-size:.85em}
button.go{font-size:1.1em;padding:8px 18px;background:#1d6fd6;color:#fff;border:0;border-radius:6px;cursor:pointer}
button.sec{padding:6px 12px;border:1px solid #9aa7b6;background:#fff;border-radius:6px;cursor:pointer}
.aide{color:#556;font-size:.92em;margin:6px 0 12px}
.ok{color:#11803a}
</style></head><body>
<header><b>Renforcer les numéros</b><span>__TITRE__</span><a href="/tracking-3d/jobs/__JOB__/renforcer/verifier">Vérifier les propositions de Claude</a><a href="/">Mes matchs</a></header>
<main>
<div class="bar" id="bar">Chargement…</div>
<div class="card" id="card"></div>
<p class="aide">Une joueuse suivie sans numéro sûr, vue à 4 moments (cercle jaune = le bonnet suivi). Tape le numéro
visible sur chaque vignette (Tab pour passer à la suivante, Entrée pour valider). Laisse vide si illisible, « x » si ce
n'est pas une joueuse de cette équipe. Chaque numéro donné numérote toute la chaîne de suivi et apprend au lecteur.</p>
<p><button class="sec" onclick="appliquer()">Appliquer mes réponses au rapport</button> <span id="app"></span></p>
</main>
<script>
const J=__JOB__, NOMS={A:"__NA__",B:"__NB__"};
let cur=null;
async function suivante(){
  const r=await (await fetch(`/tracking-3d/jobs/${J}/renforcer/suivante`)).json();
  document.getElementById('bar').innerHTML=
   `<span>Réponses : <b>${r.repondues??0}</b></span><span>Restantes : <b>${r.restantes??'–'}</b></span>`+
   `<span>Temps de suivi couvert par tes réponses : <b>${Math.round((r.temps_repondu_s||0)/60)} min</b> sur ${Math.round((r.temps_a_etiqueter_s||0)/60)}</span>`+
   `<span>Temps suivi avec un numéro (dernier calcul) : <b>${r.part_temps_numerote_pct??'–'} %</b></span>`;
  const c=document.getElementById('card');
  if(r.fini){cur=null;c.innerHTML=`<p class="ok"><b>Plus rien à étiqueter${r.raison?' : '+r.raison:''}.</b> Clique « Appliquer mes réponses ».</p>`;return}
  cur=r; const t=r.chaine;
  const lect=Object.keys(t.lectures||{}).length?(' · le lecteur hésite entre '+Object.keys(t.lectures).join(', ')):'';
  c.innerHTML=`<p><b>${NOMS[t.equipe]||t.equipe}</b>${t.gardienne?' (gardienne)':''} · suivie ${Math.round(t.duree_s)} s sans numéro sûr${lect}</p>
   <div class="grid">${t.vignettes.map((q,i)=>`<div class="v"><img src="/tracking-3d/jobs/${J}/renforcer/vignette?frame=${q[0]}&u=${q[1]}&v=${q[2]}&r=${q[3]}" alt="bonnet">
   <div><input id="n${i}" inputmode="numeric" autocomplete="off" placeholder="n°"></div>
   <div class="alt">image ${q[0]}</div></div>`).join('')}</div>
   <p style="margin-top:12px"><button class="go" onclick="valider()">Valider (Entrée)</button>
   <button class="sec" onclick="valider(true)">Passer (illisible)</button></p>`;
  document.getElementById('n0').focus();
  t.vignettes.forEach((q,i)=>document.getElementById('n'+i).addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();valider()}}));
}
async function valider(skip){
  if(!cur)return; const t=cur.chaine;
  const rep=t.vignettes.map((q,i)=>{const s=skip?'':document.getElementById('n'+i).value.trim().toLowerCase();
    return {frame:q[0],u:q[1],v:q[2],r:q[3],numero: s==='x'?'x':(/^\\d+$/.test(s)?parseInt(s):null)}});
  await fetch(`/tracking-3d/jobs/${J}/renforcer/reponse`,{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({cle:cur.cle,equipe:t.equipe,reponses:rep})});
  suivante();
}
async function appliquer(){
  const a=document.getElementById('app'); a.textContent='Calcul en cours (1 à 2 minutes)…';
  await fetch(`/tracking-3d/jobs/${J}/renforcer/appliquer`,{method:'POST'});
  const tick=async()=>{const r=await (await fetch(`/tracking-3d/jobs/${J}/renforcer/etat`)).json();
    if(r.etat==='en cours'){setTimeout(tick,4000);return}
    a.innerHTML=r.etat==='fini'?`<span class="ok">Fait : ${r.part_temps_numerote_pct} % du temps suivi avec un numéro, ${r.joueuses_numerotees_3d} joueuses numérotées (${r.reponses_utilisatrice} réponses).</span>`:('Erreur : '+(r.erreur||''));
    suivante()};
  setTimeout(tick,4000);
}
suivante();
</script></body></html>"""
