"""Operational match-analysis library and rapid long-video workflow."""
from __future__ import annotations

import json
import os
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Request, Depends, HTTPException, Form
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from db import get_db
from models import (
    User, Match, Event, AnalysisJob, MediaArtifact, VisionAnalysis, AutonomousAnalysis,
    AutonomousEventCandidate, MatchLibraryItem, LibraryPlayerMatchStat,
)
from services.match_statistics import build_match_statistics, reference_player_stat_payload
from services.tactical_engine import analyze_match_tactics
from services.ratings import calculate_player_rating
from services.scoreboard_ocr import ocr_available
from services.video import youtube_embed
from services.quarter_review import quarter_review as _quarter_review

BASE_DIR = Path(__file__).resolve().parent
UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", BASE_DIR / "uploads"))
EVIDENCE_DIR = Path(os.getenv("EVIDENCE_DIR", BASE_DIR / "evidence"))
TEMPLATES = Jinja2Templates(directory=BASE_DIR / "templates")
from services.rating_labels import install_rating_labels  # noqa: E402
install_rating_labels(TEMPLATES.env)  # libellés de confiance en français (P3-48)
router = APIRouter()


def _user(request: Request, db: Session):
    uid = request.session.get("user_id")
    user = db.get(User, uid) if uid else None
    if not user:
        raise HTTPException(status_code=401, detail="Connexion requise.")
    return user


def _json(value: str, fallback):
    try:
        return json.loads(value or "")
    except Exception:
        return fallback


def _latest(db: Session, model, match_id: int, date_field):
    return db.scalar(
        select(model)
        .where(model.match_id == match_id)
        .order_by(date_field.desc(), model.id.desc())
    )


@router.get("/match-analysis/{match_id}", response_class=HTMLResponse)
def match_analysis_workspace(match_id: int, request: Request, db: Session = Depends(get_db)):
    user = _user(request, db)
    match = db.get(Match, match_id)
    if not match or match.owner_id != user.id:
        raise HTTPException(404)
    latest_job = _latest(db, AnalysisJob, match.id, AnalysisJob.created_at)
    latest_vision = _latest(db, VisionAnalysis, match.id, VisionAnalysis.created_at)
    latest_auto = _latest(db, AutonomousAnalysis, match.id, AutonomousAnalysis.created_at)
    candidates = []
    auto_summary = {}
    auto_limitations = []
    periods = []
    if latest_auto:
        candidates = db.scalars(
            select(AutonomousEventCandidate)
            .where(AutonomousEventCandidate.analysis_id == latest_auto.id)
            .order_by(AutonomousEventCandidate.second)
        ).all()
        auto_summary = _json(latest_auto.summary_json, {})
        from services.limitation_labels import limitations_fr  # limites en français (P3-49)
        raw_limits = _json(latest_auto.limitations_json, [])
        auto_limitations = limitations_fr(raw_limits) if isinstance(raw_limits, list) else []
        periods = _json(latest_auto.periods_json, [])
        # P3-2527 : match en plusieurs liens YouTube capturés partie par partie : rapport agrégé (toutes les parties,
        # chronologie du match) au lieu de la dernière capture seule, comme la page résultat et le rapport coach.
        from services.reporting import report_auto_inputs
        proxy, merged = report_auto_inputs(db, match, latest_auto, candidates)
        if proxy is not latest_auto:
            candidates = merged
            auto_summary = _json(proxy.summary_json, auto_summary)
            try:
                from services.analysis_product import cached_snapshot
                agg = (cached_snapshot(db, match) or {}).get("automatic") or {}
                periods = [p for p in agg.get("periods") or [] if isinstance(p, dict)] or periods
                auto_limitations = [str(x) for x in agg.get("limitations") or []] or auto_limitations
            except Exception:
                pass

    statistics = build_match_statistics(match)
    player_evaluations = []
    for player in match.team.players:
        pevents = [e for e in match.events if e.player_id == player.id]
        rating, confidence, evidence = calculate_player_rating(pevents, role=player.primary_role)
        detail = evidence.get("__evaluation__", {})
        # calculate_player_rating renvoie 50.0 par compatibilité quand la note est
        # retenue faute d'actions vérifiées : ne jamais afficher ce 50 inventé.
        if not detail.get("rated") or detail.get("overall") is None:
            rating = None
        player_evaluations.append({
            "player": player, "rating": rating, "confidence": confidence,
            "detail": detail, "events": len(pevents),
        })
    player_evaluations.sort(key=lambda x: (x["rating"] is None, -(x["rating"] or 0), x["player"].name))

    return TEMPLATES.TemplateResponse(request, "match_analysis_workspace.html", {
        "request": request, "user": user, "app_name": "AquaMetric",
        "match": match, "statistics": statistics, "job": latest_job,
        "vision": latest_vision, "auto": latest_auto, "auto_summary": auto_summary,
        "auto_limitations": auto_limitations, "periods": periods, "candidates": candidates,
        "tactical_report": analyze_match_tactics(match), "player_evaluations": player_evaluations,
        "ocr_ready": ocr_available(),
        # P2-263 : un match codé ou importé (fichiers de stats) disait seulement « 0 événements enregistrés ».
        "coded_notice": _coded_notice(db, match),
    })


def _coded_notice(db, match):
    try:
        from services.coded_stats_notice import coded_stats_notice
        return coded_stats_notice(db, match)
    except Exception:
        return None


@router.post("/match-analysis/{match_id}/rapid-run")
def rapid_run(
    match_id: int,
    request: Request,
    background_tasks: BackgroundTasks,
    include_audio: str = Form(""),
    db: Session = Depends(get_db),
):
    user = _user(request, db)
    match = db.get(Match, match_id)
    if not match or match.owner_id != user.id:
        raise HTTPException(404)
    if match.video_source != "upload" or not match.video_path:
        raise HTTPException(
            400,
            detail="L'analyse rapide complète nécessite une vidéo détenue et téléversée. Les URL tierces restent des références horodatées.",
        )
    # P1-875 : même analyse que la page résultat, en file d'attente (avant : 48 lectures, dans la requête, qui remplaçaient
    # l'analyse complète du rapport).
    from analysis_product_routes import start_real_analysis
    audio = "1" if include_audio.lower() in {"1", "true", "on", "yes"} else ""
    return start_real_analysis(match_id, request, background_tasks, audio, db)
