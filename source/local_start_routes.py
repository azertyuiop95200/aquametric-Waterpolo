"""Accueil du mode local : « Analyser un match » en une page, sans compte et sans transfert.

Actif seulement quand AQUAMETRIC_LOCAL=1 (lancement par aquametric_local.py). Le serveur tourne
sur ce PC (127.0.0.1) : il lit donc directement le fichier vidéo choisi, au lieu de le faire
remonter par le navigateur (inutile et très lent pour un match de plusieurs Go).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import Column, DateTime, Integer, String, Text, select
from sqlalchemy.orm import Session

from auth import hash_password
from db import Base, get_db
from models import User
import tracking3d_routes as tracking
from tracking3d_routes import VIDEO_EXT, Tracking3DJob, _dir, _render
from services.natural_order import natural_key
from services.video_convert import CONVERT_EXTENSIONS

# P2-203 : caméscopes (.mts / .m2ts), .ts, .mpg, .3gp, .wmv… comme à l'import du site (P2-197) : convertis en .mp4.
LOCAL_VIDEO_EXT = VIDEO_EXT | CONVERT_EXTENSIONS

router = APIRouter()


class LocalMatch(Base):
    """Un match importé d'un coup (ex. les 4 quart-temps) : une analyse Tracking 3D par fichier."""
    __tablename__ = "local_matches"
    __table_args__ = {"extend_existing": True}
    id = Column(Integer, primary_key=True)
    owner_id = Column(Integer, index=True, nullable=False)
    title = Column(String(200), default="")
    team_a_name = Column(String(40), default="Équipe A")
    team_b_name = Column(String(40), default="Équipe B")
    job_ids_json = Column(Text, default="[]")
    colors_json = Column(Text, default="{}")
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


def _schema(db):
    LocalMatch.__table__.create(bind=db.get_bind(), checkfirst=True)


DEFAULT_NAMES = {"", "équipe a", "équipe b", "blancs", "bleus"}


def _quarter_label(job, i: int) -> str:
    m = re.search(r"(?:^|[^a-z0-9])(q|qt|quart)[ _-]?([1-4])(?:[^0-9]|$)", (job.video_name or "").lower())
    return f"Q{m.group(2)}" if m else f"Partie {i + 1}"


def _auto_settings(jobs, a: str, b: str) -> dict:
    """Couleurs devinées sur la vidéo (premier fichier lisible) ; noms d'équipes tirés des couleurs si non saisis."""
    from tracking3d.autocolors import infer_colors
    colors, errors = None, []
    for job in jobs:
        try:
            colors = infer_colors(tracking._video_path(job) or _dir(job) / "video.mp4",
                                  tracking.CAP_COLORS, tracking.BALL_COLORS, 0.0, job.duration_s or None)
            break
        except (OSError, ValueError) as e:
            errors.append(str(e))
    if colors is None:
        colors = {"team_a_color": "blanc", "team_b_color": "bleu", "ball_color": "jaune", "confidence": "aucune",
                  "warnings": ["Couleurs non reconnues (" + "; ".join(errors)[:200] + ") : réglages par défaut."]}
    def plural(key):
        words = tracking.COLOR_LABELS.get(key, key).lower().split()
        return " ".join(w if w.endswith("s") else w + "s" for w in words)
    if a.lower() in DEFAULT_NAMES:
        a = f"Bonnets {plural(colors['team_a_color'])}"
    if b.lower() in DEFAULT_NAMES:
        b = f"Bonnets {plural(colors['team_b_color'])}"
    if a == b:
        b = b + " (2)"
    if colors["ball_color"] == "jaune" and "jaune" in (colors["team_a_color"], colors["team_b_color"]):
        colors["ball_color"] = "rose"
        colors.setdefault("warnings", []).append("Bonnets jaunes : ballon cherché en rose/magenta.")
    return {"a": a[:40], "b": b[:40], **colors}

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
                if p.suffix.lower() not in LOCAL_VIDEO_EXT:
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
    found.sort(key=lambda v: (v["folder"].lower(), natural_key(v["name"])))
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


def _prepare_video(src: Path, d: Path) -> Path:
    """Place la vidéo (lien ou copie) puis la rend lisible par OpenCV, sans jamais toucher au fichier d'origine.

    P2-203 : un flux de caméscope (.mts, .ts, .mpg…) lu directement donne à OpenCV un nombre d'images estimé (durée et
    instants faux) → converti en .mp4 (remux sans perte si possible) ; un enregistrement d'écran sans durée (WebM de
    navigateur) est réparé par copie de flux (P2-199) au lieu d'être refusé. Le lien / la copie est remplacé(e) dans le
    dossier de l'analyse : l'original de l'utilisateur reste intact. Échec = ValueError en français."""
    from services.video_convert import VideoConvertError, convert_to_mp4, needs_conversion
    from services.video_duration import ensure_known_duration
    dest = _place_video(src, d)
    if needs_conversion(dest):
        try:
            target, _method = convert_to_mp4(dest)
        except VideoConvertError as exc:
            raise ValueError(f"vidéo non convertible : {exc}") from None
        final = d / "video.mp4"
        if target != final:
            target.replace(final)
        dest = final
    ensure_known_duration(dest)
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
    from services.video_duration import plausible_duration
    duration = plausible_duration(fps, n)  # P2-199 : fichier sans durée (enregistrement d'écran) = 0, jamais négative
    return {"width": w, "height": h, "fps": float(fps), "duration_s": round(duration, 1) if duration else 0.0}


@router.get("/", response_class=HTMLResponse)
@router.get("/analyser", response_class=HTMLResponse)
def start_page(request: Request, db: Session = Depends(get_db), erreur: str = "", ok: str = ""):
    user = local_user(request, db)
    jobs = db.scalars(select(Tracking3DJob).where(Tracking3DJob.owner_id == user.id)
                      .order_by(Tracking3DJob.id.desc()).limit(40)).all()
    _schema(db)
    matches = db.scalars(select(LocalMatch).where(LocalMatch.owner_id == user.id)
                         .order_by(LocalMatch.id.desc()).limit(20)).all()
    return _render(request, "local_start.html", videos=find_videos(), jobs=jobs, matches=matches,
                   folders=[str(f) for f in video_folders()], error=erreur, ok=ok, part_count=part_count)


def _import_one(db, user, src: Path, a: str, b: str):
    job = Tracking3DJob(owner_id=user.id, token=uuid.uuid4().hex, mode="tracking", team_a_name=a, team_b_name=b)
    d = _dir(job)
    try:
        meta = _probe(_prepare_video(src, d), d)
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
        if p.suffix.lower() not in LOCAL_VIDEO_EXT:
            return back(f"Format non pris en charge : {p.name} ("
                        + ", ".join(e.lstrip(".") for e in sorted(LOCAL_VIDEO_EXT)) + ").")
    from services.video_parts import duplicate_message, duplicate_parts
    found = duplicate_parts([(p, p.name) for p in paths])
    if found:  # P1-295 : même vidéo choisie deux fois (copie dans un autre dossier…) → durée et actions doublées
        return back(duplicate_message(found))
    a = " ".join(team_a_name.split())[:40] or "Équipe A"
    b = " ".join(team_b_name.split())[:40] or "Équipe B"
    if a == b:
        return back("Les deux équipes doivent avoir des noms différents.")
    paths.sort(key=lambda p: (str(p.parent).lower(), natural_key(p.name)))  # P2-204 : Q2 avant Q10
    jobs = []
    for p in paths:
        try:
            jobs.append(_import_one(db, user, p, a, b))
        except ValueError as e:
            return back(f"Lecture impossible : {e}")
    match = launch_match(db, user, jobs, a, b, request)
    return RedirectResponse(f"/analyser/match/{match.id}", status_code=303)


def launch_match(db, user, jobs, a: str, b: str, request: Request, title: str = "") -> "LocalMatch":
    """Lancement automatique (aucun écran de réglages) : couleurs devinées sur la vidéo, bassin 25 × 20 m,
    calibration automatique ; les fichiers sont analysés l'un après l'autre puis regroupés en un seul match."""
    _schema(db)
    st = _auto_settings(jobs, a, b)
    for job in jobs:
        tracking.tracking_start(job.id, tracking.StartPayload(
            team_a_name=st["a"], team_a_color=st["team_a_color"], team_b_name=st["b"],
            team_b_color=st["team_b_color"], ball_color=st["ball_color"]), request, db)
    base = title.strip() or (jobs[0].title or "").split(" · ")[0]
    match = LocalMatch(owner_id=user.id, team_a_name=st["a"], team_b_name=st["b"],
                       title=(f"{base} · {st['a']} – {st['b']}")[:200],
                       job_ids_json=json.dumps([j.id for j in jobs]),
                       colors_json=json.dumps({k: v for k, v in st.items() if k not in ("a", "b")}, ensure_ascii=False))
    db.add(match)
    db.commit()
    return match


@router.post("/analyser/match/regrouper")
def group_existing(request: Request, job_id: list[int] = Form([]), retour: str = Form(""),
                   db: Session = Depends(get_db)):
    """Regroupe des analyses déjà lancées (ex. les 4 quart-temps importés séparément) en un seul match.

    P2-604 : formulaire « Regrouper en un match » de la page d'accueil (``retour=1``) : un refus revient sur la page
    avec le message en français, au lieu d'une page d'erreur JSON ; l'appel direct garde son code 400."""
    try:
        return _group_existing(request, job_id, db)
    except HTTPException as e:
        if retour and e.status_code == 400:
            from urllib.parse import quote
            return RedirectResponse("/analyser?erreur=" + quote(str(e.detail)), status_code=303)
        raise


def _group_existing(request: Request, job_id: list[int], db: Session):
    user = local_user(request, db)
    _schema(db)
    jobs = [db.get(Tracking3DJob, i) for i in dict.fromkeys(job_id)]
    jobs = [j for j in jobs if j is not None and j.owner_id == user.id and j.mode != "youtube"]
    if not jobs:
        raise HTTPException(status_code=400, detail="Choisir au moins une analyse vidéo.")
    jobs.sort(key=lambda j: natural_key(j.video_name or ""))
    from services.video_parts import duplicate_message, duplicate_parts
    videos = [(tracking._video_path(j), j.video_name or f"analyse {j.id}") for j in jobs]
    found = duplicate_parts([(v, name) for v, name in videos if v is not None])
    if found:  # P1-295 : la même vidéo analysée deux fois, regroupée → durée et actions doublées
        raise HTTPException(status_code=400, detail=duplicate_message(found))
    params = {}
    try:
        params = json.loads(jobs[0].params_json or "{}")
    except ValueError:
        pass
    a = jobs[0].team_a_name or "Équipe A"
    b = jobs[0].team_b_name or "Équipe B"
    colors = {k: params[k] for k in ("team_a_color", "team_b_color", "ball_color") if k in params}
    # P3-602 : le rapport du match compte les actions « A » / « B » et les joueuses par nom d'équipe : une analyse
    # dont les équipes (noms ou couleurs de bonnets) diffèrent ou sont inversées serait attribuée à la mauvaise équipe.
    for j in jobs[1:]:
        if not _same_teams(j, a, b, colors):
            raise HTTPException(status_code=400, detail=(
                f"« {j.video_name or f'analyse {j.id}'} » n'a pas les mêmes équipes que « {jobs[0].video_name or f'analyse {jobs[0].id}'} » "
                f"({j.team_a_name} – {j.team_b_name} au lieu de {a} – {b}, ou couleurs de bonnets différentes) : "
                "relancer cette analyse avec les mêmes équipes avant de regrouper."))
    # P3-605 : les mêmes analyses, dans le même ordre, forment déjà un match (double clic, formulaire renvoyé) :
    # on l'ouvre au lieu d'en créer un double qui encombrerait « Mes matchs ».
    wanted = [j.id for j in jobs]
    for existing in db.scalars(select(LocalMatch).where(LocalMatch.owner_id == user.id)
                               .order_by(LocalMatch.id)).all():
        if match_entries(existing) == wanted:
            return RedirectResponse(f"/analyser/match/{existing.id}", status_code=303)
    m = LocalMatch(owner_id=user.id, team_a_name=a, team_b_name=b,
                   title=f"{(jobs[0].title or '').split(' · ')[0]} · {a} – {b}"[:200],
                   job_ids_json=json.dumps([j.id for j in jobs]), colors_json=json.dumps(colors, ensure_ascii=False))
    db.add(m)
    db.commit()
    return RedirectResponse(f"/analyser/match/{m.id}", status_code=303)


def _same_teams(job, a: str, b: str, colors: dict) -> bool:
    """Mêmes noms d'équipes (dans le même ordre) et mêmes couleurs de bonnets que la référence (P3-602)."""
    try:
        pj = json.loads(job.params_json or "{}")
    except ValueError:
        pj = {}
    return ((job.team_a_name or "Équipe A"), (job.team_b_name or "Équipe B")) == (a, b) and all(
        pj.get(k) == colors.get(k) for k in ("team_a_color", "team_b_color"))


def addable_matches(db, owner_id: int, job) -> list:
    """P2-606 : matchs locaux auxquels cette analyse peut être ajoutée (pas déjà dedans, analyse vidéo lancée)."""
    if job.mode == "youtube" or not job.params_json:
        return []
    _schema(db)
    return [m for m in db.scalars(select(LocalMatch).where(LocalMatch.owner_id == owner_id)
                                  .order_by(LocalMatch.id.desc()).limit(50)).all()
            if job.id not in match_entries(m)]


def addable_jobs(db, m: "LocalMatch") -> list:
    """P2-607 : analyses vidéo lancées, aux mêmes équipes et couleurs, qui ne sont pas encore une partie du match."""
    try:
        colors = json.loads(m.colors_json or "{}")
    except ValueError:
        colors = {}
    inside = set(e for e in match_entries(m) if not isinstance(e, dict))
    rows = db.scalars(select(Tracking3DJob).where(Tracking3DJob.owner_id == m.owner_id)
                      .order_by(Tracking3DJob.id.desc()).limit(60)).all()
    return [j for j in rows if j.id not in inside and j.mode != "youtube" and j.params_json
            and _same_teams(j, m.team_a_name, m.team_b_name, colors)]


@router.post("/analyser/match/ajouter")
def add_job_to_match(request: Request, match_id: str = Form(""), job_id: int = Form(...),
                     db: Session = Depends(get_db)):
    """P2-606 : ajoute une analyse déjà lancée (ex. le 4ᵉ quart-temps importé à part) à un match existant, depuis la page
    de l'analyse. La partie prend sa place dans l'ordre des noms de fichiers (Q3 avant Q4) ; les résultats du match entier
    sont recalculés. Refus (en français, sur la page d'accueil) : autres équipes ou couleurs, même vidéo déjà dans le
    match, analyse non lancée ou lien YouTube."""
    from urllib.parse import quote
    from services.video_parts import duplicate_message, duplicate_parts
    user = local_user(request, db)
    if not match_id.strip().isdigit():
        return RedirectResponse("/analyser?erreur=" + quote("Choisir le match auquel ajouter cette analyse."),
                                status_code=303)
    m = _match_or_404(db, user, int(match_id))
    job = db.get(Tracking3DJob, job_id)
    if job is None or job.owner_id != user.id:
        raise HTTPException(status_code=404, detail="Analyse introuvable.")

    def refuse(msg: str):
        return RedirectResponse("/analyser?erreur=" + quote(msg), status_code=303)

    name = job.video_name or f"analyse {job.id}"
    entries = match_entries(m)
    if job.id in entries:  # double clic : rien à faire
        return RedirectResponse(f"/analyser/match/{m.id}", status_code=303)
    if job.mode == "youtube":
        return refuse("Une analyse de lien YouTube ne peut pas être une partie d'un match local (aucune vidéo sur ce PC).")
    if not job.params_json:
        return refuse(f"« {name} » n'est pas encore lancée : lancer son analyse avant de l'ajouter au match.")
    try:
        colors = json.loads(m.colors_json or "{}")
    except ValueError:
        colors = {}
    if not _same_teams(job, m.team_a_name, m.team_b_name, colors):
        return refuse(f"« {name} » n'a pas les mêmes équipes que le match « {m.title} » ({job.team_a_name} – "
                      f"{job.team_b_name} au lieu de {m.team_a_name} – {m.team_b_name}, ou couleurs de bonnets "
                      "différentes) : relancer cette analyse avec les mêmes équipes avant de l'ajouter.")
    live = [db.get(Tracking3DJob, e) for e in entries if not isinstance(e, dict)]
    live = [j for j in live if j is not None and j.owner_id == user.id]
    videos = [(tracking._video_path(j), j.video_name or f"analyse {j.id}") for j in live + [job]]
    found = duplicate_parts([(v, n) for v, n in videos if v is not None])
    if found:  # P1-295 : la même vidéo deux fois dans le match → durée et actions doublées
        return refuse(duplicate_message(found))
    # P2-610 : pas de refus pendant le calcul du match entier (même raison que P2-608) : il porte sur l'ancienne liste
    # (empreinte ``fichiers.json`` différente), la page suivante le relance avec la nouvelle partie une fois terminé.
    key = natural_key(job.video_name or "")
    pos = len(entries)
    for k, e in enumerate(entries):
        other = db.get(Tracking3DJob, e) if not isinstance(e, dict) else None
        if other is not None and natural_key(other.video_name or "") > key:
            pos = k
            break
    entries.insert(pos, job.id)
    m.job_ids_json = json.dumps(entries, ensure_ascii=False)
    db.commit()
    return RedirectResponse(f"/analyser/match/{m.id}", status_code=303)


@router.post("/analyser/match/{match_id}/retirer")
def remove_part_from_match(match_id: int, request: Request, job_id: str = Form(""), position: str = Form(""),
                           db: Session = Depends(get_db)):
    """P2-608 : retire une partie du match (analyse ajoutée par erreur, autre match) SANS supprimer son analyse, qui
    reste dans Tracking 3D. La partie disparaît de la chronologie : les parties suivantes avancent d'autant (au contraire
    d'une analyse supprimée, P1-600, qui garde sa place). Une partie « supprimée » se retire par sa position.
    Refus (en français, sur la page d'accueil) : dernière analyse du match (supprimer le match à la place)."""
    from urllib.parse import quote
    user = local_user(request, db)
    m = _match_or_404(db, user, match_id)
    entries = match_entries(m)

    def refuse(msg: str):
        return RedirectResponse("/analyser?erreur=" + quote(msg), status_code=303)

    k = None
    if job_id.strip().isdigit():
        if int(job_id) not in entries:  # déjà retirée (double clic) : rien à faire
            return RedirectResponse(f"/analyser/match/{m.id}", status_code=303)
        k = entries.index(int(job_id))
    elif position.strip().isdigit() and int(position) < len(entries) and isinstance(entries[int(position)], dict):
        k = int(position)
    if k is None:
        return refuse("Partie introuvable dans ce match : recharger la page du match.")
    rest = entries[:k] + entries[k + 1:]
    if not any(not isinstance(e, dict) for e in rest):
        return refuse(f"C'est la dernière analyse du match « {m.title} » : supprimer le match à la place "
                      "(les analyses des fichiers sont gardées).")
    # Pas de refus pendant le calcul du match entier : il porte sur l'ancienne liste (empreinte ``fichiers.json``
    # différente), la page suivante relance le calcul dans le nouvel ordre une fois celui-ci terminé.
    m.job_ids_json = json.dumps(rest, ensure_ascii=False)
    db.commit()
    return RedirectResponse(f"/analyser/match/{m.id}", status_code=303)


@router.post("/analyser/match/{match_id}/deplacer")
def move_part_in_match(match_id: int, request: Request, position: int = Form(...), sens: str = Form(""),
                       db: Session = Depends(get_db)):
    """P2-609 : l'ordre des parties suit le nom des fichiers (P2-606), faux pour « match.mp4 », « match (1).mp4 »,
    « IMG_0042.mp4 »… Monter / descendre une partie échange sa place avec la voisine ; la chronologie du match entier
    (et ses résultats) est recalculée dans le nouvel ordre."""
    user = local_user(request, db)
    m = _match_or_404(db, user, match_id)
    entries = match_entries(m)
    other = position - 1 if sens == "haut" else position + 1 if sens == "bas" else -1
    if not (0 <= position < len(entries) and 0 <= other < len(entries)):
        return RedirectResponse(f"/analyser/match/{m.id}", status_code=303)  # déjà en tête / en fin : rien à faire
    entries[position], entries[other] = entries[other], entries[position]
    m.job_ids_json = json.dumps(entries, ensure_ascii=False)
    db.commit()
    return RedirectResponse(f"/analyser/match/{m.id}#lmParts", status_code=303)


def _match_or_404(db, user, match_id: int) -> LocalMatch:
    _schema(db)
    m = db.get(LocalMatch, match_id)
    if not m or m.owner_id != user.id:
        raise HTTPException(status_code=404, detail="Match introuvable.")
    return m


_CHAIN_LOCK = __import__("threading").Lock()
_CHAIN_RUNNING: set[int] = set()
_CHAIN_DELETED: set[int] = set()  # P3-611 : matchs supprimés pendant leur calcul (résultats à effacer à la fin)
CHAIN_FILES = {"cartes_equipes.png": "image/png", "cartes_joueuses.png": "image/png",
               "rapport_tactique.html": "text/html", "tactique.json": "application/json",
               "joueuses.csv": "text/csv", "evenements.csv": "text/csv", "trajectoires.csv": "text/csv"}


def chain_dir(m: "LocalMatch") -> Path:
    return tracking.UPLOAD_ROOT / "matchs" / str(m.id) / "resultats"


def ensure_chain(m, jobs, quarters) -> dict:
    """Résultats du match entier (match_chain.build) : reconstruits en tâche de fond dès qu'un fichier de plus
    est terminé. Retourne l'état et le résumé (tactique, cartes) pour la page."""
    from match_report import _f
    done, off = [], 0.0
    for q, j in zip(quarters, jobs):
        ok = q["status"] == "done" and not isinstance(j, dict)
        if ok:
            done.append((q, j, round(off, 3)))
        # P1-601 : même chronologie que le rapport (match_report.consolidate) : une partie en échec, en cours ou
        # supprimée garde sa durée, sinon les actions des parties suivantes reculaient (et, rattachées à un match
        # du site, tombaient au mauvais instant de sa vidéo).
        off += _f(q.get("duration_s")) or (_f((q.get("resume") or {}).get("duree_s")) if ok else 0.0)
    d = chain_dir(m)
    stamp = d / "fichiers.json"
    key = {"v": 2, "fichiers": [j.id for _, j, _ in done], "debuts_s": [st for _, _, st in done]} if done else []
    try:
        built = json.loads(stamp.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        built = None
    state = {"ready": built == key and bool(key), "building": m.id in _CHAIN_RUNNING, "files": {}}
    if key and built != key and m.id not in _CHAIN_RUNNING:
        spec = [{"label": q["label"], "dir": str(_dir(j) / "resultats"), "duration_s": j.duration_s or 0.0,
                 "start_s": st} for q, j, st in done]

        def work(mid=m.id, a=m.team_a_name, b=m.team_b_name):
            from match_chain import build
            try:
                build(spec, d, a, b)
                stamp.write_text(json.dumps(key), encoding="utf-8")
            except Exception as e:  # noqa: BLE001 - affiché sur la page
                d.mkdir(parents=True, exist_ok=True)
                (d / "erreur.txt").write_text(str(e), encoding="utf-8")
            finally:
                with _CHAIN_LOCK:
                    _CHAIN_RUNNING.discard(mid)
                    orphan = mid in _CHAIN_DELETED
                    _CHAIN_DELETED.discard(mid)
                if orphan:  # P3-611 : match supprimé pendant le calcul → aucun dossier de résultats orphelin
                    shutil.rmtree(d.parent, ignore_errors=True)
        with _CHAIN_LOCK:
            _CHAIN_RUNNING.add(m.id)
        __import__("threading").Thread(target=work, daemon=True, name=f"match-chain-{m.id}").start()
        state["building"] = True
    if d.exists():
        state["files"] = {n: (d / n).exists() for n in CHAIN_FILES}
        try:
            tj = json.loads((d / "tactique.json").read_text(encoding="utf-8"))
            state["observations"] = tj.get("observations") or []
            state["couverture_pct"] = tj.get("couverture_pct")
            state["avertissement"] = (tj.get("qualite_suivi") or {}).get("avertissement", "")
        except (OSError, ValueError):
            pass
        if (d / "erreur.txt").exists():
            state["erreur"] = (d / "erreur.txt").read_text(encoding="utf-8")[:300]
    return state


def match_entries(m: LocalMatch) -> list:
    """Parties du match : numéro d'analyse, ou {"supprimee": libellé, "duration_s": durée} (P1-600)."""
    try:
        v = json.loads(m.job_ids_json or "[]")
    except ValueError:
        return []
    return [e for e in v if isinstance(e, (int, dict)) and not isinstance(e, bool)] if isinstance(v, list) else []


def matches_with_job(db, owner_id: int, job_id: int) -> list:
    """Matchs locaux (du même propriétaire) dont l'analyse fait partie."""
    _schema(db)
    return [m for m in db.scalars(select(LocalMatch).where(LocalMatch.owner_id == owner_id)).all()
            if job_id in match_entries(m)]


def forget_job(db, owner_id: int, job) -> None:
    """P1-600 : analyse supprimée → retirée des matchs locaux, remplacée par une partie « supprimée » qui garde son
    libellé et sa durée. Sans cela le numéro restait dans le match : une base qui le réutilise (SQLite, dernière ligne
    supprimée) intégrait en silence une AUTRE vidéo au match, et les parties suivantes reculaient dans la chronologie."""
    for m in matches_with_job(db, owner_id, job.id):
        entries = match_entries(m)
        k = entries.index(job.id)
        entries[k] = {"supprimee": _quarter_label(job, k), "duration_s": float(job.duration_s or 0.0)}
        m.job_ids_json = json.dumps(entries, ensure_ascii=False)


def part_count(m: LocalMatch) -> int:
    return sum(1 for e in match_entries(m) if not isinstance(e, dict))


def match_data(db, m: LocalMatch) -> dict:
    from match_report import consolidate, read_quarter
    jobs, positions = [], []
    for pos, e in enumerate(match_entries(m)):
        if isinstance(e, dict):
            jobs.append(e)
            positions.append(pos)
        else:
            job = db.get(Tracking3DJob, e)
            if job is not None and job.owner_id == m.owner_id:
                jobs.append(job)
                positions.append(pos)
    quarters, deleted = [], []
    for i, job in enumerate(jobs):
        if isinstance(job, dict):
            label = str(job.get("supprimee") or f"Partie {i + 1}")[:40]
            deleted.append(label)
            quarters.append({"label": label, "status": "deleted", "progress": 0, "message": "Analyse supprimée",
                             "resume": None, "events": [], "job_id": None,
                             "duration_s": float(job.get("duration_s") or 0.0)})
            continue
        resume, events = read_quarter(_dir(job) / "resultats") if job.status == "done" else (None, [])
        quarters.append({"label": _quarter_label(job, i), "status": job.status, "progress": job.progress or 0,
                         "message": job.message or "", "resume": resume, "events": events, "job_id": job.id,
                         "duration_s": job.duration_s or 0.0})
    data = consolidate(quarters, {"A": m.team_a_name, "B": m.team_b_name})
    for label in deleted:
        data["warnings"].append(f"{label} : analyse supprimée, exclue des totaux ; les parties suivantes gardent leur "
                                "place dans la chronologie du match.")
    tactics = []
    for row, q, job, pos in zip(data["quarters"], quarters, jobs, positions):
        row["job_id"] = q["job_id"]
        row["position"] = pos  # P2-608 : retirer une partie « supprimée » (sans numéro d'analyse)
        if q["status"] != "done":
            continue
        try:
            tj = json.loads((_dir(job) / "resultats" / "tactique.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        tactics.append({"label": q["label"], "job_id": job.id,
                        "observations": tj.get("observations") or [],
                        "couverture_pct": tj.get("couverture_pct"),
                        "avertissement": (tj.get("qualite_suivi") or {}).get("avertissement", ""),
                        "html": (_dir(job) / "resultats" / "rapport_tactique.html").exists()})
    data["tactics"] = tactics
    data["chain"] = ensure_chain(m, jobs, quarters)
    data["colors"] = json.loads(m.colors_json or "{}")
    return data


@router.post("/analyser/match/{match_id}/supprimer")
def delete_local_match(match_id: int, request: Request, db: Session = Depends(get_db)):
    """P3-603 : retire le match (regroupement et résultats du match entier) ; les analyses de chaque fichier restent.
    Un match du site rattaché à ce match entier retombe sur le 1er fichier (jamais sur un autre match local qui
    réutiliserait le numéro)."""
    from urllib.parse import quote
    user = local_user(request, db)
    m = _match_or_404(db, user, match_id)
    # P3-611 : le calcul du match entier démarre à l'ouverture de la page : le refuser (409) rendait le bouton
    # inutilisable juste après. Le calcul en cours finit seul et efface alors ses résultats orphelins.
    with _CHAIN_LOCK:
        if m.id in _CHAIN_RUNNING:
            _CHAIN_DELETED.add(m.id)
    try:
        from match_stats_models import MatchTacticsLink
        for link in db.scalars(select(MatchTacticsLink).where(MatchTacticsLink.owner_id == user.id)).all():
            if getattr(link, "local_match_id", None) == m.id:
                link.local_match_id = None
    except Exception:  # noqa: BLE001 - table absente (application réduite) : rien à détacher
        pass
    shutil.rmtree(chain_dir(m).parent, ignore_errors=True)
    title = m.title
    db.delete(m)
    db.commit()
    return RedirectResponse("/analyser?ok=" + quote(f"Match « {title} » supprimé (les analyses des fichiers sont "
                                                    "gardées dans Tracking 3D)."), status_code=303)


@router.get("/analyser/match/{match_id}", response_class=HTMLResponse)
def match_report_page(match_id: int, request: Request, db: Session = Depends(get_db)):
    user = local_user(request, db)
    m = _match_or_404(db, user, match_id)
    tracking.resume_interrupted(db, user.id)
    return _render(request, "local_match_report.html", match=m, data=match_data(db, m), addable=addable_jobs(db, m),
                   color_labels=tracking.COLOR_LABELS, ball_labels=tracking.BALL_LABELS)


@router.get("/analyser/match/{match_id}/rapport.html")
def match_report_download(match_id: int, request: Request, db: Session = Depends(get_db)):
    """Rapport du match en un fichier HTML autonome (s'ouvre partout, s'imprime en PDF)."""
    user = local_user(request, db)
    m = _match_or_404(db, user, match_id)
    data = match_data(db, m)
    import base64                                     # cartes intégrées : le fichier se suffit à lui-même
    for key, name in (("img_equipes", "cartes_equipes.png"), ("img_joueuses", "cartes_joueuses.png")):
        f = chain_dir(m) / name
        data[key] = base64.b64encode(f.read_bytes()).decode() if f.exists() else ""
    resp = _render(request, "local_match_report.html", match=m, data=data, export=True,
                   color_labels=tracking.COLOR_LABELS, ball_labels=tracking.BALL_LABELS)
    from services.analysis_product import ascii_fold
    safe = re.sub(r"[^A-Za-z0-9_-]+", "_", ascii_fold(m.title)).strip("_")[:60] or "match"
    resp.headers["Content-Disposition"] = f'attachment; filename="rapport_{safe}.html"'
    return resp


@router.get("/analyser/match/{match_id}/{kind}.csv")
def match_csv(match_id: int, kind: str, request: Request, db: Session = Depends(get_db)):
    """Tableaux du match pour Excel : joueuses (identifiées par leur numéro) ou chronologie des actions."""
    import csv
    import io
    from fastapi.responses import Response
    user = local_user(request, db)
    m = _match_or_404(db, user, match_id)
    data = match_data(db, m)
    buf = io.StringIO()
    from analytics.csv_safe import safe_row

    class _SafeWriter:  # P1-163 : aucune cellule exécutée comme formule à l'ouverture dans Excel
        def __init__(self, inner):
            self.inner = inner

        def writerow(self, row):
            # P3-613 : séparateur « ; » = Excel français, qui lit « 6.4 » comme une date ou du texte : virgule décimale
            self.inner.writerow(safe_row([format(v, "g").replace(".", ",") if isinstance(v, float) else v
                                          for v in row]))
    w = _SafeWriter(csv.writer(buf, delimiter=";"))
    if kind == "joueuses":
        w.writerow(["equipe", "numero", "presence_min", "distance_m", "distance_par_min", "vitesse_max_ms",
                    "sprints", "possession_s", "quart_temps"])
        for p in data["players"]:
            w.writerow([p["equipe"], p["numero"], p["presence_min"], p["distance_m"], p["distance_par_min"],
                        p["vitesse_max_ms"], p["sprints"], p["possession_s"], " ".join(p["quarts"])])
    elif kind == "chronologie":
        w.writerow(["temps_match_s", "partie", "action", "equipe", "de", "vers", "vitesse_kmh"])
        for e in data["timeline"]:
            w.writerow([e["t_match_s"], e["partie"], e["type"], e["equipe"], e["de"], e["vers"], e["vitesse_kmh"]])
    else:
        raise HTTPException(status_code=404, detail="Tableau inconnu.")
    return Response(content="\ufeff" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{kind}_match_{m.id}.csv"'})


@router.post("/analyser/redemarrer")
def restart_local(request: Request):
    """Redémarre le logiciel local (nouvelle version installée) : relance un serveur qui attend le port, puis
    arrête celui-ci. Les analyses en cours reprennent depuis le rapport du match (calibrations gardées)."""
    import subprocess
    import sys
    import threading
    import time as _t
    if not local_mode() or (request.client and request.client.host not in ("127.0.0.1", "::1", "testclient")):
        raise HTTPException(status_code=403)
    launcher = Path(__file__).resolve().parent / "aquametric_local.py"
    flags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
    subprocess.Popen([sys.executable, str(launcher), "--no-browser", "--wait-port"], creationflags=flags,
                     cwd=str(launcher.parent))

    def stop():
        _t.sleep(1.0)
        os._exit(0)
    threading.Thread(target=stop, daemon=True).start()
    return {"ok": True, "message": "Redémarrage en cours (quelques secondes)."}


@router.post("/analyser/couleurs/{job_id}")
def detect_colors(job_id: int, request: Request, db: Session = Depends(get_db)):
    """Couleurs des bonnets et du ballon reconnues sur la vidéo d'une analyse (contrôle)."""
    from tracking3d.autocolors import infer_colors
    user = local_user(request, db)
    job = db.get(Tracking3DJob, job_id)
    if not job or job.owner_id != user.id:
        raise HTTPException(status_code=404)
    return infer_colors(tracking._video_path(job), tracking.CAP_COLORS, tracking.BALL_COLORS, 0.0,
                        job.duration_s or None, n_frames=30)


@router.get("/analyser/match/{match_id}/fichier/{name}")
def match_file(match_id: int, name: str, request: Request, db: Session = Depends(get_db)):
    from fastapi.responses import FileResponse, Response
    user = local_user(request, db)
    m = _match_or_404(db, user, match_id)
    if name not in CHAIN_FILES:
        raise HTTPException(status_code=404)
    path = chain_dir(m) / name
    if not path.exists():
        raise HTTPException(status_code=404, detail="Pas encore produit.")
    if name in ("joueuses.csv", "evenements.csv"):
        # P1-616 : noms d'équipes / joueuses saisis jamais exécutés comme formules à l'ouverture (P1-163) ; le fichier
        # sur disque reste la donnée brute relue par le calcul.
        from analytics.csv_safe import safe_csv_text
        return Response(content=safe_csv_text(path.read_text(encoding="utf-8"), ";"),
                        media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="match_{m.id}_{name}"'})
    if name == "trajectoires.csv":  # P1-620 : noms d'équipes / joueuses saisis neutralisés (séparateur « , »)
        from analytics.csv_safe import safe_csv_text
        return Response(content=safe_csv_text(path.read_text(encoding="utf-8"), ","),
                        media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="match_{m.id}_{name}"'})
    return FileResponse(path, media_type=CHAIN_FILES[name],
                        filename=f"match_{m.id}_{name}" if name.endswith((".csv", ".html", ".json")) else None)


@router.get("/analyser/match/{match_id}/donnees.json")
def match_report_json(match_id: int, request: Request, db: Session = Depends(get_db)):
    user = local_user(request, db)
    m = _match_or_404(db, user, match_id)
    return {"id": m.id, "title": m.title, **match_data(db, m)}
