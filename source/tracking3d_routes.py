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
                   local_app=os.getenv("AQUAMETRIC_LOCAL", "0") == "1")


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
    start = min(payload.start_s, max(0.0, job.duration_s - 1))
    end = payload.end_s if payload.end_s and payload.end_s > start else job.duration_s
    end = min(end, job.duration_s or end, start + MAX_SEGMENT_S)
    # Mêmes noms d'équipes pour les deux sources : Gemini « for » = équipe A, « against » = équipe B.
    job.team_a_name = _clean_name(payload.team_a_name, job.team_a_name)
    job.team_b_name = _clean_name(payload.team_b_name, job.team_b_name)
    params = payload.model_dump()
    params.update(start_s=start, end_s=end, team_a_name=job.team_a_name, team_b_name=job.team_b_name)
    job.params_json = json.dumps(params)
    job.status, job.progress = "queued", 0
    job.message = f"En file d'attente (segment {start:.0f}–{end:.0f} s)"
    db.commit()
    _submit_job(job.id)
    return {"ok": True, "status_url": f"/tracking-3d/jobs/{job.id}/status", "start_s": start, "end_s": end}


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


def _config_from_params(params: dict):
    from tracking3d.config import ColorRange, Config, PoolConfig, TeamConfig
    cfg = Config()
    cfg.pool = PoolConfig(length=float(params.get("pool_length", 25)), width=float(params.get("pool_width", 20)))
    cfg.team_a = TeamConfig(params.get("team_a_name") or "Équipe A", "P",
                            ColorRange(CAP_COLORS[params.get("team_a_color", "blanc")]),
                            bool(params.get("team_a_defends_left", True)))
    cfg.team_b = TeamConfig(params.get("team_b_name") or "Équipe B", "D",
                            ColorRange(CAP_COLORS[params.get("team_b_color", "bleu")]),
                            not bool(params.get("team_a_defends_left", True)))
    cfg.ball = ColorRange(BALL_COLORS.get(params.get("ball_color", "jaune"), BALL_COLORS["jaune"]))
    ht = params.get("halftime_s")
    cfg.halftime_s = float(ht) if ht not in (None, "") else None
    return cfg


@router.get("/tracking-3d/jobs/{job_id}/diagnostic")
def tracking_diagnostic(job_id: int, request: Request, t: float = 60.0, masque: str = "",
                        a: str = "", b: str = "", ballon: str = "", db: Session = Depends(get_db)):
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
    cam = None
    track_file = _dir(job) / "camera_track.json"
    if track_file.exists():
        from tracking3d.calib_check import load_track
        track = load_track(json.loads(track_file.read_text(encoding="utf-8")))
        cam = track.camera_at(float(t))
    img = frame.copy()
    if cam is not None:
        L, W = cfg.pool.length, cfg.pool.width
        lines = [[(x, 0), (x, W)] for x in (0, 2, 5, 6, L / 2, L - 6, L - 5, L - 2, L)] + \
                [[(0, y), (L, y)] for y in (0, W)]
        for (x0, y0), (x1, y1) in lines:
            pts = np.array([[x0 + (x1 - x0) * k / 20, y0 + (y1 - y0) * k / 20, 0] for k in range(21)], float)
            P = cam.project(pts)
            ok_ = np.all(np.isfinite(P), axis=1) & (np.abs(P).max(axis=1) < 1e5)
            col = (0, 0, 255) if x0 in (0, L) and x1 in (0, L) and y0 == y1 else (0, 255, 255)
            for a, b in zip(P[:-1][ok_[:-1] & ok_[1:]], P[1:][ok_[:-1] & ok_[1:]]):
                cv2.line(img, tuple(int(v) for v in a), tuple(int(v) for v in b), col, 2)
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
    from fastapi.responses import Response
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
    """Relance, dans l'ordre, les analyses interrompues par un redémarrage du logiciel (la calibration déjà
    calculée est réutilisée : camera_track.json). Retourne les identifiants relancés."""
    rows = db.scalars(select(Tracking3DJob).where(Tracking3DJob.owner_id == owner_id,
                                                  Tracking3DJob.status.in_(("queued", "running")))
                      .order_by(Tracking3DJob.id)).all()
    out = []
    for job in rows:
        if job.id in _ACTIVE or not job.params_json:
            continue
        job.status, job.progress = "queued", 0
        job.message = "Reprise après redémarrage du logiciel (calibration déjà faite réutilisée)"
        db.commit()
        _submit_job(job.id)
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
        if not isinstance(cam, CorrectedTrack) and os.getenv("AQUAMETRIC_CALIB_CHECK", "1") != "0":
            # Contrôle par le plan d'eau (R29) : les instants mal calibrés sont corrigés, ou déclarés non
            # mesurables (aucune position produite) plutôt que de placer les joueuses hors du bassin.
            try:
                cam = correct_track(cam, video, cfg.pool.length, cfg.pool.width, params["start_s"],
                                    params["end_s"], progress=lambda p, m: progress(40 + int(p * 0.05), m))
                saved = cam.to_dict()
                saved["bassin"] = [cfg.pool.length, cfg.pool.width]
                track_file.write_text(json.dumps(saved), encoding="utf-8")
            except Exception:  # noqa: BLE001 - le contrôle ne doit jamais faire échouer l'analyse
                pass
        # P1-635 : longueur de bassin réglée contrôlée par la ligne d'eau (signalée, jamais appliquée)
        from services.tracking_setup import POOL_LENGTH_FIX_T3D, pool_length_note
        length_note = pool_length_note(getattr(cam, "quality", None), cfg.pool.length, POOL_LENGTH_FIX_T3D)
        if length_note:
            done_note += f" — {length_note}"
        inner = progress
        progress = lambda p, m: inner(45 + int(p * 0.55), m)  # noqa: E731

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
