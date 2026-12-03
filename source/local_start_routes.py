"""Accueil du mode local : « Analyser un match » en une page, sans compte et sans transfert.

Actif seulement quand AQUAMETRIC_LOCAL=1 (lancement par aquametric_local.py). Le serveur tourne
sur ce PC (127.0.0.1) : il lit donc directement le fichier vidéo choisi, au lieu de le faire
remonter par le navigateur (inutile et très lent pour un match de plusieurs Go).
"""
from __future__ import annotations

import os
import shutil
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from auth import hash_password
from db import get_db
from models import User
import tracking3d_routes as tracking
from tracking3d_routes import VIDEO_EXT, Tracking3DJob, _dir, _render

router = APIRouter()

LOCAL_EMAIL = "local@aquametric.local"
MIN_VIDEO_BYTES = 5 * 1024 * 1024
MAX_LISTED = 300
SKIP_DIRS = {"appdata", "node_modules", "venv", ".venv", "$recycle.bin", "windows", "program files"}


def local_mode() -> bool:
    return os.getenv("AQUAMETRIC_LOCAL", "0") == "1"


def local_user(request: Request, db: Session) -> User:
    """Utilisateur unique du PC, créé une fois ; la session est ouverte automatiquement."""
    uid = request.session.get("user_id")
    user = db.get(User, uid) if uid else None
    if user:
        return user
    user = db.scalar(select(User).where(User.email == LOCAL_EMAIL))
    if not user:
        user = User(email=LOCAL_EMAIL, password_hash=hash_password(uuid.uuid4().hex), name="Ce PC")
        db.add(user)
        db.commit()
        db.refresh(user)
    request.session["user_id"] = user.id
    return user


def video_folders() -> list[Path]:
    home = Path.home()
    names = ["Desktop", "Bureau", "Videos", "Vidéos", "Downloads", "Téléchargements"]
    roots = [home / n for n in names] + [home / "OneDrive" / n for n in names]
    extra = os.getenv("AQUAMETRIC_VIDEO_DIRS", "")
    roots += [Path(p) for p in extra.split(os.pathsep) if p.strip()]
    seen, out = set(), []
    for r in roots:
        try:
            key = str(r.resolve()).lower()
        except OSError:
            continue
        if key not in seen and r.is_dir():
            seen.add(key)
            out.append(r)
    return out


def find_videos(max_depth: int = 5) -> list[dict]:
    found, seen = [], set()
    for root in video_folders():
        base_depth = len(root.parts)
        for cur, dirs, files in os.walk(root):
            cur_p = Path(cur)
            dirs[:] = [d for d in dirs if not d.startswith(".") and d.lower() not in SKIP_DIRS]
            if len(cur_p.parts) - base_depth >= max_depth:
                dirs[:] = []
            for f in files:
                p = cur_p / f
                if p.suffix.lower() not in VIDEO_EXT:
                    continue
                try:
                    size = p.stat().st_size
                except OSError:
                    continue
                key = str(p).lower()
                if size < MIN_VIDEO_BYTES or key in seen:
                    continue
                seen.add(key)
                found.append({"path": str(p), "name": f, "folder": str(cur_p),
                              "size": f"{size / 1024 ** 3:.1f} Go" if size >= 1024 ** 3 else f"{size / 1024 ** 2:.0f} Mo"})
                if len(found) >= MAX_LISTED:
                    break
            if len(found) >= MAX_LISTED:
                break
    found.sort(key=lambda v: (v["folder"].lower(), v["name"].lower()))
    return found


def _place_video(src: Path, d: Path) -> Path:
    """Lien vers le fichier d'origine si possible (instantané, aucun espace disque), sinon copie."""
    d.mkdir(parents=True, exist_ok=True)
    dest = d / f"video{src.suffix.lower()}"
    try:
        os.link(src, dest)
    except OSError:
        shutil.copyfile(src, dest)
    return dest


def _probe(dest: Path, d: Path) -> dict:
    import cv2
    cap = cv2.VideoCapture(str(dest))
    if not cap.isOpened():
        raise ValueError("Vidéo illisible.")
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
        raise ValueError("Impossible d'extraire une image de la vidéo.")
    cv2.imwrite(str(d / "frame.jpg"), frame, [cv2.IMWRITE_JPEG_QUALITY, 90])
    return {"width": w, "height": h, "fps": float(fps), "duration_s": round(n / fps, 1) if fps else 0.0}


@router.get("/", response_class=HTMLResponse)
@router.get("/analyser", response_class=HTMLResponse)
def start_page(request: Request, db: Session = Depends(get_db), erreur: str = "", ok: str = ""):
    user = local_user(request, db)
    jobs = db.scalars(select(Tracking3DJob).where(Tracking3DJob.owner_id == user.id)
                      .order_by(Tracking3DJob.id.desc()).limit(40)).all()
    return _render(request, "local_start.html", videos=find_videos(), jobs=jobs,
                   folders=[str(f) for f in video_folders()], error=erreur, ok=ok)


def _import_one(db, user, src: Path, a: str, b: str):
    job = Tracking3DJob(owner_id=user.id, token=uuid.uuid4().hex, mode="tracking", team_a_name=a, team_b_name=b)
    d = _dir(job)
    try:
        meta = _probe(_place_video(src, d), d)
    except (OSError, ValueError) as e:
        shutil.rmtree(d, ignore_errors=True)
        raise ValueError(f"{src.name} : {e}") from None
    for k, v in meta.items():
        setattr(job, k, v)
    job.video_name = src.name[:255]
    job.title = f"{src.parent.name} · {src.name}"[:200]
    db.add(job)
    db.commit()
    return job


@router.post("/analyser/local")
def start_local(request: Request, video_path: list[str] = Form([]), other_path: str = Form(""),
                team_a_name: str = Form("Équipe A"), team_b_name: str = Form("Équipe B"),
                db: Session = Depends(get_db)):
    """Une ou plusieurs vidéos (ex. les 4 quart-temps) : une analyse par fichier, dans l'ordre des noms."""
    from urllib.parse import quote
    user = local_user(request, db)

    def back(msg, key="erreur"):
        return RedirectResponse(f"/analyser?{key}=" + quote(msg), status_code=303)

    raw = [p for p in video_path if p.strip()]
    raw += [line for line in other_path.splitlines() if line.strip()]
    paths, seen = [], set()
    for r in raw:
        p = Path(r.strip().strip('"'))
        if str(p).lower() not in seen:
            seen.add(str(p).lower()); paths.append(p)
    if not paths:
        return back("Cochez une ou plusieurs vidéos dans la liste, ou collez leurs chemins (un par ligne).")
    for p in paths:
        if not p.is_file():
            return back(f"Fichier introuvable : {p}")
        if p.suffix.lower() not in VIDEO_EXT:
            return back(f"Format non pris en charge : {p.name} (mp4, mov, m4v, webm, mkv, avi).")
    a = " ".join(team_a_name.split())[:40] or "Équipe A"
    b = " ".join(team_b_name.split())[:40] or "Équipe B"
    if a == b:
        return back("Les deux équipes doivent avoir des noms différents.")
    paths.sort(key=lambda p: (str(p.parent).lower(), p.name.lower()))
    jobs = []
    for p in paths:
        try:
            jobs.append(_import_one(db, user, p, a, b))
        except ValueError as e:
            return back(f"Lecture impossible : {e}")
    for job in jobs:
        tracking.tracking_start(job.id, tracking.StartPayload(
            team_a_name=a, team_b_name=b), request, db)
    if len(jobs) == 1:
        return RedirectResponse(f"/tracking-3d/jobs/{jobs[0].id}", status_code=303)
    return back(f"{len(jobs)} vidéos mises en analyse automatiquement.", key="ok")
