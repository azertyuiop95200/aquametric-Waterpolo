"""Codage statistique d'un match et rapport statistique complet.

  GET  /matches/{id}/codage              page de codage vidéo (raccourcis, carte de tir)
  GET  /api/matches/{id}/codage          codage enregistré (JSON)
  POST /api/matches/{id}/codage          enregistrement (JSON {events, equipes, categorie, revision})
  GET  /matches/{id}/statistiques        rapport statistique HTML
  GET  /matches/{id}/statistiques.csv    export CSV du codage

Source des données du rapport : le codage s'il existe, sinon les événements vérifiés
déjà saisis dans l'appli (convertis, chronologie approximée et signalée).
"""
from __future__ import annotations

import csv
import io
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import Session

from analytics.app_bridge import COLS, app_events_to_rows, rows_to_csv, validate_payload
from analytics.cli import generate_report
from db import get_db
from match_stats_models import MatchStatCoding
from models import Match, User

router = APIRouter()
templates = Jinja2Templates(directory=Path(__file__).resolve().parent / "templates")
MAX_BODY = 2_000_000


def _owned_match(match_id: int, request: Request, db: Session) -> tuple[User, Match]:
    uid = request.session.get("user_id")
    user = db.get(User, uid) if uid else None
    if not user:
        raise HTTPException(status_code=401, detail="Login required")
    match = db.get(Match, match_id)
    if not match or match.owner_id != user.id:
        raise HTTPException(status_code=404)
    return user, match


def _coding(db: Session, match_id: int) -> MatchStatCoding | None:
    return db.scalar(select(MatchStatCoding).where(MatchStatCoding.match_id == match_id))


def _names(match: Match, coding: MatchStatCoding | None) -> tuple[str, str]:
    a = (coding.team_a if coding and coding.team_a else getattr(match.team, "name", "") or "Notre équipe")
    b = (coding.team_b if coding and coding.team_b else match.opponent or "Adversaire")
    return a, b


def _rows(csv_text: str) -> list[dict]:
    return [dict(r) for r in csv.DictReader(io.StringIO(csv_text or ""))]


@router.get("/matches/{match_id}/codage", response_class=HTMLResponse)
def coding_page(match_id: int, request: Request, db: Session = Depends(get_db)):
    _, match = _owned_match(match_id, request, db)
    coding = _coding(db, match.id)
    a, b = _names(match, coding)
    return templates.TemplateResponse(request, "match_coding.html", {
        "match": match, "team_a": a, "team_b": b,
        "events": _rows(coding.csv_text) if coding else [],
        "revision": coding.revision if coding else 0,
        "category": coding.category if coding else "femmes",
        "video_src": f"/matches/{match.id}/video" if match.video_path else "",
    })


@router.get("/api/matches/{match_id}/codage")
def coding_get(match_id: int, request: Request, db: Session = Depends(get_db)):
    _, match = _owned_match(match_id, request, db)
    coding = _coding(db, match.id)
    a, b = _names(match, coding)
    return {"events": _rows(coding.csv_text) if coding else [], "equipes": [a, b],
            "revision": coding.revision if coding else 0, "categorie": coding.category if coding else "femmes"}


@router.post("/api/matches/{match_id}/codage")
async def coding_save(match_id: int, request: Request, db: Session = Depends(get_db)):
    user, match = _owned_match(match_id, request, db)
    raw = await request.body()
    if len(raw) > MAX_BODY:
        raise HTTPException(413, detail="Codage trop volumineux.")
    try:
        import json
        payload = json.loads(raw or b"{}")
        text, parsed, errors, names = validate_payload(payload)
    except ValueError as exc:
        raise HTTPException(400, detail=str(exc))
    coding = _coding(db, match.id)
    rev = payload.get("revision")
    if coding and isinstance(rev, int) and rev != coding.revision:
        return JSONResponse({"detail": "Le codage a été modifié ailleurs : rechargez la page.", "revision": coding.revision}, status_code=409)
    if not coding:
        coding = MatchStatCoding(match_id=match.id, owner_id=user.id)
        db.add(coding)
    coding.csv_text = text
    coding.event_count = len(parsed)
    if names:
        coding.team_a = names[0]
        coding.team_b = names[1] if len(names) > 1 else coding.team_b
    cat = payload.get("categorie")
    if cat in ("femmes", "hommes"):
        coding.category = cat
    coding.revision = (coding.revision or 0) + 1
    coding.updated_at = datetime.now(timezone.utc)
    db.commit()
    return {"ok": True, "revision": coding.revision, "evenements": len(parsed), "erreurs": errors[:50]}


def _auto_events(db: Session, match: Match) -> list[dict]:
    """Observations retenues par le moteur d'actions vidéo, toutes parties vidéo confondues.
    Même règle que le tableau de bord en direct : un nouvel essai sur le même fichier remplace l'ancien,
    une analyse directe YouTube remplace une capture navigateur de la même vidéo.
    """
    try:
        from models import VideoActionAnalysis
        from services.video_action_report import action_report
    except Exception:
        return []
    runs = list(db.scalars(select(VideoActionAnalysis).where(VideoActionAnalysis.match_id == match.id)
                           .order_by(VideoActionAnalysis.id.desc())).all())
    unique = {}
    for run in runs:
        unique.setdefault(run.source_path or f"run:{run.id}", run)
    runs = sorted(unique.values(), key=lambda r: r.id)
    if any(r.source_kind == "youtube_direct" for r in runs):
        runs = [r for r in runs if r.source_kind != "browser_capture"] or runs
    rows = []
    for part, run in enumerate(runs, start=1):
        try:
            payload = action_report(db, match, run=run)
        except Exception:
            continue
        rows.extend(dict(e, video_part=part) for e in payload.get("events", []))
    return rows


@router.get("/matches/{match_id}/statistiques", response_class=HTMLResponse)
def stats_report(match_id: int, request: Request, source: str = "", db: Session = Depends(get_db)):
    _, match = _owned_match(match_id, request, db)
    coding = _coding(db, match.id)
    a, b = _names(match, coding)
    banner = None
    timeline = "match"
    auto = _auto_events(db, match) if source != "codage" else []
    if auto and (source == "auto" or not (coding and coding.event_count)):
        from analytics.auto_bridge import observations_to_rows
        rows, st = observations_to_rows(auto)
        text, category = rows_to_csv(rows), (coding.category if coding else "femmes")
        timeline = "match" if st.get("periodes_fiables") else "video"
        banner = (f"Statistiques produites automatiquement par l'analyse vidéo : {st.get('retenues', 0)} actions retenues "
                  f"(confiance ≥ 65 %), {st.get('equipe_inconnue', 0)} non attribuées à une équipe, "
                  f"{st.get('non_retenues', 0)} écartées, {st.get('doublons_retires', 0)} doublons retirés, "
                  f"{st.get('equipe_deduite', 0)} équipes déduites des règles du jeu (arrêt/tir, relance après but). "
                  + ("Chronologie selon le chrono lu. " if timeline == "match" else
                     "Chrono rarement lisible : chronologie en temps vidéo, dynamique par tranches de 10 min. ")
                  + "Position des tirs déduite de la zone déclarée. Corrigez ou complétez dans « Coder le match ».")
    elif coding and coding.event_count:
        text, category = coding.csv_text, coding.category
    else:
        from services.event_evidence import verified_events
        rows = app_events_to_rows(verified_events(match.events))
        text, category = rows_to_csv(rows), "femmes"
        banner = ("Ni analyse vidéo automatique ni codage pour ce match : rapport construit à partir des événements vérifiés "
                  "de l'appli (chronologie approximée par tranches de 8 min, sans position des tirs). "
                  "Ouvrez « Coder le match » pour un rapport complet.")
    html, errors = generate_report(text, team_names=(a, b), categorie=category,
                                   meta={"competition": match.competition or "", "date": match.match_date or ""},
                                   banner=banner, title=f"{a} – {b} · statistiques", timeline=timeline)
    nav = (f'<div style="font:14px system-ui;padding:10px 28px;display:flex;gap:16px;flex-wrap:wrap">'
           f'<a href="/matches/{match.id}">← Retour au match</a><a href="/matches/{match.id}/codage">Coder le match</a>'
           f'<a href="/matches/{match.id}/statistiques?source=auto">Source : analyse vidéo automatique</a>'
           f'<a href="/matches/{match.id}/statistiques?source=codage">Source : codage manuel</a>'
           f'<a href="/matches/{match.id}/statistiques.csv">Exporter le CSV</a></div>')
    return HTMLResponse(html.replace("<body>", "<body>" + nav, 1))


@router.get("/matches/{match_id}/statistiques.csv")
def stats_csv(match_id: int, request: Request, db: Session = Depends(get_db)):
    _, match = _owned_match(match_id, request, db)
    coding = _coding(db, match.id)
    text = coding.csv_text if coding else rows_to_csv([])
    return Response("﻿" + (text or ",".join(COLS) + "\n"), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="match_{match.id}_evenements.csv"'})
