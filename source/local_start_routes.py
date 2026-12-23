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
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from sqlalchemy import Column, DateTime, Integer, String, Text, select
from sqlalchemy.orm import Session

from auth import hash_password
from db import Base, get_db
from models import User
import tracking3d_routes as tracking
from tracking3d_routes import VIDEO_EXT, Tracking3DJob, _dir, _render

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
    from tracking3d.feuille_import import periode_fichier
    q = periode_fichier(job.video_name)
    return f"Q{q}" if q else f"Partie {i + 1}"


def _ordre(name: str):
    """R117 : quart-temps rangés par leur numéro (« 3 quart » après « Quart 2 »), puis par nom."""
    from tracking3d.feuille_import import periode_fichier
    return (periode_fichier(name) or 9, str(name).lower())


def _auto_settings(jobs, a: str, b: str) -> dict:
    """Couleurs devinées sur la vidéo (premier fichier lisible) ; noms d'équipes tirés des couleurs si non saisis."""
    from tracking3d.autocolors import infer_colors
    colors, errors = None, []
    for job in jobs:
        try:
            colors = infer_colors(_dir(job) / f"video{Path(job.video_name or '.mp4').suffix.lower() or '.mp4'}",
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
        colors["ball_color"] = "autre"
        colors.setdefault("warnings", []).append("Bonnets jaunes : ballon repéré par contraste et tri appris.")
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
                found.append({"path": str(p), "name": f, "folder": str(cur_p), "bytes": size,
                              "short": " › ".join(cur_p.parts[-2:]),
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
    _schema(db)
    matches = db.scalars(select(LocalMatch).where(LocalMatch.owner_id == user.id)
                         .order_by(LocalMatch.id.desc()).limit(20)).all()
    try:
        from tracking3d.ocr import ocr_status
        ocr = ocr_status()
    except Exception:  # noqa: BLE001
        ocr = None
    # R59 : page d'accueil unique — chaque match avec ses quart-temps et les actions utiles
    import re as _re
    jmap = {j.id: j for j in jobs}
    cards, in_match = [], set()
    for m in matches:
        try:
            ids = [int(x) for x in json.loads(m.job_ids_json or "[]")]
        except (ValueError, TypeError):
            ids = []
        qs = []
        for jid in ids:
            j = jmap.get(jid) or db.get(Tracking3DJob, jid)
            if j is None:
                continue
            in_match.add(jid)
            from tracking3d.feuille_import import periode_fichier
            pq = periode_fichier(j.video_name) or periode_fichier(j.title)
            qs.append({"id": j.id, "label": f"Q{pq}" if pq else (j.title or f"vidéo {j.id}"),
                       "periode": pq or 1, "status": j.status, "progress": j.progress or 0})
        qs.sort(key=lambda q: q["label"])
        cards.append({"id": m.id, "title": m.title, "quarters": qs,
                      "done": sum(q["status"] == "done" for q in qs), "running": any(q["status"] in ("running", "queued") for q in qs)})
    # un ancien match dont les quart-temps analysés appartiennent aussi à un match plus récent = doublon
    useful, seen_jobs = [], set()
    for c in cards:                     # du plus récent au plus ancien
        ids_done = {q["id"] for q in c["quarters"] if q["status"] in ("done", "running", "queued")}
        if (c["done"] or c["running"]) and not (ids_done and ids_done <= seen_jobs):
            useful.append(c)
        seen_jobs |= {q["id"] for q in c["quarters"]}
    old_cards = [c for c in cards if c not in useful]
    loose = [j for j in jobs if j.id not in in_match and j.status in ("done", "running", "queued")]
    vids = find_videos()
    return _render(request, "local_start.html", videos=vids, n_big=sum(v["bytes"] >= 1024 ** 3 for v in vids),
                   jobs=jobs, matches=matches, cards=useful, old_cards=old_cards, loose=loose,
                   folders=[str(f) for f in video_folders()], error=erreur, ok=ok, ocr=ocr)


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
                feuille_json: str = Form(""), db: Session = Depends(get_db)):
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
    paths.sort(key=lambda p: (str(p.parent).lower(),) + _ordre(p.name))
    jobs = []
    for p in paths:
        try:
            jobs.append(_import_one(db, user, p, a, b))
        except ValueError as e:
            return back(f"Lecture impossible : {e}")
    if feuille_json.strip():
        try:      # R116 : feuille de match déposée avec les vidéos, donnée à chaque quart-temps avant l'analyse
            from depot_routes import attach_sheet
            attach_sheet(jobs, json.loads(feuille_json), a, b)
        except (ValueError, OSError, KeyError):
            pass
    match = launch_match(db, user, jobs, a, b, request)
    try:
        from report_export import default_dest
        set_export_dest(match, default_dest(paths[0].parent))
    except Exception:  # noqa: BLE001
        pass
    return RedirectResponse(f"/analyser/match/{match.id}", status_code=303)


def launch_match(db, user, jobs, a: str, b: str, request: Request, title: str = "") -> "LocalMatch":
    """Lancement automatique (aucun écran de réglages) : couleurs devinées sur la vidéo, bassin 25 × 20 m,
    calibration automatique ; les fichiers sont analysés l'un après l'autre puis regroupés en un seul match."""
    _schema(db)
    st = _auto_settings(jobs, a, b)
    for job in jobs:
        tracking.tracking_start(job.id, tracking.StartPayload(
            team_a_name=st["a"], team_a_color=st["team_a_color"], team_b_name=st["b"],
            team_b_color=st["team_b_color"], ball_color=st["ball_color"],
            overlay=os.getenv("AQUAMETRIC_VIDEO_ANNOTEE", "0") == "1"), request, db)
    base = title.strip() or (jobs[0].title or "").split(" · ")[0]
    match = LocalMatch(owner_id=user.id, team_a_name=st["a"], team_b_name=st["b"],
                       title=(f"{base} · {st['a']} – {st['b']}")[:200],
                       job_ids_json=json.dumps([j.id for j in jobs]),
                       colors_json=json.dumps({k: v for k, v in st.items() if k not in ("a", "b")}, ensure_ascii=False))
    db.add(match)
    db.commit()
    return match


@router.post("/analyser/match/regrouper")
def group_existing(request: Request, job_id: list[int] = Form([]), db: Session = Depends(get_db)):
    """Regroupe des analyses déjà lancées (ex. les 4 quart-temps importés séparément) en un seul match."""
    user = local_user(request, db)
    _schema(db)
    jobs = [db.get(Tracking3DJob, i) for i in dict.fromkeys(job_id)]
    jobs = [j for j in jobs if j is not None and j.owner_id == user.id and j.mode != "youtube"]
    if not jobs:
        raise HTTPException(status_code=400, detail="Choisir au moins une analyse vidéo.")
    jobs.sort(key=lambda j: _ordre(j.video_name or ""))
    params = {}
    try:
        params = json.loads(jobs[0].params_json or "{}")
    except ValueError:
        pass
    a = jobs[0].team_a_name or "Équipe A"
    b = jobs[0].team_b_name or "Équipe B"
    colors = {k: params[k] for k in ("team_a_color", "team_b_color", "ball_color") if k in params}
    m = LocalMatch(owner_id=user.id, team_a_name=a, team_b_name=b,
                   title=f"{(jobs[0].title or '').split(' · ')[0]} · {a} – {b}"[:200],
                   job_ids_json=json.dumps([j.id for j in jobs]), colors_json=json.dumps(colors, ensure_ascii=False))
    db.add(m)
    db.commit()
    return RedirectResponse(f"/analyser/match/{m.id}", status_code=303)


def _match_or_404(db, user, match_id: int) -> LocalMatch:
    _schema(db)
    m = db.get(LocalMatch, match_id)
    if not m or m.owner_id != user.id:
        raise HTTPException(status_code=404, detail="Match introuvable.")
    return m


_CHAIN_LOCK = __import__("threading").Lock()
_CHAIN_RUNNING: set[int] = set()
CHAIN_FILES = {"cartes_equipes.png": "image/png", "cartes_joueuses.png": "image/png",
               "rapport_tactique.html": "text/html", "tactique.json": "application/json",
               "joueuses.csv": "text/csv", "evenements.csv": "text/csv", "trajectoires.csv": "text/csv"}


def chain_dir(m: "LocalMatch") -> Path:
    return tracking.UPLOAD_ROOT / "matchs" / str(m.id) / "resultats"


def ensure_chain(m, jobs, quarters) -> dict:
    """Résultats du match entier (match_chain.build) : reconstruits en tâche de fond dès qu'un fichier de plus
    est terminé. Retourne l'état et le résumé (tactique, cartes) pour la page."""
    done = [(q, j) for q, j in zip(quarters, jobs) if q["status"] == "done"]
    d = chain_dir(m)
    stamp = d / "fichiers.json"
    # la version des calculs du match entier fait partie de la clé : une mise à jour reconstruit les résultats
    key = [j.id for _, j in done] + (["R38b"] if done else [])
    try:
        built = json.loads(stamp.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        built = None
    state = {"ready": built == key and bool(key), "building": m.id in _CHAIN_RUNNING, "files": {}}
    if key and built != key and m.id not in _CHAIN_RUNNING:
        spec = [{"label": q["label"], "dir": str(_dir(j) / "resultats"), "duration_s": j.duration_s or 0.0}
                for q, j in done]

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
        with _CHAIN_LOCK:
            _CHAIN_RUNNING.add(m.id)
        __import__("threading").Thread(target=work, daemon=True, name=f"match-chain-{m.id}").start()
        state["building"] = True
    if not key:
        return state            # aucun fichier terminé : pas de résultats d'une analyse précédente
    if d.exists():
        state["files"] = {n: (d / n).exists() for n in CHAIN_FILES}
        try:
            state["dynamique"] = json.loads((d / "dynamique.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        try:
            tj = json.loads((d / "tactique.json").read_text(encoding="utf-8"))
            state["observations"] = tj.get("observations") or []
            state["couverture_pct"] = tj.get("couverture_pct")
            state["avertissement"] = (tj.get("qualite_suivi") or {}).get("avertissement", "")
        except (OSError, ValueError):
            pass
        try:
            rs = json.loads((d / "resume.json").read_text(encoding="utf-8"))
            state["score_estime"] = rs.get("score_estime")
            state["score_estime_par_partie"] = rs.get("score_estime_par_partie") or {}
            state["buts_estimes"] = rs.get("buts_estimes") or []
        except (OSError, ValueError):
            pass
        if (d / "erreur.txt").exists():
            state["erreur"] = (d / "erreur.txt").read_text(encoding="utf-8")[:300]
    return state


def match_data(db, m: LocalMatch) -> dict:
    from match_report import consolidate, read_quarter
    ids = json.loads(m.job_ids_json or "[]")
    jobs = [db.get(Tracking3DJob, i) for i in ids]
    jobs = [j for j in jobs if j is not None]
    quarters = []
    for i, job in enumerate(jobs):
        resume, events = read_quarter(_dir(job) / "resultats") if job.status == "done" else (None, [])
        quarters.append({"label": _quarter_label(job, i), "status": job.status, "progress": job.progress or 0,
                         "message": job.message or "", "resume": resume, "events": events, "job_id": job.id,
                         "duration_s": job.duration_s or 0.0})
    data = consolidate(quarters, {"A": m.team_a_name, "B": m.team_b_name})
    tactics = []
    for row, q, job in zip(data["quarters"], quarters, jobs):
        row["job_id"] = q["job_id"]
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
    data["feuille"] = ""
    for job in jobs:      # R116 : feuille utilisée par l'analyse (déposée, ou connue pour ces équipes)
        f = _dir(job) / "feuille_match.json"
        if f.exists():
            try:
                fj = json.loads(f.read_text(encoding="utf-8"))
                data["feuille"] = f"déposée ({len(fj.get('evenements') or [])} actions datées)"
            except (OSError, ValueError):
                pass
            break
    if not data["feuille"] and any(str(e.get("source") or "") == "feuille de match" for q in quarters for e in (q.get("events") or [])):
        data["feuille"] = "feuille officielle utilisée"
    data["chain"] = ensure_chain(m, jobs, quarters)
    data["colors"] = json.loads(m.colors_json or "{}")
    from official_score import official_score
    texts = [m.title or ""] + [(j.title or "") for j in jobs] + [(getattr(j, "original_name", "") or "") for j in jobs]
    data["official"] = official_score(db, texts)
    return data


def _coding_for_match(db, m):
    """R82 : codage du rapport complet tiré des 4 quart-temps analysés (+ feuille de match)."""
    from match_report import read_quarter
    from tracking3d.to_coding import match_coding
    ids = json.loads(m.job_ids_json or "[]")
    jobs = [j for j in (db.get(Tracking3DJob, i) for i in ids) if j is not None and j.status == "done"]
    unreliable = set()
    quarters = []
    corrected = 0
    for i, job in enumerate(jobs):
        lab = _quarter_label(job, i)
        per = int(lab[1]) if lab.startswith("Q") else i + 1
        resume, events = read_quarter(_dir(job) / "resultats")
        try:      # R115 : corrections de la page « Vérifier les actions » intégrées au rapport
            from tracking3d import verdicts as _verd
            events, _nc = _verd.apply(events, _verd.read(_dir(job)))
            corrected += _nc
        except Exception:  # noqa: BLE001
            pass
        traj = None
        try:      # R82c : positions des joueuses (possessions par le placement), lues une fois par fichier
            import csv as _csv
            tf = _dir(job) / "resultats" / "trajectoires.csv"
            if tf.exists():
                with open(tf, encoding="utf-8", newline="") as fh:
                    traj = [r for r in _csv.DictReader(fh) if int(float(r.get("frame") or 0)) % 12 == 0]
        except OSError:
            traj = None
        holders = []
        try:      # R82g : porteuse du ballon (fin d'attaque : la gardienne récupère-t-elle le ballon ?)
            import csv as _csv
            bf = _dir(job) / "resultats" / "ballon.csv"
            if bf.exists():
                with open(bf, encoding="utf-8", newline="") as fh:
                    last = None
                    for r in _csv.DictReader(fh):
                        lab = r.get("porteuse") or ""
                        if lab and lab != last:
                            holders.append((float(r.get("t_s") or 0), lab))
                        last = lab or last
        except (OSError, ValueError):
            holders = []
        fins = {}
        try:      # R82h : fins d'attaque relues à pleine cadence (tâche de nuit) : tirs retrouvés
            ff = _dir(job) / "resultats" / "fins_possession.json"
            if ff.exists():
                fins = {round(float(k), 2): v for k, v in json.loads(ff.read_text(encoding="utf-8")).items()}
        except (OSError, ValueError):
            fins = {}
        # R98 : quart-temps dont les numéros affichés sont mesurés peu fiables (bonnets tirés au hasard, moins de
        # 60 % de justes) : ses actions vidéo vont aux stats d'équipe, ses pistes restent anonymes (fiches joueuses)
        try:
            dj = json.loads((_dir(job) / "resultats" / "diag_identites_hasard.json").read_text(encoding="utf-8"))
            if dj.get("numerotes", 0) >= 5 and dj["justes"] / dj["numerotes"] < 0.6:
                unreliable.add(per)
                if traj:
                    traj = [dict(r, joueuse="?") if not str(r.get("joueuse") or "").startswith("G") else r for r in traj]
        except (OSError, ValueError, KeyError, ZeroDivisionError):
            pass
        quarters.append((per, events, resume, traj, holders, fins))
    quarters.sort(key=lambda t: t[0])
    from tracking3d.to_coding import tracking_for_report
    names = {"A": m.team_a_name, "B": m.team_b_name}
    tracking, offsets = tracking_for_report(quarters, names)
    text, rows = match_coding(quarters, names, offsets)
    if unreliable:
        from tracking3d.to_coding import to_csv as _to_csv
        for r in rows:
            if r.get("periode") in unreliable and not str(r.get("note") or "").startswith("feuille") and r.get("type") not in ("entree", "sortie") and not (r.get("type") == "tir" and r.get("issue") == "but") \
                    and r.get("type") != "relance":
                r["joueur"] = ""
                r["joueur2"] = ""
        text = _to_csv(rows)
    _coding_for_match.non_fiables = sorted(unreliable)
    _coding_for_match.corrections = corrected
    _coding_for_match.offsets = offsets
    _coding_for_match.tracking = tracking
    return text, rows


_FINS = {}


@router.post("/analyser/match/{match_id}/relire-fins-attaque")
def reread_attack_ends(match_id: int, request: Request, db: Session = Depends(get_db)):
    """R82h : relit le ballon à 30 i/s autour de chaque fin d'attaque sans tir vu (3 s avant, 2 s après) pour
    retrouver les tirs cachés et leur issue (trajet fin du ballon + joueuses au ballon). Tâche de fond ;
    écrit resultats/fins_possession.json par quart-temps. GET .../relire-fins-attaque pour l'état."""
    import pickle
    import threading
    import numpy as np
    user = local_user(request, db)
    m = _match_or_404(db, user, match_id)
    if _FINS.get(match_id, {}).get("etat") == "en cours":
        return _FINS[match_id]
    _coding_for_match(db, m)        # vérifie que tout se lit
    st = _FINS[match_id] = {"etat": "en cours", "fait": 0, "total": 0, "tirs": 0}
    ids = json.loads(m.job_ids_json or "[]")
    jobs = [j for j in (db.get(Tracking3DJob, i) for i in ids) if j is not None and j.status == "done"]
    names = {"A": m.team_a_name, "B": m.team_b_name}

    def work():
        try:
            from match_report import read_quarter
            from tracking3d import ball_learn
            from tracking3d.refine_ball import ground_track, read_action, scan
            from tracking3d.to_coding import attack_phases, unexplained_ends
            from tracking3d_routes import _video_path
            import csv as _csv
            plan = []
            for job in jobs:
                d = _dir(job)
                _r, events = read_quarter(d / "resultats")
                with open(d / "resultats" / "trajectoires.csv", encoding="utf-8", newline="") as fh:
                    traj = [r for r in _csv.DictReader(fh) if int(float(r.get("frame") or 0)) % 12 == 0]
                ends = unexplained_ends(attack_phases(traj, names, events), events)
                plan.append((job, ends))
                st["total"] += len(ends)
            for job, ends in plan:
                d = _dir(job)
                params = json.loads(job.params_json or "{}")
                sp = ball_learn.choose_model(d, params.get("ball_color", "jaune"))
                c = pickle.loads((d / "resultats" / "etape_ballon.pkl").read_bytes())
                from tracking3d.pipeline import _auto_sides
                _auto_sides(c["players"], c["cfg"])
                res = {}
                try:
                    res = json.loads((d / "resultats" / "fins_possession.json").read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    res = {}
                for t_end, T in ends:
                    if f"{t_end:.2f}" in res and "erreur" not in res[f"{t_end:.2f}"]:
                        st["fait"] += 1
                        st["tirs"] += 1 if res[f"{t_end:.2f}"].get("tir") else 0
                        continue
                    win = (max(0.0, t_end - 3.0), t_end + 2.0)
                    try:
                        dets, fps_v = scan(d, _video_path(job), [win], step=2, sorter_path=sp)
                        xy = ground_track(dets, fps_v, 2, c["cfg"], c["vcam"],
                                          start_min=0.8 if len(c["cfg"].ball.ranges) >= 2 else None)
                        fr = sorted(f for f in xy if win[0] * fps_v <= f <= win[1] * fps_v)
                        tr_ = [[f / fps_v, float(xy[f][0]), float(xy[f][1])] for f in fr if np.isfinite(xy[f][0])]
                        lec = read_action(tr_, c["players"], c["cfg"], c["fps"], c["start_s"], fps=fps_v / 2)
                        if lec.get("tir") and lec.get("equipe") == T:
                            gx = lec.get("cage_x", 0.0)
                            p0 = next((p for p in tr_ if abs(p[0] - lec.get("t_tir", p[0])) < 0.1), tr_[0] if tr_ else None)
                            res[f"{t_end:.2f}"] = {"tir": True, "equipe": T, "issue": lec.get("issue"),
                                                   "t_tir": lec.get("t_tir", t_end), "preuve": lec.get("preuve", ""),
                                                   "x": f"{abs(p0[1] - gx):.2f}" if p0 else "",
                                                   "y": f"{p0[2]:.2f}" if p0 else ""}
                            st["tirs"] += 1
                        else:
                            res[f"{t_end:.2f}"] = {"tir": False, "raison": lec.get("raison") or lec.get("issue")}
                    except Exception as exc:  # noqa: BLE001
                        import traceback
                        res[f"{t_end:.2f}"] = {"tir": False, "erreur": str(exc)[:120]}
                        st.setdefault("erreurs", [])
                        if len(st["erreurs"]) < 2:
                            st["erreurs"].append(traceback.format_exc()[-600:])
                    st["fait"] += 1
                    (d / "resultats" / "fins_possession.json").write_text(json.dumps(res), encoding="utf-8")
            st["etat"] = "fini"
        except Exception as exc:  # noqa: BLE001
            st.update(etat="erreur", erreur=str(exc)[:300])
    threading.Thread(target=work, daemon=True).start()
    return st


@router.get("/analyser/match/{match_id}/relire-fins-attaque")
def reread_attack_ends_state(match_id: int, request: Request, db: Session = Depends(get_db)):
    local_user(request, db)
    return _FINS.get(match_id, {"etat": "aucun"})


@router.get("/analyser/match/{match_id}/codage.csv")
def match_coding_csv(match_id: int, request: Request, db: Session = Depends(get_db)):
    user = local_user(request, db)
    m = _match_or_404(db, user, match_id)
    text, _rows = _coding_for_match(db, m)
    return Response(content=text, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="codage_match_{m.id}.csv"'})


def _justesse_identites(db, ids):
    """R92 : mesures des numéros affichés (bonnets relus à la main) enregistrées par la route diag-identites :
    « hasard » = bonnets tirés au hasard dans tout le quart-temps ; « reponses » = joueuses répondues."""
    parts = []
    for i, jid in enumerate(ids):
        j = db.get(Tracking3DJob, jid)
        if j is None:
            continue
        lab_q = _quarter_label(j, i)
        for kind, lab in (("hasard", "bonnets tirés au hasard"), ("reponses", "joueuses répondues")):
            try:
                x = json.loads((_dir(j) / "resultats" / f"diag_identites_{kind}.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if x.get("numerotes"):
                parts.append(f"{lab_q}, {lab} : {x['justes']}/{x['numerotes']} numéros affichés justes "
                             f"({x['bonnets']} bonnets lisibles, {x['bonnets'] - x['numerotes']} sans numéro)")
    return "; ".join(parts) or "numéros affichés : justesse non mesurée"


def _fiabilite_match(db, m, rows):
    """R83 : source et justesse mesurée de chaque famille du rapport complet.
    La justesse vient des contrôles réellement faits : avis de l'utilisatrice sur les actions proposées
    (page « Vérifier les actions ») et feuille de match officielle. Rien n'est inventé : sans contrôle, « non évaluée »."""
    # Justesse = avis donnés sur les actions actuellement proposées (même appariement que la page de vérification)
    from tracking3d_routes import _events_rows, _jsonl
    ids = json.loads(m.job_ids_json or "[]")
    agg = {}
    tests = {"tir": lambda r: r.get("type") == "tir",
             "tir:arrêt": lambda r: r.get("type") == "tir" and (r.get("issue") or "").lower() == "arrêt",
             "passe": lambda r: r.get("type") == "passe",
             "perte/interception": lambda r: r.get("type") == "perte/interception"}
    for j in (db.get(Tracking3DJob, i) for i in ids):
        if j is None or j.status != "done":
            continue
        d = _dir(j)
        try:
            evr = _events_rows(d)
            judged = {int(a["frame_debut"]): a for a in _jsonl(d / "actions_avis.jsonl") if a.get("frame_debut") not in (None, "")}
        except Exception:  # noqa: BLE001
            continue
        for key, test in tests.items():
            a_ = agg.setdefault(key, [0, 0])
            for r in evr:
                if not test(r):
                    continue
                f = int(r.get("frame_debut") or -99)
                av = next((judged[g] for g in judged if abs(g - f) <= 3), None)
                if av is None:
                    continue
                a_[0] += 1
                a_[1] += av.get("type_reel") == r.get("type") and (not av.get("issue_reelle") or av.get("issue_reelle") == av.get("issue_proposee"))

    def ctl(t, label):
        a = agg.get(t)
        if not a or not a[0]:
            return f"{label} : pas encore vérifiées"
        return f"{label} : {round(100*a[1]/a[0])} % justes sur {a[0]} vérifiées"
    feuille = any(r.get("note") == "feuille" for r in rows)
    goals = [r for r in rows if r.get("type") == "tir" and r.get("issue") == "but"]
    loc = sum(1 for r in goals if str(r.get("x") or "").strip())
    F = "Feuille de match officielle (FFN)"
    return {
        "Buts et score": dict(source=(F + " ; position du tir : vidéo") if feuille else "Vidéo",
                              justesse=(f"score et buteuses 100 % (feuille) ; {loc}/{len(goals)} buts localisés" if feuille else "non évaluée")),
        "Tirs, cadrage, conversion": dict(source="Vidéo : ballon suivi + relecture des fins d'attaque sans tir",
                                          justesse=ctl("tir", "tirs")),
        "Passes, réussite, réseau": dict(source="Vidéo : ballon + identités des joueuses", justesse=ctl("passe", "passes")),
        "Possessions, pertes, durée": dict(source="Vidéo : placement des deux équipes (moitié de bassin occupée)",
                                           justesse=ctl("perte/interception", "pertes")),
        "Gardiennes, arrêts, relances": dict(source="Vidéo : gardienne en poste ; arrêts = tirs cadrés non marqués",
                                             justesse=ctl("tir:arrêt", "arrêts")),
        "Défense, duels, pression": dict(source="Vidéo : ballon (interceptions, contres)", justesse=ctl("perte/interception", "pertes et interceptions")),
        "Fautes, exclusions, penalties": dict(source=F if feuille else "Vidéo", justesse="100 % (feuille)" if feuille else "non évaluée"),
        "Supériorité, infériorité, transitions": dict(source=(F + " (exclusions) + vidéo (issue)") if feuille else "Vidéo",
                                                      justesse="exclusions 100 % ; issues des supériorités non vérifiées" if feuille else "non évaluée"),
        "Temps de jeu, rotations": dict(source="Vidéo : présence au poste de gardienne ; joueuses de champ non mesurées",
                                        justesse="gardiennes : changements vus à ±2 min"),
        "Distances, vitesses, charge": dict(source="Suivi 3D calibré, identités par numéros lus + logique physique",
                                            justesse=_justesse_identites(db, ids)),
        "Jeu sans ballon, espaces": dict(source="Suivi 3D calibré", justesse="positions : non évaluée"),
        "Choix de tir, alternatives, 3D": dict(source="Tirs localisés + suivi 3D synchronisé", justesse="non évaluée"),
    }


@router.get("/analyser/match/{match_id}/verifier", response_class=HTMLResponse)
def match_verify_hub(match_id: int, request: Request, db: Session = Depends(get_db)):
    """R83b : tableau de bord des vérifications : par quart-temps et par type d'action, combien de propositions
    restent à juger, combien sont jugées et leur justesse ; un clic ouvre la page de vérification filtrée."""
    from html import escape as _e
    from tracking3d_routes import _events_rows, _jsonl
    user = local_user(request, db)
    m = _match_or_404(db, user, match_id)
    ids = json.loads(m.job_ids_json or "[]")
    jobs = [j for j in (db.get(Tracking3DJob, i) for i in ids) if j is not None and j.status == "done"]
    kinds = [("tir:arrêt", "Tirs arrêtés", lambda r: r.get("type") == "tir" and (r.get("issue") or "").lower() == "arrêt"),
             ("tir", "Tous les tirs", lambda r: r.get("type") == "tir"),
             ("passe", "Passes", lambda r: r.get("type") == "passe"),
             ("perte/interception", "Pertes de balle et interceptions", lambda r: r.get("type") == "perte/interception"),
             ("tir:contré", "Tirs contrés (contres)", lambda r: r.get("type") == "tir" and (r.get("issue") or "").lower() == "contré")]
    head = "".join(f"<th>{_e(_quarter_label(j, i))}</th>" for i, j in enumerate(jobs))
    body = ""
    tot_j = tot_ok = 0
    for key, lab, test in kinds:
        cells = ""
        for j in jobs:
            d = _dir(j)
            rows = _events_rows(d)
            judged = {int(a["frame_debut"]): a for a in _jsonl(d / "actions_avis.jsonl") if a.get("frame_debut") not in (None, "")}
            sel = [r for r in rows if test(r)]
            done = ok = 0
            for r in sel:
                f = int(r.get("frame_debut") or -99)
                a = next((judged[g] for g in judged if abs(g - f) <= 3), None)
                if a is None:
                    continue
                done += 1
                ok += a.get("type_reel") == r.get("type") and (not a.get("issue_reelle") or a.get("issue_reelle") == a.get("issue_proposee"))
            if key != "tir":
                tot_j += done; tot_ok += ok
            reste = len(sel) - done
            jus = f"<br><small>{round(100*ok/done)} % justes ({done})</small>" if done else ""
            link = f"/tracking-3d/actions-verif?job={j.id}&filtre={key}"
            cells += (f"<td>{'<a href=' + chr(34) + link + chr(34) + '>' + str(reste) + ' à vérifier</a>' if reste else '✓ tout vérifié' if sel else '–'}{jus}</td>")
        body += f"<tr><th style='text-align:left'>{_e(lab)}</th>{cells}</tr>"
    # R83e : numéros proposés par Claude (page « Renforcer les numéros »), à confirmer avant application
    cells = ""
    for j in jobs:
        f = _dir(j) / "renforcer_reponses.jsonl"
        last, checked = {}, set()
        if f.exists():
            for line in f.read_text(encoding="utf-8").splitlines():
                try:
                    a = json.loads(line)
                except ValueError:
                    continue
                (checked.add(a.get("cle")) if a.get("source") == "verification" else last.__setitem__(a.get("cle"), a))
        n = sum(1 for k, a in last.items() if a.get("source") == "claude" and k not in checked)
        link = f"/tracking-3d/jobs/{j.id}/renforcer/verifier"
        cells += f"<td>{('<a href=' + chr(34) + link + chr(34) + '>' + str(n) + ' à confirmer</a>') if n else '–'}</td>"
    body += f"<tr><th style='text-align:left'>Numéros proposés par Claude</th>{cells}</tr>"
    # R115 : numéros corrigés à la main : ils entrent dans le rapport après la relecture du quart-temps
    cells = ""
    for j in jobs:
        nf, ev = _dir(j) / "numeros_joueuses.jsonl", _dir(j) / "resultats" / "evenements.csv"
        new = 0
        if nf.exists() and ev.exists():
            t_ev = ev.stat().st_mtime
            stamp = __import__("time").strftime("%Y-%m-%d %H:%M:%S", __import__("time").localtime(t_ev))
            for line in nf.read_text(encoding="utf-8").splitlines():
                try:
                    new += json.loads(line).get("quand", "") > stamp
                except ValueError:
                    pass
        cells += (f"<td><a href='#' onclick=\"return appl(this,{j.id})\">Appliquer {new} correction{'s' if new > 1 else ''}</a></td>"
                  if new else "<td>✓ à jour</td>")
    body += f"<tr><th style='text-align:left'>Numéros corrigés à intégrer au rapport</th>{cells}</tr>"
    glob = f"{round(100*tot_ok/tot_j)} % des actions vérifiées sont justes ({tot_j} vérifiées)" if tot_j else "aucune action vérifiée"
    html = f"""<!doctype html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Vérifications · {_e(m.title or '')}</title><style>body{{font:15px system-ui,sans-serif;margin:24px;max-width:980px}}
table{{border-collapse:collapse;width:100%}}td,th{{border-bottom:1px solid #ddd;padding:8px;text-align:center}}a{{color:#0b5cad}}
.sub{{color:#5c6370;font-size:13px}}</style></head><body>
<h1>Vérifier les stats du match</h1><p class="sub">Chaque vérification mesure la justesse du rapport complet (colonne « Justesse »)
et sert à entraîner la détection. Commencer par les tirs arrêtés, puis les pertes et les passes.</p>
<p><b>{_e(glob)}</b> · <a href="/analyser/match/{m.id}/rapport-complet">Rapport complet</a> · <a href="/analyser/match/{m.id}">Rapport du match</a></p>
<table><thead><tr><th></th>{head}</tr></thead><tbody>{body}</tbody></table>
<p class="sub">Les actions corrigées (type, issue, équipe, gardienne) sont intégrées au rapport complet dès qu'il est rouvert.
Les numéros corrigés demandent de relire le quart-temps (bouton « Appliquer », quelques minutes).</p>
<script>async function appl(a,id){{if(a.dataset.busy)return false;a.dataset.busy=1;a.textContent='Relecture du quart-temps en cours… (quelques minutes)';
try{{const r=await fetch('/tracking-3d/jobs/'+id+'/rejouer-ballon?numeros=0&effectif=1&relire=0',{{method:'POST'}});
a.textContent=r.ok?'✓ appliqué : rapport complet à jour':'Échec ('+r.status+')';}}catch(e){{a.textContent='Échec : '+e;}}return false;}}</script></body></html>"""
    return HTMLResponse(html)


def _full_report_html(db, m, offline=False) -> str:
    """R82 / R114 : rapport complet (moteur statistique `analytics`) alimenté automatiquement par l'analyse vidéo.
    offline=True : version à télécharger (fichier autonome, sans liens vers le logiciel)."""
    from analytics.cli import generate_report
    text, rows = _coding_for_match(db, m)
    n_feuille = sum(1 for r in rows if str(r.get("note") or "").startswith("feuille"))
    banner = (f"Rapport alimenté automatiquement par l'analyse vidéo des quart-temps ({len(rows)} actions codées, "
              f"dont {n_feuille} de la feuille de match officielle). Buts, exclusions et penalties viennent de la feuille ; "
              "passes, tirs, pertes, arrêts et contres de la vidéo (candidats vérifiés en partie).")
    tracking = getattr(_coding_for_match, "tracking", None)
    nf = getattr(_coding_for_match, "non_fiables", [])
    if nf:
        banner += (" Numéros des joueuses mesurés peu fiables en " + ", ".join(f"P{p}" for p in nf)
                   + " (bonnets tirés au hasard) : les actions vidéo de ces périodes comptent pour l'équipe, pas pour une joueuse.")
    nc = getattr(_coding_for_match, "corrections", 0)
    if nc:
        banner += f" {nc} action{'s' if nc > 1 else ''} corrigée{'s' if nc > 1 else ''} à la main (page « Vérifier les stats ») : correction{'s' if nc > 1 else ''} intégrée{'s' if nc > 1 else ''}."
    fiab = _fiabilite_match(db, m, rows)
    noms = {"A": {}, "B": {}}
    try:      # R83c : nom officiel de chaque joueuse (feuille de match) à côté de son numéro
        for p in match_data(db, m).get("players") or []:
            T = "A" if p.get("equipe") == m.team_a_name else "B" if p.get("equipe") == m.team_b_name else None
            if T and p.get("nom") and p.get("numero") is not None:
                noms[T][str(p["numero"])] = p["nom"]
    except Exception:  # noqa: BLE001
        pass
    try:      # R116 : noms de la feuille déposée (effectifs) pour les numéros encore sans nom
        ids = json.loads(m.job_ids_json or "[]")
        for j in (db.get(Tracking3DJob, i) for i in ids):
            f = _dir(j) / "feuille_match.json" if j is not None else None
            if f is not None and f.exists():
                eff = json.loads(f.read_text(encoding="utf-8")).get("effectifs") or {}
                for T in ("A", "B"):
                    for num, nom in ((eff.get(T) or {}).get("joueuses") or {}).items():
                        noms[T].setdefault(str(num), nom)
                break
    except (OSError, ValueError):
        pass
    meta = {"noms_joueuses": noms}
    if not offline:
        meta.update(verifier=f"/analyser/match/{m.id}/verifier", reconstitution_3d=f"/analyser/match/{m.id}/reconstitution-3d",
                    telecharger=f"/analyser/match/{m.id}/rapport.html", enregistrer=f"/analyser/match/{m.id}/enregistrer-rapport")
    try:
        html, errors = generate_report(text, team_names=(m.team_a_name, m.team_b_name), title=m.title or "Rapport de match",
                                       banner=banner, tracking=tracking if tracking and tracking.get("frames") else None,
                                       fiabilite=fiab, meta=meta)
    except Exception as exc:  # noqa: BLE001  (le suivi ne doit pas empêcher le rapport)
        html, errors = generate_report(text, team_names=(m.team_a_name, m.team_b_name),
                                       title=m.title or "Rapport de match", banner=banner + f" (suivi non branché : {exc})")
    if errors:
        html = html.replace("</body>", "<!-- lignes refusées : " + str(len(errors)) + " -->" + "</body>")
    return html


@router.get("/analyser/match/{match_id}/rapport-complet", response_class=HTMLResponse)
def match_full_report(match_id: int, request: Request, db: Session = Depends(get_db)):
    user = local_user(request, db)
    m = _match_or_404(db, user, match_id)
    return HTMLResponse(_full_report_html(db, m))


def _quarter_jobs(db, m):
    ids = json.loads(m.job_ids_json or "[]")
    jobs = [j for j in (db.get(Tracking3DJob, i) for i in ids) if j is not None and j.status == "done"]
    out = {}
    for i, job in enumerate(jobs):
        lab = _quarter_label(job, i)
        out[int(lab[1]) if lab.startswith("Q") else i + 1] = job
    return out


def _numbers_unreliable(res):
    """R98 : numéros mesurés peu fiables (bonnets tirés au hasard, moins de 60 % de justes)."""
    try:
        dj = json.loads((res / "diag_identites_hasard.json").read_text(encoding="utf-8"))
        return dj.get("numerotes", 0) >= 5 and dj["justes"] / dj["numerotes"] < 0.6
    except (OSError, ValueError, KeyError, ZeroDivisionError):
        return False


@router.get("/analyser/match/{match_id}/scene-3d.json")
def match_scene_3d(match_id: int, request: Request, q: int = 1, db: Session = Depends(get_db)):
    """R104 : scène 3D d'un quart-temps reconstruite depuis le suivi actuel (trajectoires + ballon rejoués, numéros
    à jour), au format de la visionneuse (joueuses, ballon 3D, ~5 images/s)."""
    import csv as _csv
    user = local_user(request, db)
    m = _match_or_404(db, user, match_id)
    job = _quarter_jobs(db, m).get(q)
    if job is None:
        raise HTTPException(404, "quart-temps non analysé")
    res = _dir(job) / "resultats"
    unreliable = _numbers_unreliable(res)
    frames, players = {}, {}
    with open(res / "trajectoires.csv", encoding="utf-8", newline="") as fh:
        rows = list(_csv.DictReader(fh))
    ts = {}
    for r in rows:
        ts.setdefault(int(float(r["frame"])), float(r["t_s"]))
    fr = sorted(ts)
    fps = (len(fr) - 1) / max(1e-6, ts[fr[-1]] - ts[fr[0]]) if len(fr) > 1 else 25.0
    step = max(1, round(fps / 5))
    for r in rows:
        f = int(float(r["frame"]))
        if f % step:
            continue
        try:
            x, y = float(r["x_m"]), float(r["y_m"])
        except (TypeError, ValueError):
            continue
        pid = r.get("id") or ""
        lab = str(r.get("joueuse") or "")
        T = "A" if r.get("equipe") == m.team_a_name else "B" if r.get("equipe") == m.team_b_name else None
        if pid not in players:
            gk = lab.startswith("G")
            num = "".join(ch for ch in lab if ch.isdigit())
            shown = ("G" if gk else "") + (num if num and (gk or not unreliable) and "?" not in lab else "?")
            players[pid] = {"label": shown, "team": r.get("equipe"), "cls": "GK" if gk else (T or "A")}
        frames.setdefault(f, {"t": round(float(r["t_s"]), 2), "p": [], "b": None, "s": ""})["p"].append(
            [pid, round(x, 2), round(y, 2)])
    try:
        with open(res / "ballon.csv", encoding="utf-8", newline="") as fh:
            for r in _csv.DictReader(fh):
                f = int(float(r["frame"]))
                if f in frames:
                    try:
                        frames[f]["b"] = [round(float(r["x_m"]), 2), round(float(r["y_m"]), 2),
                                          round(float(r.get("z_m") or 0), 2)]
                    except (TypeError, ValueError):
                        pass
                    frames[f]["s"] = r.get("etat") or ""
    except OSError:
        pass
    return JSONResponse({"pool": {"length": 25, "width": 20, "goal_width": 3, "goal_height": 0.9}, "fps": fps / step,
                         "players": players, "frames": [frames[k] for k in sorted(frames)]})


@router.get("/analyser/match/{match_id}/reconstitution-3d", response_class=HTMLResponse)
def match_reconstruction_3d(match_id: int, request: Request, q: int = 1, db: Session = Depends(get_db)):
    """R104 : reconstitution 3D complète, quart-temps par quart-temps : joueuses (numéros), ballon 3D, vues dessus,
    tribune, côté, derrière chaque but, arbitre ; liste des actions codées pour sauter au bon instant."""
    from html import escape as _e
    user = local_user(request, db)
    m = _match_or_404(db, user, match_id)
    qj = _quarter_jobs(db, m)
    if q not in qj:
        q = min(qj) if qj else 1
    acts = []
    try:
        _t, rows = _coding_for_match(db, m)
        off = (getattr(_coding_for_match, "offsets", {}) or {}).get(q, 0.0)
        lab = {"but": "But", "arret": "Tir arrêté", "hors_cadre": "Tir hors cadre", "contre": "Tir contré", "poteau": "Poteau"}
        other = {"exclusion": "Exclusion", "perte": "Perte", "interception": "Interception",
                 "penalty_concede": "Penalty concédé", "temps_mort": "Temps mort"}
        for r in rows:
            if r.get("periode") != q or not r.get("video_s"):
                continue
            typ = r.get("type")
            if typ == "tir":
                txt = lab.get(r.get("issue"), "Tir") + (" (contre-attaque)" if r.get("situation") == "contre_attaque" else "")
            elif typ in other:
                txt = other[typ]
            else:
                continue
            team = m.team_a_name if r.get("equipe") == "A" else m.team_b_name
            acts.append((float(r["video_s"]) - off, r.get("chrono") or "",
                         f"{txt} · {team}" + (f" #{r['joueur']}" if r.get("joueur") else ""), r.get("equipe")))
        acts.sort()
    except Exception:  # noqa: BLE001
        acts = []
    unreliable = q in qj and _numbers_unreliable(_dir(qj[q]) / "resultats")
    tabs = "".join(f'<a class="tab{" on" if k == q else ""}" href="?q={k}">P{k}</a>' for k in sorted(qj))
    li = "".join(f'<li tabindex="0" data-t="{t:.1f}"><b>{_e(c)}</b> <span class="chip {T}"></span>{_e(x)}</li>'
                 for t, c, x, T in acts)
    views = "".join(f'<button type="button" data-v="{v}" aria-pressed="{str(v == "tribune").lower()}">{l}</button>' for v, l in (
        ("tribune", "Tribune"), ("dessus", "Dessus"), ("cote", "Côté, ras de l'eau"), ("but", "Derrière le but gauche"),
        ("but2", "Derrière le but droit"), ("arbitre", "Côté arbitre")))
    warn = " Numéros masqués sur ce quart-temps : mesurés peu fiables." if unreliable else ""
    return HTMLResponse(f"""<!doctype html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Reconstitution 3D · {_e(m.title or '')} · P{q}</title><link rel="stylesheet" href="/static/tracking3d.css">
<style>body{{margin:0;font-family:system-ui,"Segoe UI",sans-serif;background:#0b1620;color:#e8f4f8}}main{{max-width:1280px;margin:0 auto;padding:14px}}
h1{{font-size:20px;margin:4px 0}}p{{color:#9fb7c4;margin:0 0 8px;font-size:14px}}a{{color:#8fc1ff}}
.tab{{display:inline-block;padding:6px 14px;border-radius:8px;background:#163040;margin-right:6px;text-decoration:none;color:#e8f4f8}}.tab.on{{background:#1f7fb3}}
.lay{{display:grid;grid-template-columns:1fr 300px;gap:12px}}@media(max-width:900px){{.lay{{grid-template-columns:1fr}}}}
.t3d-viewer{{height:62vh;min-height:380px}}#t3d-events{{list-style:none;margin:0;padding:0;max-height:66vh;overflow:auto;font-size:13px}}
#t3d-events li{{padding:6px 8px;border-bottom:1px solid #1d3442;cursor:pointer}}#t3d-events li.on{{background:#1f7fb3}}
.chip{{display:inline-block;width:9px;height:9px;border-radius:50%;margin:0 5px}}.chip.A{{background:#f4f6f7}}.chip.B{{background:#2a7de1}}
.btn{{background:#1f7fb3;color:#fff;border:0;border-radius:8px;padding:8px 14px;cursor:pointer}}</style></head><body><main>
<p><a href="/analyser/match/{m.id}/rapport-complet">← Rapport complet</a></p>
<h1>Reconstitution 3D du match · {_e(m.team_a_name)} – {_e(m.team_b_name)}</h1>
<p>{tabs}</p>
<p>Positions mesurées sur la vidéo (bassin 25 × 20 m) ; numéros reconnus par le suivi (« ? » = non reconnu).{warn}
Blanc = {_e(m.team_a_name)}, bleu = {_e(m.team_b_name)}, rouge = gardiennes, jaune = ballon à sa hauteur réelle. Glisser pour tourner, molette pour zoomer ; cliquer une action pour y aller.</p>
<div class="lay"><div>
<div id="t3d-viewer" class="t3d-viewer" data-scene="/analyser/match/{m.id}/scene-3d.json?q={q}">
  <canvas id="t3d-canvas" aria-label="Reconstitution 3D du bassin"></canvas>
  <div class="t3d-hud"><span class="t3d-chip" id="t3d-hud-t">chargement…</span><span class="t3d-chip" id="t3d-hud-b">ballon —</span></div>
  <div class="t3d-views">{views}</div>
</div>
<div class="t3d-transport"><button class="btn primary" type="button" id="t3d-play">Lecture</button>
<input type="range" id="t3d-seek" min="0" max="0" value="0" aria-label="Position"><span id="t3d-time" class="t3d-time">0,0 s</span>
<select id="t3d-speed" aria-label="Vitesse"><option value="0.5">×0,5</option><option value="1" selected>×1</option><option value="2">×2</option><option value="4">×4</option><option value="8">×8</option></select></div>
</div><div><h3 style="margin:4px 0 6px">Actions du P{q} ({len(acts)})</h3><ul id="t3d-events">{li}</ul></div></div>
</main><script src="/static/tracking3d.js"></script></body></html>""")


@router.get("/analyser/match/{match_id}", response_class=HTMLResponse)
def match_report_page(match_id: int, request: Request, db: Session = Depends(get_db)):
    user = local_user(request, db)
    m = _match_or_404(db, user, match_id)
    tracking.resume_interrupted(db, user.id)
    data = match_data(db, m)
    try:      # R87 : possession = temps d'attaque placée de chaque équipe (même source que le rapport complet)
        _txt, crow = _coding_for_match(db, m)
        poss = sorted((float(r.get("video_s") or 0), r["equipe"]) for r in crow if r.get("type") == "possession")
        dur = {"A": 0.0, "B": 0.0}
        for (t0, T), (t1, _T) in zip(poss, poss[1:]):
            if 0 < t1 - t0 <= 40.0:
                dur[T] += t1 - t0
        tot = dur["A"] + dur["B"]
        if tot >= 120:
            pa, pb = 100 * dur["A"] / tot, 100 * dur["B"] / tot
            for t in data.get("teams") or []:
                t["possession_pct"] = round(pa if t.get("nom") == m.team_a_name else pb, 1)
            data["synthese"] = [(f"Possession (temps d'attaque, placement des équipes) : {m.team_a_name} {pa:.0f} % – "
                                 f"{m.team_b_name} {pb:.0f} %.") if str(x).startswith("Possession :") else x
                                for x in data.get("synthese") or []]
        # R87b : temps de jeu des gardiennes = entrées / sorties du codage (changement daté par le suivi, R86)
        gk = {}
        for r in crow:
            if r.get("type") in ("entree", "sortie") and r.get("note") == "gardienne":
                gk.setdefault((r["equipe"], str(r["joueur"]), r["periode"]), []).append(r)
        secs = {}
        for (T, n, _per), rs in gk.items():
            def _s(c):
                mm, ss = str(c).split(":")
                return int(mm) * 60 + int(ss)
            ent = [_s(r["chrono"]) for r in rs if r["type"] == "entree"]
            sor = [_s(r["chrono"]) for r in rs if r["type"] == "sortie"]
            if ent and sor:
                secs[(T, n)] = secs.get((T, n), 0) + max(0, max(ent) - min(sor))
        for p_ in data.get("players") or []:
            T = "A" if p_.get("equipe") == m.team_a_name else "B" if p_.get("equipe") == m.team_b_name else None
            k = (T, str(p_.get("numero")))
            if p_.get("gardienne") and k in secs:
                p_["temps_jeu_s"] = float(secs[k])
                p_["temps_jeu_min"] = round(secs[k] / 60, 1)
    except Exception:  # noqa: BLE001 - à défaut, la possession du ballon suivi reste affichée
        pass
    try:
        jobs, quarters = _jobs_quarters(db, m)
        data["export"] = ensure_export(db, m, jobs, quarters, data)
    except Exception as e:  # noqa: BLE001 - le rapport en ligne reste affiché
        data["export"] = {"erreur": str(e)[:300]}
    return _render(request, "local_match_report.html", match=m, data=data,
                   color_labels=tracking.COLOR_LABELS, ball_labels=tracking.BALL_LABELS)


# ------------------------------------------------------------------ dossier de rapport à côté des vidéos
def _meta_file(m) -> Path:
    return tracking.UPLOAD_ROOT / "matchs" / str(m.id) / "dossier.json"


def export_dest(m) -> Path | None:
    try:
        d = json.loads(_meta_file(m).read_text(encoding="utf-8")).get("rapport")
        return Path(d) if d else None
    except (OSError, ValueError):
        return None


def set_export_dest(m, dest: Path):
    f = _meta_file(m)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"rapport": str(dest)}, ensure_ascii=False), encoding="utf-8")


def _quarter_data(db, m, jobs, quarters, idx) -> dict:
    """Données d'un seul quart-temps, au format du rapport du match."""
    from match_report import consolidate
    from report_export import quarter_goals
    q, job = quarters[idx], jobs[idx]
    data = consolidate([q], {"A": m.team_a_name, "B": m.team_b_name})
    data["quarters"][0]["job_id"] = job.id
    res = _dir(job) / "resultats"
    tactics = []
    try:
        tj = json.loads((res / "tactique.json").read_text(encoding="utf-8"))
        tactics.append({"label": q["label"], "job_id": job.id, "observations": tj.get("observations") or [],
                        "couverture_pct": tj.get("couverture_pct"),
                        "avertissement": (tj.get("qualite_suivi") or {}).get("avertissement", ""),
                        "html": (res / "rapport_tactique.html").exists()})
    except (OSError, ValueError):
        pass
    data["tactics"] = tactics
    g = quarter_goals(res, q["label"])
    names = [t["nom"] for t in data.get("teams", [])] or [m.team_a_name, m.team_b_name]
    g["score_estime"] = {n: g["score_estime"].get(n, 0) for n in names}
    g["observations"] = tactics[0]["observations"] if tactics else []
    g["couverture_pct"] = tactics[0]["couverture_pct"] if tactics else None
    g["avertissement"] = tactics[0]["avertissement"] if tactics else ""
    g["files"] = {}
    data["chain"] = g
    data["colors"] = json.loads(m.colors_json or "{}")
    data["official"] = None
    return data


def ensure_export(db, m, jobs, quarters, data, force=False) -> dict:
    """Écrit / met à jour le dossier de rapport (Q1…Q4, Match_complet, 00_LISEZ-MOI) dès qu'un fichier est
    terminé. Ne réécrit que ce qui a changé ; ne touche jamais aux vidéos ni aux contrôles de la relecture."""
    import report_export as rx
    dest = export_dest(m)
    if dest is None:
        return {"dest": None}
    stamp_f = tracking.UPLOAD_ROOT / "matchs" / str(m.id) / "export.json"
    def mt(j):
        f = _dir(j) / "resultats" / "resume.json"
        return f.stat().st_mtime if f.exists() else 0
    key = {"jobs": [[j.id, j.status, mt(j)] for j in jobs],
           "chain": (chain_dir(m) / "fichiers.json").read_text(encoding="utf-8")
           if (chain_dir(m) / "fichiers.json").exists() else ""}
    try:
        old = json.loads(stamp_f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        old = None
    rows, env = [], tracking.templates.env
    js = (tracking.BASE_DIR / "static" / "tracking3d.js").read_text(encoding="utf-8")
    css = (tracking.BASE_DIR / "static" / "tracking3d.css").read_text(encoding="utf-8")
    redo = force or old != key or not dest.exists()
    for i, (q, job) in enumerate(zip(quarters, jobs)):
        folder = dest / q["label"]
        etat = {"done": "fait", "running": f"en cours ({job.progress or 0} %)", "queued": "en attente",
                "error": "à refaire (erreur)", "stopped": "arrêtée"}.get(job.status, job.status)
        has = job.status == "done"
        if has and redo:
            res = _dir(job) / "resultats"
            folder.mkdir(parents=True, exist_ok=True)
            for n in rx.QUARTER_DATA:
                rx._copy(res / n, folder / "donnees" / n)
            rx._copy(res / "cartes_chaleur.png", folder / "cartes" / "cartes_chaleur.png")
            rx._copy(res / "rapport_tactique.html", folder / "rapport_tactique.html")
            # vidéo annotée : laissée dans le dossier de l'analyse (souvent > 1 Go : pas dans un dossier
            # synchronisé) ; une copie déjà faite par une version précédente est retirée
            (folder / "video_annotee_web.mp4").unlink(missing_ok=True)
            if (res / "scene3d.json").exists():
                rx._copy(res / "scene3d.json", folder / "scene3d.json")
                (folder / "visualiseur_3d.html").write_text(
                    rx.viewer_html((res / "scene3d.json").read_text(encoding="utf-8"), f"{m.title} · {q['label']}",
                                   js, css), encoding="utf-8")
            qd = _quarter_data(db, m, jobs, quarters, i)
            qd["img_equipes"], qd["img_joueuses"] = "", ""     # cartes en fichiers à côté : rapport léger
            qd["img_rel_equipes"] = "cartes/cartes_chaleur.png" if (folder / "cartes" / "cartes_chaleur.png").exists() else ""
            page = env.get_template("local_match_report.html").render(
                request=None, app_name="AquaMetric", web_demo_mode=False, match=m, data=qd, export=True, folder=True,
                quarter_only=q["label"], color_labels=tracking.COLOR_LABELS, ball_labels=tracking.BALL_LABELS)
            (folder / "rapport.html").write_text(page, encoding="utf-8")
        rows.append({"dossier": q["label"], "etat": etat, "verdict": rx.read_verdict(folder),
                     "rapport": (folder / "rapport.html").exists(), "viewer": (folder / "visualiseur_3d.html").exists()})
    all_done = bool(jobs) and all(j.status == "done" for j in jobs)
    mc = dest / "Match_complet"
    if all_done and data.get("chain", {}).get("ready") and redo:
        cd = chain_dir(m)
        for n in rx.CHAIN_DATA:
            rx._copy(cd / n, mc / "donnees" / n)
        for n in ("cartes_equipes.png", "cartes_joueuses.png"):
            rx._copy(cd / n, mc / "cartes" / n)
        rx._copy(cd / "rapport_tactique.html", mc / "rapport_tactique.html")
        md = dict(data)
        md["img_equipes"], md["img_joueuses"] = "", ""
        md["img_rel_equipes"] = "cartes/cartes_equipes.png" if (mc / "cartes" / "cartes_equipes.png").exists() else ""
        md["img_rel_joueuses"] = "cartes/cartes_joueuses.png" if (mc / "cartes" / "cartes_joueuses.png").exists() else ""
        page = env.get_template("local_match_report.html").render(
            request=None, app_name="AquaMetric", web_demo_mode=False, match=m, data=md, export=True, folder=True,
            color_labels=tracking.COLOR_LABELS, ball_labels=tracking.BALL_LABELS)
        mc.mkdir(parents=True, exist_ok=True)
        try:      # R114 : le dossier du match reçoit le rapport complet ; l'ancien rapport n'est plus proposé
            page = _full_report_html(db, m, offline=True)
        except Exception:  # noqa: BLE001
            pass
        (mc / "rapport.html").write_text(page, encoding="utf-8")
    rows.append({"dossier": "Match_complet",
                 "etat": "fait" if (mc / "rapport.html").exists() else "après les 4 quarts",
                 "verdict": rx.read_verdict(mc), "rapport": (mc / "rapport.html").exists(), "viewer": False})
    dest.mkdir(parents=True, exist_ok=True)
    limits = ["Score : buts déduits de la vidéo (tir cadré puis remise en jeu au centre) ; le tableau "
              "d'affichage n'est pas lu.",
              "Passes, tirs et pertes sont des candidats à vérifier tant que le ballon n'est pas suivi de façon fiable.",
              "Numéros de bonnet : lus quand le bonnet est assez grand à l'image ; un numéro non lu reste indéterminé.",
              "Instants mal calibrés exclus (aucune position plutôt qu'une position fausse) : part indiquée par quart."]
    rx.write_readme(dest, f"Rapport · {m.title}", rows, limits)
    if redo:
        stamp_f.write_text(json.dumps(key), encoding="utf-8")
    return {"dest": str(dest), "rows": rows}


@router.post("/analyser/match/{match_id}/dossier")
def match_set_dest(match_id: int, request: Request, payload: dict, db: Session = Depends(get_db)):
    """Dossier où ranger le rapport (par défaut : à côté des vidéos, « Rapport_<match> »)."""
    user = local_user(request, db)
    m = _match_or_404(db, user, match_id)
    dest = Path(str(payload.get("chemin") or "").strip().strip('"'))
    if not dest.is_absolute():
        raise HTTPException(status_code=400, detail="Chemin complet du dossier attendu.")
    set_export_dest(m, dest)
    return match_export(match_id, request, db)


@router.post("/analyser/match/{match_id}/exporter")
def match_export(match_id: int, request: Request, db: Session = Depends(get_db)):
    user = local_user(request, db)
    m = _match_or_404(db, user, match_id)
    jobs, quarters = _jobs_quarters(db, m)
    return ensure_export(db, m, jobs, quarters, match_data(db, m), force=True)


@router.get("/analyser/match/{match_id}/export/{path:path}")
def match_export_file(match_id: int, path: str, request: Request, db: Session = Depends(get_db)):
    """Lecture des fichiers du dossier de rapport (relecture dans le navigateur, liens relatifs conservés)."""
    from fastapi.responses import FileResponse
    import mimetypes
    user = local_user(request, db)
    m = _match_or_404(db, user, match_id)
    dest = export_dest(m)
    if dest is None:
        raise HTTPException(status_code=404, detail="Aucun dossier de rapport.")
    target = (dest / path).resolve() if path else dest.resolve()
    if dest.resolve() not in target.parents and target != dest.resolve():
        raise HTTPException(status_code=400, detail="Chemin hors du dossier de rapport.")
    if target.is_dir():
        return {"dossier": str(target), "contenu": sorted(
            [{"nom": p.name, "dossier": p.is_dir(), "taille": p.stat().st_size if p.is_file() else None}
             for p in target.iterdir()], key=lambda x: (not x["dossier"], x["nom"]))}
    if not target.exists():
        raise HTTPException(status_code=404, detail="Fichier absent.")
    mt = mimetypes.guess_type(target.name)[0] or ("text/markdown" if target.suffix == ".md" else "application/octet-stream")
    if target.suffix in (".md", ".csv", ".json"):
        mt += "; charset=utf-8"
    return FileResponse(target, media_type=mt)


@router.post("/analyser/match/{match_id}/controle/{dossier}")
def match_write_control(match_id: int, dossier: str, request: Request, payload: dict, db: Session = Depends(get_db)):
    """Verdict de la relecture d'un dossier (Q1…Q4, Match_complet) : controle_qualite.md, puis 00_LISEZ-MOI."""
    user = local_user(request, db)
    m = _match_or_404(db, user, match_id)
    if dossier not in ("Q1", "Q2", "Q3", "Q4", "Match_complet"):
        raise HTTPException(status_code=400, detail="Dossier inconnu.")
    dest = export_dest(m)
    if dest is None:
        raise HTTPException(status_code=404, detail="Aucun dossier de rapport.")
    text = str(payload.get("texte") or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="Texte du contrôle vide.")
    (dest / dossier).mkdir(parents=True, exist_ok=True)
    (dest / dossier / "controle_qualite.md").write_text(text + "\n", encoding="utf-8")
    jobs, quarters = _jobs_quarters(db, m)
    return ensure_export(db, m, jobs, quarters, match_data(db, m))


def _jobs_quarters(db, m):
    ids = json.loads(m.job_ids_json or "[]")
    jobs = [j for j in (db.get(Tracking3DJob, i) for i in ids) if j is not None]
    from match_report import read_quarter
    quarters = []
    for i, job in enumerate(jobs):
        resume, events = read_quarter(_dir(job) / "resultats") if job.status == "done" else (None, [])
        quarters.append({"label": _quarter_label(job, i), "status": job.status, "progress": job.progress or 0,
                         "message": job.message or "", "resume": resume, "events": events, "job_id": job.id,
                         "duration_s": job.duration_s or 0.0})
    return jobs, quarters


@router.get("/analyser/match/{match_id}/rapport.html")
def match_report_download(match_id: int, request: Request, db: Session = Depends(get_db)):
    """R114 : le téléchargement donne le rapport complet (un fichier HTML autonome, s'ouvre partout, s'imprime en PDF)."""
    user = local_user(request, db)
    m = _match_or_404(db, user, match_id)
    safe = re.sub(r"[^A-Za-z0-9_-]+", "_", m.title)[:60] or "match"
    return HTMLResponse(_full_report_html(db, m, offline=True),
                        headers={"Content-Disposition": f'attachment; filename="rapport_complet_{safe}.html"'})


@router.post("/analyser/match/{match_id}/enregistrer-rapport")
def match_report_save(match_id: int, request: Request, db: Session = Depends(get_db)):
    """R51 / R114 : la fenêtre du logiciel ne permet pas toujours de télécharger : le rapport complet (HTML autonome)
    et le codage du match (CSV) sont écrits directement dans le dossier Téléchargements de l'ordinateur."""
    user = local_user(request, db)
    m = _match_or_404(db, user, match_id)
    safe = re.sub(r"[^A-Za-z0-9_-]+", "_", m.title)[:60] or "match"
    dl = Path.home() / "Downloads"
    if not dl.exists():
        dl = Path.home()
    out = dl / f"rapport_complet_{safe}.html"
    out.write_text(_full_report_html(db, m, offline=True), encoding="utf-8")
    files = [str(out)]
    try:
        text, _rows = _coding_for_match(db, m)
        f = dl / f"codage_{safe}.csv"
        f.write_text(text, encoding="utf-8-sig")
        files.append(str(f))
    except Exception:  # noqa: BLE001
        pass
    return {"ok": True, "fichiers": files}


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
    w = csv.writer(buf, delimiter=";")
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


@router.get("/analyser/modele-ballon")
def ball_model_status():
    from tracking3d import ball_yolo
    p = ball_yolo.model_path()
    return {"present": p.exists(), "taille": p.stat().st_size if p.exists() else 0, "chemin": str(p),
            "source": ball_yolo.MODEL_URL}


@router.post("/analyser/modele-ballon")
def ball_model_download():
    """Télécharge le détecteur de ballon YOLO11n (ONNX, ~10,7 Mo) depuis Hugging Face, une seule fois."""
    import urllib.request
    from tracking3d import ball_yolo
    p = ball_yolo.model_path()
    if p.exists() and p.stat().st_size > 5_000_000:
        return {"ok": True, "deja_present": True, "taille": p.stat().st_size}
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".part")
    with urllib.request.urlopen(ball_yolo.MODEL_URL, timeout=120) as r, open(tmp, "wb") as f:
        n = 0
        while True:
            b = r.read(1 << 20)
            if not b:
                break
            n += len(b)
            if n > 40_000_000:
                raise HTTPException(status_code=502, detail="fichier inattendu (trop gros)")
            f.write(b)
    if n < 5_000_000:
        tmp.unlink(missing_ok=True)
        raise HTTPException(status_code=502, detail=f"fichier inattendu ({n} octets)")
    tmp.replace(p)
    return {"ok": True, "taille": n}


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
    from fastapi.responses import FileResponse
    user = local_user(request, db)
    m = _match_or_404(db, user, match_id)
    if name not in CHAIN_FILES:
        raise HTTPException(status_code=404)
    path = chain_dir(m) / name
    if not path.exists():
        raise HTTPException(status_code=404, detail="Pas encore produit.")
    return FileResponse(path, media_type=CHAIN_FILES[name],
                        filename=f"match_{m.id}_{name}" if name.endswith((".csv", ".html", ".json")) else None)


@router.post("/analyser/banc/{job_id}/{variante}")
def bench_start(job_id: int, variante: str, request: Request, debut: float = 0.0, fin: float = 240.0,
                remesure: int = 0, db: Session = Depends(get_db)):
    """Banc d'essai de la calibration sur un extrait réel (variante « actuelle » ou « monde »)."""
    from tracking3d.bench import run_variant
    user = local_user(request, db)
    job = db.get(Tracking3DJob, job_id)
    if job is None or job.owner_id != user.id or variante not in ("actuelle", "monde", "repare", "cles"):
        raise HTTPException(status_code=404, detail="Analyse ou variante inconnue.")
    from tracking3d_routes import _match_geometry, _sibling_center
    # « cles » : géométrie complète du match ; « monde »/« repare » : seulement le centre du trépied (le quart de
    # référence recale librement ses lignes de but sur les plots)
    hint = _match_geometry(db, job) if variante == "cles" else _sibling_center(db, job)
    started = run_variant(_dir(job), tracking._video_path(job), variante, float(debut), float(fin),
                          remeasure=bool(remesure), center_hint=hint)
    return {"lance": started}


@router.get("/analyser/banc/{job_id}")
def bench_state(job_id: int, request: Request, detail: int = 0, db: Session = Depends(get_db)):
    user = local_user(request, db)
    job = db.get(Tracking3DJob, job_id)
    if job is None or job.owner_id != user.id:
        raise HTTPException(status_code=404, detail="Analyse inconnue.")
    d = _dir(job) / "banc"
    out = {}
    for f in sorted(d.glob("*_etat.json")) if d.exists() else []:
        v = f.name[:-len("_etat.json")]
        item = {"etat": json.loads(f.read_text(encoding="utf-8"))}
        m = d / f"{v}_mesures.json"
        if m.exists():
            res = json.loads(m.read_text(encoding="utf-8"))
            if not detail:
                res.pop("detail", None)
            item["mesures"] = res
        out[v] = item
    return out


@router.get("/analyser/etat")
def local_state():
    """État du logiciel local (lecture des numéros, version) — pour vérifier l'installation."""
    from tracking3d.ocr import ocr_status
    ok, msg = ocr_status()
    return {"lecture_numeros": ok, "detail": msg, "controle_calibration": True}


@router.get("/analyser/match/{match_id}/donnees.json")
def match_report_json(match_id: int, request: Request, db: Session = Depends(get_db)):
    user = local_user(request, db)
    m = _match_or_404(db, user, match_id)
    return {"id": m.id, "title": m.title, **match_data(db, m)}


# R116 : dépôt des vidéos, liens et feuilles de match
from depot_routes import router as _depot_router  # noqa: E402

router.include_router(_depot_router)
