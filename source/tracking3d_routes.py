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
from services.video_action_provider import video_workers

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
router = APIRouter()

UPLOAD_ROOT = Path(os.getenv("UPLOAD_DIR", BASE_DIR / "uploads")) / "tracking3d"
MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "1024"))
WEB_DEMO_MODE = os.getenv("WEB_DEMO_MODE", "0") == "1"
# Hébergement gratuit : on limite la durée analysée par le tracking (calcul local, 1 cœur).
MAX_SEGMENT_S = float(os.getenv("TRACKING3D_MAX_SEGMENT_S", "90" if WEB_DEMO_MODE else "900"))
# Le calcul Gemini se fait chez Google : seule la durée totale demandée est bornée.
MAX_YOUTUBE_S = float(os.getenv("TRACKING3D_MAX_YOUTUBE_S", str(3 * 3600)))
VIDEO_EXT = {".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi"}
MODES = {"youtube": "Lien YouTube · Gemini", "tracking": "Fichier · Tracking 3D", "both": "Les deux"}
RESULT_FILES = {
    "joueuses.csv": "text/csv", "evenements.csv": "text/csv", "trajectoires.csv": "text/csv",
    "ballon.csv": "text/csv", "resume.json": "application/json", "scene3d.json": "application/json",
    "cartes_chaleur.png": "image/png", "video_annotee_web.mp4": "video/mp4", "frame.jpg": "image/jpeg",
}
CAP_COLORS = {
    # Plages élargies sur un vrai match (balance des blancs chaude, bonnets à l'ombre) :
    # blanc peu saturé dès V=115 ; foncé = toute teinte sombre (V<=100), en plus du bleu marine classique.
    "blanc": [[0, 0, 115, 62, 62, 255], [96, 0, 115, 179, 62, 255]],
    "bleu": [[100, 120, 60, 128, 255, 255]],
    "bleu_fonce": [[100, 80, 25, 130, 255, 140], [0, 0, 0, 59, 130, 100], [96, 0, 0, 179, 130, 100]],
    "noir": [[0, 0, 0, 179, 255, 55]],
    "vert": [[40, 80, 60, 76, 255, 255]],
    "jaune": [[18, 80, 110, 35, 255, 255]],
}
COLOR_LABELS = {"blanc": "Blanc", "bleu": "Bleu", "bleu_fonce": "Bleu foncé", "noir": "Noir", "vert": "Vert", "jaune": "Jaune"}
# Couleur du ballon : jaune (classique) ou rose/magenta (ballons récents).
BALL_COLORS = {"jaune": [[18, 110, 120, 34, 255, 255]], "rose": [[145, 50, 90, 165, 255, 255]]}
BALL_LABELS = {"jaune": "Jaune", "rose": "Rose / magenta"}

# Tracking : une tâche à la fois (instance gratuite : 1 cœur, 512 Mo).
EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="tracking3d")
# Gemini : surtout de l'attente réseau, file séparée pour ne pas bloquer derrière le tracking.
GEMINI_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="tracking3d-gemini")
SESSION_FACTORY = SessionLocal     # remplaçable dans les tests
RUN_SYNC = os.getenv("TRACKING3D_SYNC", "0") == "1"


class Tracking3DJob(Base):
    __tablename__ = "tracking3d_jobs"
    __table_args__ = {"extend_existing": True}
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
    __table_args__ = {"extend_existing": True}
    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("tracking3d_jobs.id"), unique=True, index=True)
    status: Mapped[str] = mapped_column(String(30), default="queued")   # queued/running/complete/partial/failed/not_configured
    message: Mapped[str] = mapped_column(Text, default="")
    model: Mapped[str] = mapped_column(String(80), default="")
    segments_json: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[float] = mapped_column(Float, default=0.0)


_SCHEMA_READY = {"done": False}


def _ensure_schema(bind):
    """Tables créées par Base.metadata.create_all de main.py (modèles déclarés sur Base).
    Ici, au premier appel seulement : création si absente et ajout des colonnes apparues
    après une première version (sans Alembic). Jamais à l'import : la table « users »
    peut ne pas encore exister sur une base neuve."""
    if _SCHEMA_READY["done"]:
        return
    try:
        Tracking3DJob.__table__.create(bind, checkfirst=True)
        Tracking3DGeminiRun.__table__.create(bind, checkfirst=True)
        have = {c["name"] for c in inspect(bind).get_columns("tracking3d_jobs")}
        extra = {"mode": "VARCHAR(20) DEFAULT 'tracking'", "youtube_url": "VARCHAR(200) DEFAULT ''",
                 "yt_start_s": "FLOAT DEFAULT 0", "yt_end_s": "FLOAT DEFAULT 0", "offset_s": "FLOAT",
                 "team_a_name": "VARCHAR(40) DEFAULT 'Blancs'", "team_b_name": "VARCHAR(40) DEFAULT 'Bleus'"}
        with bind.begin() as conn:
            for name, ddl in extra.items():
                if name not in have:
                    conn.execute(text(f"ALTER TABLE tracking3d_jobs ADD COLUMN {name} {ddl}"))
        _SCHEMA_READY["done"] = True
    except Exception as exc:  # ne jamais bloquer les autres pages
        print(f"[tracking3d] schéma non vérifié : {exc}")


def _schema(db: Session = Depends(get_db)):
    _ensure_schema(db.get_bind())
    return db


# ------------------------------------------------------------------ helpers
def _user(request: Request, db: Session) -> User:
    uid = request.session.get("user_id")
    user = db.get(User, uid) if uid else None
    if not user:
        raise HTTPException(status_code=401, detail="Login required")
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
    """Le chemin YouTube exige une clé Gemini (les moteurs d'images gratuits ne lisent pas YouTube)."""
    try:
        from services.video_action_provider import gemini_ready, provider_configuration
        cfg = dict(provider_configuration())
        if cfg.get("configured") and not gemini_ready():
            cfg.update(configured=False, message="L'analyse d'un lien YouTube exige une clé Gemini (GEMINI_API_KEY) sur ce serveur.")
        return cfg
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
    ext = Path(video.filename or "").suffix.lower()
    if ext not in VIDEO_EXT:
        raise HTTPException(status_code=400, detail="Format vidéo non pris en charge (mp4, mov, webm, mkv, avi).")
    d.mkdir(parents=True, exist_ok=True)
    dest = d / f"video{ext}"
    size, limit = 0, MAX_UPLOAD_MB * 1024 * 1024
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
    return {"width": w, "height": h, "fps": float(fps), "duration_s": round(n / fps, 1) if fps else 0.0,
            "video_name": (video.filename or "")[:255]}


def _clean_name(value, default):
    value = " ".join(str(value or "").split())[:40]
    return value or default


# ------------------------------------------------------------------ pages
@router.get("/tracking-3d", response_class=HTMLResponse)
def tracking_home(request: Request, db: Session = Depends(_schema)):
    user = _optional_user(request, db)
    jobs = []
    if user:
        jobs = db.scalars(select(Tracking3DJob).where(Tracking3DJob.owner_id == user.id)
                          .order_by(Tracking3DJob.id.desc()).limit(30)).all()
    gem = _gemini_config()
    return _render(request, "tracking3d_index.html", user=user, jobs=jobs, max_mb=MAX_UPLOAD_MB,
                   max_segment=MAX_SEGMENT_S, gemini_ready=bool(gem.get("configured")),
                   gemini_message=gem.get("message", ""), modes=MODES)


@router.get("/tracking-3d/demo", response_class=HTMLResponse)
def tracking_demo(request: Request, db: Session = Depends(_schema)):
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
                       save_player_stats: str = Form(""), match_date: str = Form(""),
                       video: UploadFile | None = File(None), db: Session = Depends(_schema)):
    user = _user(request, db)
    from tracking3d.youtube import YouTubeLinkError, normalize_youtube_url, parse_clock
    if mode not in MODES:
        raise HTTPException(status_code=400, detail="Chemin d'analyse inconnu.")
    has_file = video is not None and bool(video.filename)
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
        if not has_file:
            raise HTTPException(status_code=400, detail="Joindre le fichier vidéo du match pour le Tracking 3D.")
        meta = await _store_video(video, _dir(job))
        for k, v in meta.items():
            setattr(job, k, v)
    job.title = (title or (video.filename if has_file else "") or job.youtube_url or "Analyse")[:200]
    import re as _re
    md = match_date.strip()[:10]
    job.params_json = json.dumps({"save_player_stats": save_player_stats in ("on", "1", "true", "True"),
                                  "match_date": md if _re.fullmatch(r"\d{4}-\d{2}-\d{2}", md) else None})
    if mode == "youtube":
        job.status, job.message = "gemini_only", ""
    db.add(job)
    db.commit()
    if mode in ("youtube", "both"):
        db.add(Tracking3DGeminiRun(job_id=job.id, status="queued", message="En file d'attente",
                                   model=_gemini_config().get("model", ""), updated_at=time.time()))
        db.commit()
        _submit_gemini(job.id)
    target = f"/tracking-3d/jobs/{job.id}" + ("/calibrate" if mode != "youtube" else "")
    return RedirectResponse(target, status_code=303)


@router.post("/tracking-3d/upload")
async def tracking_upload(request: Request, video: UploadFile = File(...), title: str = Form(""),
                          db: Session = Depends(_schema)):
    """Compatibilité : chemin « fichier · Tracking 3D » seul."""
    return await tracking_new(request, mode="tracking", title=title, youtube_url="", yt_start="", yt_end="",
                              offset="", team_a_name="Blancs", team_b_name="Bleus", save_player_stats="",
                              match_date="", video=video, db=db)


@router.get("/tracking-3d/jobs/{job_id}/calibrate", response_class=HTMLResponse)
def tracking_calibrate_page(job_id: int, request: Request, db: Session = Depends(_schema)):
    user = _user(request, db)
    job = _job(db, user, job_id)
    if job.mode == "youtube":
        return RedirectResponse(f"/tracking-3d/jobs/{job.id}", status_code=303)
    # Page « Réglages » : aucune mesure manuelle, la calibration du bassin est calculée pendant l'analyse.
    return _render(request, "tracking3d_calibrate.html", user=user, job=job,
                   colors=COLOR_LABELS, ball_colors=BALL_LABELS, max_segment=MAX_SEGMENT_S)


class StartPayload(BaseModel):
    start_s: float = Field(0.0, ge=0)
    end_s: float | None = None
    team_a_name: str = Field("", max_length=40)
    team_a_color: str = "blanc"
    team_b_name: str = Field("", max_length=40)
    team_b_color: str = "bleu"
    team_a_defends_left: bool = True
    ocr: bool = True
    overlay: bool = True
    ball_color: str = "jaune"
    # Calibration toujours automatique (aucun repère cliqué, caméra fixe ou mobile) : seules les
    # dimensions du bassin sont demandées.
    pool_length: float = Field(25.0, ge=10, le=40)
    pool_width: float = Field(20.0, ge=8, le=30)
    # option : enregistrer les statistiques des joueuses identifiées dans leurs fiches
    save_player_stats: bool | None = None     # None = garder le choix fait à la création
    match_date: str | None = Field(None, max_length=10, pattern=r"^(\d{4}-\d{2}-\d{2})?$")


@router.post("/tracking-3d/jobs/{job_id}/start")
def tracking_start(job_id: int, payload: StartPayload, request: Request, db: Session = Depends(_schema)):
    user = _user(request, db)
    job = _job(db, user, job_id)
    if job.mode == "youtube":
        raise HTTPException(status_code=409, detail="Ce chemin n'a pas de fichier vidéo à analyser.")
    if job.status in ("queued", "running"):
        raise HTTPException(status_code=409, detail="Analyse déjà en cours.")
    if payload.team_a_color not in CAP_COLORS or payload.team_b_color not in CAP_COLORS:
        raise HTTPException(status_code=400, detail="Couleur de bonnet inconnue.")
    if payload.team_a_color == payload.team_b_color:
        raise HTTPException(status_code=400, detail="Les deux équipes doivent avoir des bonnets de couleurs différentes.")
    if payload.ball_color not in BALL_COLORS:
        raise HTTPException(status_code=400, detail="Couleur de ballon inconnue.")
    if payload.ball_color == "jaune" and "jaune" in (payload.team_a_color, payload.team_b_color):
        raise HTTPException(status_code=400, detail="Bonnets jaunes et ballon jaune se confondent : indiquer la vraie couleur du ballon.")
    start = min(payload.start_s, max(0.0, job.duration_s - 1))
    end = payload.end_s if payload.end_s and payload.end_s > start else job.duration_s
    end = min(end, job.duration_s or end, start + MAX_SEGMENT_S)
    # Mêmes noms d'équipes pour les deux sources : Gemini « for » = équipe A, « against » = équipe B.
    job.team_a_name = _clean_name(payload.team_a_name, job.team_a_name)
    job.team_b_name = _clean_name(payload.team_b_name, job.team_b_name)
    previous = json.loads(job.params_json or "{}")
    params = payload.model_dump()
    if params.get("save_player_stats") is None:
        params["save_player_stats"] = bool(previous.get("save_player_stats"))
    if not params.get("match_date"):
        params["match_date"] = previous.get("match_date")
    params.update(start_s=start, end_s=end, team_a_name=job.team_a_name, team_b_name=job.team_b_name)
    job.params_json = json.dumps(params)
    job.status, job.progress = "queued", 0
    job.message = f"En file d'attente (segment {start:.0f}–{end:.0f} s)"
    db.commit()
    if RUN_SYNC:
        _run_job(job.id)
    else:
        EXECUTOR.submit(_run_job, job.id)
    return {"ok": True, "status_url": f"/tracking-3d/jobs/{job.id}/status", "start_s": start, "end_s": end}


@router.get("/tracking-3d/jobs/{job_id}/status")
def tracking_status(job_id: int, request: Request, db: Session = Depends(_schema)):
    user = _user(request, db)
    job = _job(db, user, job_id)
    return _job_dict(job, _gemini_run(db, job))


@router.post("/tracking-3d/jobs/{job_id}/gemini/resume")
def tracking_gemini_resume(job_id: int, request: Request, db: Session = Depends(_schema)):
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
def tracking_offset(job_id: int, request: Request, offset: str = Form(""), db: Session = Depends(_schema)):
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
def tracking_result(job_id: int, request: Request, db: Session = Depends(_schema)):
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
    gemini = _gemini_state(run)
    fusion = _fusion_for(job, run) if (tracking_done or (gemini and gemini["completed"])) else None
    if fusion and fusion["events"]:
        files["actions_fusionnees.csv"] = f"/tracking-3d/jobs/{job.id}/fusion.csv"
        files["actions_fusionnees.json"] = f"/tracking-3d/jobs/{job.id}/fusion.json"
    saved_players = []
    if tracking_done or (gemini and gemini["completed"]):
        try:
            from player_video_stats import PlayerVideoMatchStat, ensure_schema
            from models import PlayerIntelligenceProfile
            ensure_schema(db.get_bind())
            for st in db.scalars(select(PlayerVideoMatchStat).where(PlayerVideoMatchStat.job_id == job.id,
                                                                     PlayerVideoMatchStat.owner_id == user.id)).all():
                prof = db.get(PlayerIntelligenceProfile, st.profile_id)
                saved_players.append({"name": prof.canonical_name if prof else "?", "profile_id": st.profile_id,
                                      "cap": st.cap_number, "team": st.team_name, "label": st.player_label,
                                      "match": st.match_label, "source": st.identity_source})
        except Exception:  # pragma: no cover
            saved_players = []
    return _render(request, "tracking3d_result.html", user=user, job=job, demo=False, summary=summary,
                   saved_players=saved_players, saved_now=request.query_params.get("enregistrees"),
                   fusion=fusion, gemini=gemini, has_tracking=job.mode != "youtube", has_gemini=run is not None,
                   tracking_done=tracking_done,
                   scene_url=base + "scene3d.json" if tracking_done and (out / "scene3d.json").exists() else None,
                   files=files,
                   heatmap_url=base + "cartes_chaleur.png" if tracking_done and (out / "cartes_chaleur.png").exists() else None,
                   video_url=base + "video_annotee_web.mp4" if tracking_done and (out / "video_annotee_web.mp4").exists() else None)


FUSION_COLUMNS = ["t_fichier", "t_youtube", "type", "equipe", "acteur", "acteur_suggere", "receveur", "bonnet_gemini",
                  "vitesse_kmh", "hauteur_max_m", "distance_m", "cadre", "zone", "geste", "source", "compte",
                  "confiance", "preuve", "note"]


@router.get("/tracking-3d/jobs/{job_id}/fusion.csv")
def tracking_fusion_csv(job_id: int, request: Request, db: Session = Depends(_schema)):
    user = _user(request, db)
    job = _job(db, user, job_id)
    fusion = _fusion_for(job, _gemini_run(db, job))
    buf = io.StringIO()
    wr = csv.DictWriter(buf, fieldnames=FUSION_COLUMNS, delimiter=";", extrasaction="ignore")
    wr.writeheader()
    for r in fusion["events"]:
        wr.writerow({**r, "source": {"both": "les deux", "tracking": "tracking", "gemini": "gemini"}[r["source"]]})
    return Response("﻿" + buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="actions_fusionnees.csv"'})


@router.get("/tracking-3d/jobs/{job_id}/fusion.json")
def tracking_fusion_json(job_id: int, request: Request, db: Session = Depends(_schema)):
    user = _user(request, db)
    job = _job(db, user, job_id)
    return _fusion_for(job, _gemini_run(db, job))


@router.get("/tracking-3d/jobs/{job_id}/files/{name}")
def tracking_file(job_id: int, name: str, request: Request, db: Session = Depends(_schema)):
    user = _user(request, db)
    job = _job(db, user, job_id)
    if name not in RESULT_FILES:
        raise HTTPException(status_code=404)
    path = (_dir(job) / name) if name == "frame.jpg" else (_dir(job) / "resultats" / name)
    if not path.exists():
        raise HTTPException(status_code=404)
    return FileResponse(path, media_type=RESULT_FILES[name], filename=name if name.endswith(".csv") else None)


@router.post("/tracking-3d/jobs/{job_id}/delete")
def tracking_delete(job_id: int, request: Request, db: Session = Depends(_schema)):
    user = _user(request, db)
    job = _job(db, user, job_id)
    run = _gemini_run(db, job)
    if job.status in ("queued", "running") or (run and _gemini_state(run)["active"]):
        raise HTTPException(status_code=409, detail="Analyse en cours.")
    shutil.rmtree(_dir(job), ignore_errors=True)
    if run:
        db.delete(run)
    db.delete(job)
    db.commit()
    return RedirectResponse("/tracking-3d", status_code=303)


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


def _run_job(job_id: int):
    from tracking3d.config import ColorRange, Config, PoolConfig, TeamConfig
    from tracking3d.pipeline import run

    db = SESSION_FACTORY()
    try:
        job = db.get(Tracking3DJob, job_id)
        if not job:
            return
        params = json.loads(job.params_json)
        d = _dir(job)
        video = _video_path(job)
    finally:
        db.close()
    _update(job_id, status="running", progress=1, message="Préparation")
    try:
        cfg = Config()
        cfg.pool = PoolConfig(length=float(params.get("pool_length", 25)), width=float(params.get("pool_width", 20)))
        cfg.team_a = TeamConfig(params["team_a_name"] or "Équipe A", "P", ColorRange(CAP_COLORS[params["team_a_color"]]),
                                bool(params["team_a_defends_left"]))
        cfg.team_b = TeamConfig(params["team_b_name"] or "Équipe B", "D", ColorRange(CAP_COLORS[params["team_b_color"]]),
                                not bool(params["team_a_defends_left"]))
        cfg.ball = ColorRange(BALL_COLORS.get(params.get("ball_color", "jaune"), BALL_COLORS["jaune"]))
        last = {"p": -1}

        def progress(pct, msg):
            # Le message change aussi quand le pourcentage reste le même (ex. ajustement global de la
            # calibration, plusieurs minutes) : sinon la page semble bloquée. Au plus une écriture / 3 s.
            now = time.monotonic()
            if pct != last["p"] or (msg != last.get("m") and now - last.get("t", 0.0) >= 3.0):
                last.update(p=pct, m=msg, t=now)
                _update(job_id, progress=min(99, pct), message=msg)

        # Calibration 100 % automatique (caméra fixe, panoramique ou zoom) : une caméra par image, sans aucun
        # repère cliqué (tracking3d/autocalib.py).
        # Le résultat est gardé : relancer un autre segment de la même vidéo ne le recalcule pas.
        from tracking3d.autocalib import AutoCalibError, PiecewiseTrack, auto_calibrate_long
        track_file = d / "camera_track.json"
        cam = None
        if track_file.exists():
            try:
                saved = json.loads(track_file.read_text(encoding="utf-8"))
                tr = PiecewiseTrack.from_dict(saved)
                if saved.get("bassin") == [cfg.pool.length, cfg.pool.width] and \
                        tr.times[0] <= params["start_s"] + 2 and tr.times[-1] >= params["end_s"] - 2:
                    cam = tr
            except (ValueError, KeyError):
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
            track_file.write_text(json.dumps(saved), encoding="utf-8")
        inner = progress
        progress = lambda p, m: inner(40 + int(p * 0.6), m)  # noqa: E731

        # Logiciel local avec le module IA installé : détection réseau (YOLO) fusionnée avec la couleur.
        yolo = os.getenv("AQUAMETRIC_YOLO_MODEL") or None
        run(video, cam, d / "resultats", cfg, start_s=params["start_s"], end_s=params["end_s"],
            overlay=params.get("overlay", True), ocr=params.get("ocr", True), yolo=yolo, log=lambda *a: None,
            progress=progress)
        out = d / "resultats"
        raw = out / "video_annotee.mp4"
        if raw.exists():
            _update(job_id, progress=96, message="Conversion de la vidéo annotée pour le navigateur")
            _transcode_for_web(raw, out / "video_annotee_web.mp4")
        summary = json.loads((out / "resume.json").read_text(encoding="utf-8"))
        brief = {k: summary.get(k) for k in ("duree_s", "nb_passes", "nb_tirs", "nb_pertes", "ballon_detecte_pct")}
        brief["nb_joueuses"] = len(summary.get("joueuses", []))
        _update(job_id, status="done", progress=100, message="Analyse terminée", summary_json=json.dumps(brief))
    except Exception as e:  # noqa: BLE001 - message affiché au propriétaire
        # R27 : trace complète gardée dans le dossier de l'analyse (diagnostic d'une panne).
        try:
            import traceback
            (d / "erreur.txt").write_text(traceback.format_exc(), encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass
        _update(job_id, status="error", message=f"Échec de l'analyse : {e}")
        return
    if params.get("save_player_stats"):
        try:
            from player_video_stats import auto_save
            res = auto_save(job_id, SESSION_FACTORY) or {}
            n, anon = res.get("saved", 0), res.get("anonymes", 0)
            _update(job_id, message=f"Analyse terminée · {n} fiche{'s' if n > 1 else ''} joueuse{'s' if n > 1 else ''} "
                    f"enregistrée{'s' if n > 1 else ''} automatiquement"
                    + (f" · {anon} piste{'s' if anon > 1 else ''} sans identité prouvée (comptée{'s' if anon > 1 else ''} pour l'équipe)" if anon else ""))
        except Exception as e:  # noqa: BLE001 - l'analyse reste valable
            _update(job_id, message=f"Analyse terminée · fiches joueuses non enregistrées ({e})")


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
        r = subprocess.run([ff, "-y", "-loglevel", "error", "-i", str(src), "-c:v", "libx264", "-preset", "veryfast",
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
    """Une séquence via le module YouTube direct existant : bornes côté Gemini, rythme par minute,
    modèles de secours, puis normalize_observations (une action n'appartient qu'à sa séquence)."""
    from services.video_action_provider import VideoActionError
    from services.youtube_direct_actions import analyze_public_youtube_segment
    try:
        result = analyze_public_youtube_segment(url, dict(segment), team=team, opponent=opponent)
        return {"status": "complete", "result": result}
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
        with ThreadPoolExecutor(max_workers=video_workers(), thread_name_prefix="t3d-gemini-seg") as pool:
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
        if done_n and json.loads(job.params_json or "{}").get("save_player_stats"):
            try:
                from player_video_stats import auto_save
                res = auto_save(job_id, SESSION_FACTORY) or {}
                run.message += f" {res.get('saved', 0)} fiche(s) joueuse(s) enregistrée(s) automatiquement."
                db.commit()
            except Exception as e:  # noqa: BLE001
                run.message += f" Fiches joueuses non enregistrées ({e})."
                db.commit()
    except Exception as e:  # noqa: BLE001
        db.rollback()
        run = db.scalar(select(Tracking3DGeminiRun).where(Tracking3DGeminiRun.job_id == job_id))
        if run:
            run.status, run.message, run.updated_at = "failed", f"Analyse Gemini interrompue : {e}", time.time()
            db.commit()
    finally:
        db.close()
