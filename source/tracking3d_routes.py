"""Tracking 3D : suivi des joueuses, temps de présence, numéros, ballon 3D sur vidéo fixe.

Parcours : téléverser une vidéo -> cliquer les repères du bassin sur une image (calibration
caméra) -> lancer l'analyse d'un segment -> rapport (statistiques, événements, cartes de
chaleur, reconstitution 3D, vidéo annotée). Les résultats sont privés à leur propriétaire.
"""
from __future__ import annotations

import csv
import json
import os
import shutil
import subprocess
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field
from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, Float, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from db import Base, SessionLocal, engine, get_db
from models import User

BASE_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=BASE_DIR / "templates")
router = APIRouter()

UPLOAD_ROOT = Path(os.getenv("UPLOAD_DIR", BASE_DIR / "uploads")) / "tracking3d"
MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "1024"))
WEB_DEMO_MODE = os.getenv("WEB_DEMO_MODE", "0") == "1"
# Hébergement gratuit : on limite la durée analysée pour rester dans le temps et la mémoire disponibles.
MAX_SEGMENT_S = float(os.getenv("TRACKING3D_MAX_SEGMENT_S", "90" if WEB_DEMO_MODE else "900"))
VIDEO_EXT = {".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi"}
RESULT_FILES = {
    "joueuses.csv": "text/csv", "evenements.csv": "text/csv", "trajectoires.csv": "text/csv",
    "ballon.csv": "text/csv", "resume.json": "application/json", "scene3d.json": "application/json",
    "cartes_chaleur.png": "image/png", "video_annotee_web.mp4": "video/mp4", "frame.jpg": "image/jpeg",
    "calibration_controle.jpg": "image/jpeg",
}
CAP_COLORS = {
    "blanc": [[0, 0, 185, 179, 60, 255]],
    "bleu": [[100, 120, 60, 128, 255, 255]],
    "bleu_fonce": [[100, 80, 25, 130, 255, 140]],
    "noir": [[0, 0, 0, 179, 255, 55]],
    "vert": [[40, 80, 60, 76, 255, 255]],
    "jaune": [[18, 110, 120, 34, 255, 255]],
}
COLOR_LABELS = {"blanc": "Blanc", "bleu": "Bleu", "bleu_fonce": "Bleu foncé", "noir": "Noir",
                "vert": "Vert", "jaune": "Jaune"}

# Les tâches lourdes passent une par une : l'instance gratuite n'a qu'un cœur et 512 Mo.
EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="tracking3d")
SESSION_FACTORY = SessionLocal     # remplaçable dans les tests
RUN_SYNC = os.getenv("TRACKING3D_SYNC", "0") == "1"


class Tracking3DJob(Base):
    __tablename__ = "tracking3d_jobs"
    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    token: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    title: Mapped[str] = mapped_column(String(200), default="")
    status: Mapped[str] = mapped_column(String(30), default="uploaded")   # uploaded/calibrated/queued/running/done/error
    progress: Mapped[int] = mapped_column(Integer, default=0)
    message: Mapped[str] = mapped_column(Text, default="")
    video_name: Mapped[str] = mapped_column(String(255), default="")
    width: Mapped[int] = mapped_column(Integer, default=0)
    height: Mapped[int] = mapped_column(Integer, default=0)
    fps: Mapped[float] = mapped_column(Float, default=0.0)
    duration_s: Mapped[float] = mapped_column(Float, default=0.0)
    calibration_json: Mapped[str] = mapped_column(Text, default="")
    params_json: Mapped[str] = mapped_column(Text, default="")
    summary_json: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))


Tracking3DJob.__table__.create(engine, checkfirst=True)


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
    d = _dir(job)
    for p in d.glob("video.*"):
        return p
    return None


def _render(request: Request, name: str, **ctx):
    return templates.TemplateResponse(request, name, {"request": request, "app_name": "AquaMetric",
                                                      "web_demo_mode": WEB_DEMO_MODE, **ctx})


def _job_dict(job: Tracking3DJob):
    return {"id": job.id, "status": job.status, "progress": job.progress, "message": job.message,
            "title": job.title, "duration_s": job.duration_s}


# ------------------------------------------------------------------ pages
@router.get("/tracking-3d", response_class=HTMLResponse)
def tracking_home(request: Request, db: Session = Depends(get_db)):
    user = _optional_user(request, db)
    jobs = []
    if user:
        jobs = db.scalars(select(Tracking3DJob).where(Tracking3DJob.owner_id == user.id)
                          .order_by(Tracking3DJob.id.desc()).limit(30)).all()
    return _render(request, "tracking3d_index.html", user=user, jobs=jobs, max_mb=MAX_UPLOAD_MB,
                   max_segment=MAX_SEGMENT_S)


@router.get("/tracking-3d/demo", response_class=HTMLResponse)
def tracking_demo(request: Request, db: Session = Depends(get_db)):
    user = _optional_user(request, db)
    scene = BASE_DIR / "static" / "tracking3d" / "demo_scene3d.json"
    data = json.loads(scene.read_text(encoding="utf-8"))
    summary = {"joueuses": data.get("stats", []), "possession_equipes": {}, "nb_passes":
               sum(e["type"] == "passe" for e in data.get("events", [])),
               "nb_tirs": sum(e["type"] == "tir" for e in data.get("events", [])),
               "nb_pertes": sum(e["type"].startswith("perte") for e in data.get("events", []))}
    return _render(request, "tracking3d_result.html", user=user, job=None, demo=True, summary=summary,
                   events=data.get("events", []), scene_url="/static/tracking3d/demo_scene3d.json",
                   files={}, heatmap_url=None, video_url=None)


@router.post("/tracking-3d/upload")
async def tracking_upload(request: Request, video: UploadFile = File(...), title: str = Form(""),
                          db: Session = Depends(get_db)):
    user = _user(request, db)
    ext = Path(video.filename or "").suffix.lower()
    if ext not in VIDEO_EXT:
        raise HTTPException(status_code=400, detail="Format vidéo non pris en charge (mp4, mov, webm, mkv, avi).")
    token = uuid.uuid4().hex
    d = UPLOAD_ROOT / token
    d.mkdir(parents=True, exist_ok=True)
    dest = d / f"video{ext}"
    size = 0
    limit = MAX_UPLOAD_MB * 1024 * 1024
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
    job = Tracking3DJob(owner_id=user.id, token=token, title=(title or video.filename or "Vidéo")[:200],
                        video_name=(video.filename or "")[:255], width=w, height=h, fps=float(fps),
                        duration_s=round(n / fps, 1) if fps else 0.0)
    db.add(job)
    db.commit()
    return RedirectResponse(f"/tracking-3d/jobs/{job.id}/calibrate", status_code=303)


@router.get("/tracking-3d/jobs/{job_id}/calibrate", response_class=HTMLResponse)
def tracking_calibrate_page(job_id: int, request: Request, db: Session = Depends(get_db)):
    user = _user(request, db)
    job = _job(db, user, job_id)
    calib = json.loads(job.calibration_json) if job.calibration_json else None
    return _render(request, "tracking3d_calibrate.html", user=user, job=job, calib=calib,
                   colors=COLOR_LABELS, max_segment=MAX_SEGMENT_S)


class CalibPoint(BaseModel):
    u: float
    v: float
    x: float
    y: float


class CalibPayload(BaseModel):
    points: list[CalibPoint] = Field(min_length=4, max_length=40)
    length: float = Field(25.0, ge=10, le=40)
    width: float = Field(20.0, ge=8, le=30)


@router.post("/tracking-3d/jobs/{job_id}/calibration")
def tracking_calibration(job_id: int, payload: CalibPayload, request: Request, db: Session = Depends(get_db)):
    user = _user(request, db)
    job = _job(db, user, job_id)
    import numpy as np
    from tracking3d.camera import calibrate_from_points
    img = np.array([[p.u, p.v] for p in payload.points], float)
    pool = np.array([[p.x, p.y] for p in payload.points], float)
    try:
        cam = calibrate_from_points(img, pool, (job.width, job.height))
    except RuntimeError as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=422)
    L, W = payload.length, payload.width
    grid = []
    for x in [0, 2, 5, 6, L / 2, L - 6, L - 5, L - 2, L]:
        grid.append(cam.project(np.array([[x, 0, 0], [x, W, 0]], float)).round(1).tolist())
    for y in (0, W / 2, W):
        grid.append(cam.project(np.array([[0, y, 0], [L, y, 0]], float)).round(1).tolist())
    goals = []
    for gx in (0, L):
        goals.append(cam.project(np.array([[gx, W / 2 - 1.5, 0], [gx, W / 2 - 1.5, 0.9],
                                           [gx, W / 2 + 1.5, 0.9], [gx, W / 2 + 1.5, 0]], float)).round(1).tolist())
    job.calibration_json = json.dumps({"points": [p.model_dump() for p in payload.points], "length": L, "width": W,
                                       "camera": cam.to_dict()})
    if job.status in ("uploaded", "error", "calibrated", "done"):
        job.status = "calibrated"
    db.commit()
    return {"ok": True, "reproj_error_px": round(cam.reproj_error_px, 2), "focal_px": round(float(cam.K[0, 0])),
            "camera_height_m": round(float(cam.center[2]), 1), "camera_distance_m": round(float(-cam.center[1]), 1),
            "grid": grid, "goals": goals}


class StartPayload(BaseModel):
    start_s: float = Field(0.0, ge=0)
    end_s: float | None = None
    team_a_name: str = Field("Blancs", max_length=40)
    team_a_color: str = "blanc"
    team_b_name: str = Field("Bleus", max_length=40)
    team_b_color: str = "bleu"
    team_a_defends_left: bool = True
    ocr: bool = True
    overlay: bool = True


@router.post("/tracking-3d/jobs/{job_id}/start")
def tracking_start(job_id: int, payload: StartPayload, request: Request, db: Session = Depends(get_db)):
    user = _user(request, db)
    job = _job(db, user, job_id)
    if not job.calibration_json:
        raise HTTPException(status_code=409, detail="Calibrer le bassin avant de lancer l'analyse.")
    if job.status in ("queued", "running"):
        raise HTTPException(status_code=409, detail="Analyse déjà en cours.")
    if payload.team_a_color not in CAP_COLORS or payload.team_b_color not in CAP_COLORS:
        raise HTTPException(status_code=400, detail="Couleur de bonnet inconnue.")
    if payload.team_a_color == payload.team_b_color:
        raise HTTPException(status_code=400, detail="Les deux équipes doivent avoir des bonnets de couleurs différentes.")
    start = min(payload.start_s, max(0.0, job.duration_s - 1))
    end = payload.end_s if payload.end_s and payload.end_s > start else job.duration_s
    end = min(end, job.duration_s or end, start + MAX_SEGMENT_S)
    params = payload.model_dump()
    params.update(start_s=start, end_s=end)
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
def tracking_status(job_id: int, request: Request, db: Session = Depends(get_db)):
    user = _user(request, db)
    return _job_dict(_job(db, user, job_id))


@router.get("/tracking-3d/jobs/{job_id}", response_class=HTMLResponse)
def tracking_result(job_id: int, request: Request, db: Session = Depends(get_db)):
    user = _user(request, db)
    job = _job(db, user, job_id)
    if job.status != "done":
        if job.status in ("uploaded", "calibrated", "error") and not job.params_json:
            return RedirectResponse(f"/tracking-3d/jobs/{job.id}/calibrate", status_code=303)
        return _render(request, "tracking3d_result.html", user=user, job=job, demo=False, summary=None,
                       events=[], scene_url=None, files={}, heatmap_url=None, video_url=None)
    out = _dir(job) / "resultats"
    summary = json.loads((out / "resume.json").read_text(encoding="utf-8")) if (out / "resume.json").exists() else {}
    events = []
    if (out / "evenements.csv").exists():
        with (out / "evenements.csv").open(encoding="utf-8-sig") as fh:
            events = list(csv.DictReader(fh, delimiter=";"))
    base = f"/tracking-3d/jobs/{job.id}/files/"
    files = {k: base + k for k in RESULT_FILES if (out / k).exists() and k.endswith((".csv", ".json"))}
    return _render(request, "tracking3d_result.html", user=user, job=job, demo=False, summary=summary,
                   events=events, scene_url=base + "scene3d.json" if (out / "scene3d.json").exists() else None,
                   files=files, heatmap_url=base + "cartes_chaleur.png" if (out / "cartes_chaleur.png").exists() else None,
                   video_url=base + "video_annotee_web.mp4" if (out / "video_annotee_web.mp4").exists() else None)


@router.get("/tracking-3d/jobs/{job_id}/files/{name}")
def tracking_file(job_id: int, name: str, request: Request, db: Session = Depends(get_db)):
    user = _user(request, db)
    job = _job(db, user, job_id)
    if name not in RESULT_FILES:
        raise HTTPException(status_code=404)
    path = (_dir(job) / name) if name == "frame.jpg" else (_dir(job) / "resultats" / name)
    if not path.exists():
        raise HTTPException(status_code=404)
    return FileResponse(path, media_type=RESULT_FILES[name], filename=name if name.endswith(".csv") else None)


@router.post("/tracking-3d/jobs/{job_id}/delete")
def tracking_delete(job_id: int, request: Request, db: Session = Depends(get_db)):
    user = _user(request, db)
    job = _job(db, user, job_id)
    if job.status in ("queued", "running"):
        raise HTTPException(status_code=409, detail="Analyse en cours.")
    shutil.rmtree(_dir(job), ignore_errors=True)
    db.delete(job)
    db.commit()
    return RedirectResponse("/tracking-3d", status_code=303)


# ------------------------------------------------------------------ worker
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
    from tracking3d.camera import Camera
    from tracking3d.config import Config, ColorRange, PoolConfig, TeamConfig
    from tracking3d.pipeline import run

    db = SESSION_FACTORY()
    try:
        job = db.get(Tracking3DJob, job_id)
        if not job:
            return
        calib = json.loads(job.calibration_json)
        params = json.loads(job.params_json)
        d = _dir(job)
        video = _video_path(job)
    finally:
        db.close()
    _update(job_id, status="running", progress=1, message="Préparation")
    try:
        cfg = Config()
        cfg.pool = PoolConfig(length=calib["length"], width=calib["width"])
        cfg.team_a = TeamConfig(params["team_a_name"] or "Équipe A", "P", ColorRange(CAP_COLORS[params["team_a_color"]]),
                                bool(params["team_a_defends_left"]))
        cfg.team_b = TeamConfig(params["team_b_name"] or "Équipe B", "D", ColorRange(CAP_COLORS[params["team_b_color"]]),
                                not bool(params["team_a_defends_left"]))
        cam = Camera.from_dict(calib["camera"])
        last = {"p": -1}

        def progress(pct, msg):
            if pct != last["p"]:
                last["p"] = pct
                _update(job_id, progress=min(99, pct), message=msg)

        res = run(video, cam, d / "resultats", cfg, start_s=params["start_s"], end_s=params["end_s"],
                  overlay=params.get("overlay", True), ocr=params.get("ocr", True), log=lambda *a: None,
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
        _update(job_id, status="error", message=f"Échec de l'analyse : {e}")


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
