import json
from pathlib import Path
from statistics import mean
from urllib.parse import quote_plus

from fastapi import APIRouter, Request, Depends, HTTPException, Query
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select, or_, func
from sqlalchemy.orm import Session

from db import get_db, SessionLocal
from models import (
    User, Match, Player, Event, AnalysisJob, VisionAnalysis, AutonomousAnalysis,
    MediaArtifact, ScoutingTeam, ScoutingPlayer, PlayerIntelligenceProfile,
    PlayerSourceRecord, PlayerMatchMetric, MatchLibraryItem, TransferSignal,
)
from intelligence_models import PlayerMatchEvaluation, CoachIntelligenceProfile
from services.ratings import calculate_player_rating
from services.tactical_engine import analyze_match_tactics
from services.video_moment import moment_url
from services.coach_data import seed_coaches
from services.advanced_metrics import shot_map_summary
from services.player_biography import player_biography_context
from services.elite_match_evidence import seed_elite_match_evidence
from services.granville_match_evidence import seed_granville_match_evidence
from services.public_match_ratings import public_profile_evaluations
from evidence_coverage_routes import router as evidence_coverage_router
from tactical_media_routes import router as tactical_media_router, enrich_sequence_cards, build_tactical_study_pack
from video_session_routes import router as video_session_router
from tracking3d_routes import router as tracking3d_router
from performance_routes import match_performance_api
from priority_analysis_routes import install_priority_analysis_routes
from url_analysis_routes import (
    create_url_analysis,
    start_url_analysis,
    add_url_analysis_event,
    url_analysis_result,
)

BASE_DIR = Path(__file__).resolve().parent
TEMPLATES = Jinja2Templates(directory=BASE_DIR / "templates")
from services.rating_labels import confidence_label_fr, install_rating_labels  # noqa: E402
from services.accords import nb  # noqa: E402
install_rating_labels(TEMPLATES.env)
router = APIRouter()


def _user(request: Request, db: Session):
    uid = request.session.get("user_id")
    user = db.get(User, uid) if uid else None
    if not user:
        raise HTTPException(status_code=401, detail="Connexion requise.")
    return user


def _render(request: Request, name: str, **kwargs):
    return TEMPLATES.TemplateResponse(request, name, {"request": request, **kwargs})


def _upsert_evaluation(db: Session, match: Match, player: Player, detail: dict):
    row = db.scalar(select(PlayerMatchEvaluation).where(
        PlayerMatchEvaluation.match_id == match.id,
        PlayerMatchEvaluation.player_id == player.id,
    ))
    if not row:
        row = PlayerMatchEvaluation(match_id=match.id, player_id=player.id)
        db.add(row)
    dims = detail["dimensions"]
    row.overall = detail["overall"]
    row.attack = dims.get("attack") if detail["rated"] else None
    row.defence = dims.get("defence") if detail["rated"] else None
    row.decision = dims.get("decision") if detail["rated"] else None
    row.tactics = dims.get("tactics") if detail["rated"] else None
    row.transition = dims.get("transition") if detail["rated"] else None
    row.discipline = dims.get("discipline") if detail["rated"] else None
    row.technique = dims.get("technique") if detail["rated"] else None
    row.impact = dims.get("impact") if detail["rated"] else None
    row.physical = None
    row.confidence_score = detail["confidence_score"]
    row.confidence_label = detail["confidence_label"]
    row.role_snapshot = player.primary_role or ""
    row.summary = detail["summary"]
    row.strengths_json = json.dumps(detail["strengths"], ensure_ascii=False)
    row.improvements_json = json.dumps(detail["improvements"], ensure_ascii=False)
    row.evidence_json = json.dumps({
        "events": detail["event_counts"],
        "phases": detail["phase_counts"],
        "physical_note": detail["physical_note"],
    }, ensure_ascii=False)
    row.engine_version = detail["engine_version"]
    return row


def _sequence_cards(match: Match, report: dict, artifacts: list[MediaArtifact]):
    cards = []
    for seq in report.get("sequences", []):
        closest = None
        if artifacts:
            candidates = sorted(artifacts, key=lambda a: abs(float(a.second or 0) - float(seq["start"])))
            if candidates and abs(float(candidates[0].second or 0) - float(seq["start"])) <= 10:
                closest = candidates[0]
        open_url = ""
        if closest:
            if closest.external_url:
                open_url = closest.external_url
            elif closest.file_path:
                open_url = f"/matches/{match.id}/evidence/{closest.id}"
        elif match.video_url:
            open_url = moment_url(match, seq["start"])
        cards.append({**seq, "artifact": closest, "open_url": open_url})
    return cards


@router.get("/matches/{match_id}/intelligence", response_class=HTMLResponse)
def match_intelligence_page(match_id: int, request: Request, db: Session = Depends(get_db)):
    user = _user(request, db)
    match = db.get(Match, match_id)
    if not match or match.owner_id != user.id:
        raise HTTPException(404)

    from services.coded_stats_notice import coded_stats_notice
    report = analyze_match_tactics(match)
    artifacts = sorted(match.media_artifacts, key=lambda a: float(a.second or 0))
    evaluations = []
    for player in match.team.players:
        events = [e for e in match.events if e.player_id == player.id]
        rating, confidence, evidence = calculate_player_rating(events, role=player.primary_role)
        detail = evidence["__evaluation__"]
        _upsert_evaluation(db, match, player, detail)
        profile = db.scalar(select(PlayerIntelligenceProfile).where(PlayerIntelligenceProfile.canonical_name == player.name))
        evaluations.append({"player": player, "detail": detail, "profile": profile})
    db.commit()

    ranked = [x for x in evaluations if x["detail"]["overall"] is not None]
    ranked.sort(key=lambda x: x["detail"]["overall"], reverse=True)
    top_performers = ranked[:3]
    sequence_cards = enrich_sequence_cards(match, report, artifacts)
    phase_focus = [p for p in report.get("phases", []) if p.get("sequences")]

    return _render(
        request, "match_intelligence.html", user=user, app_name="AquaMetric",
        match=match, report=report, evaluations=evaluations, top_performers=top_performers,
        sequences=sequence_cards, phase_focus=phase_focus, artifacts=artifacts,
        coded_notice=coded_stats_notice(db, match),
    )


@router.get("/intelligence/player")
def player_by_name(request: Request, name: str = Query(...), db: Session = Depends(get_db)):
    _user(request, db)
    canonical = name.strip()
    profile = db.scalar(
        select(PlayerIntelligenceProfile).where(
            func.lower(PlayerIntelligenceProfile.canonical_name) == canonical.lower()
        )
    )
    if not profile:
        return RedirectResponse(f"/player-intelligence?q={quote_plus(canonical)}", status_code=303)
    return RedirectResponse(f"/profiles/players/{profile.id}", status_code=303)


@router.get("/profiles/players/{profile_id}", response_class=HTMLResponse)
def unified_player_profile(profile_id: int, request: Request, db: Session = Depends(get_db)):
    user = _user(request, db)
    profile = db.get(PlayerIntelligenceProfile, profile_id)
    if not profile:
        raise HTTPException(404)
    sources = db.scalars(select(PlayerSourceRecord).where(PlayerSourceRecord.profile_id == profile.id).order_by(PlayerSourceRecord.observed_at.desc())).all()
    metrics = db.scalars(select(PlayerMatchMetric).where(PlayerMatchMetric.profile_id == profile.id).order_by(PlayerMatchMetric.library_match_id.desc().nullslast())).all()
    library_ids = sorted({m.library_match_id for m in metrics if m.library_match_id}, reverse=True)
    library_matches = {mid: db.get(MatchLibraryItem, mid) for mid in library_ids}

    local_players = db.scalars(select(Player).where(Player.name == profile.canonical_name)).all()
    local_ids = [p.id for p in local_players]
    evaluations = []
    if local_ids:
        evaluations = db.scalars(
            select(PlayerMatchEvaluation)
            .join(Match, PlayerMatchEvaluation.match_id == Match.id)
            .where(
                PlayerMatchEvaluation.player_id.in_(local_ids),
                Match.owner_id == user.id,
            )
            .order_by(PlayerMatchEvaluation.generated_at.desc())
        ).all()
    valid = [e for e in evaluations if e.overall is not None]
    aggregate = round(mean([e.overall for e in valid]), 1) if valid else None
    confidence = round(mean([e.confidence_score for e in valid]), 2) if valid else 0.0

    scout_rows = db.scalars(select(ScoutingPlayer).where(ScoutingPlayer.name == profile.canonical_name)).all()
    shot_map = shot_map_summary(db, profile.id)
    bio_context = player_biography_context(db, profile, scout_rows)
    public_evidence = public_profile_evaluations(db, profile, role=profile.role)
    return _render(
        request, "unified_player_profile.html", user=user, app_name="AquaMetric", profile=profile,
        sources=sources, metrics=metrics, library_matches=library_matches, evaluations=evaluations,
        aggregate=aggregate, aggregate_confidence=confidence, scout_rows=scout_rows, shot_map=shot_map,
        public_evidence=public_evidence,
        **bio_context,
    )


@router.get("/analysis-history", response_class=HTMLResponse)
def analysis_history_page(request: Request, db: Session = Depends(get_db)):
    user = _user(request, db)
    matches = db.scalars(
        select(Match).where(Match.owner_id == user.id).order_by(Match.created_at.desc(), Match.id.desc())
    ).all()
    rows = []
    total_runs = 0
    # P2-262 : un match codé ou importé depuis des fichiers de stats affichait « 0 événement codé » (seuls les événements
    # tagués dans l'appli étaient comptés) et aucun lien vers son rapport statistique.
    from main import _coded_counts, _coded_scores, _team_sheet_ids
    coded, boxes = _coded_counts(db, [m.id for m in matches])
    scores = _coded_scores(db, matches, coded, boxes)
    # P3-1196 : un match importé avec son seul tableau de totaux par équipe n'avait ni mention ni bouton « Statistiques ».
    sheets = _team_sheet_ids(db, [m.id for m in matches])
    for match in matches:
        jobs = db.scalars(select(AnalysisJob).where(AnalysisJob.match_id == match.id).order_by(AnalysisJob.created_at.desc())).all()
        visions = db.scalars(select(VisionAnalysis).where(VisionAnalysis.match_id == match.id).order_by(VisionAnalysis.created_at.desc())).all()
        autos = db.scalars(select(AutonomousAnalysis).where(AutonomousAnalysis.match_id == match.id).order_by(AutonomousAnalysis.created_at.desc())).all()
        events_count = db.scalar(select(func.count(Event.id)).where(Event.match_id == match.id)) or 0
        media_count = db.scalar(select(func.count(MediaArtifact.id)).where(MediaArtifact.match_id == match.id)) or 0
        runs = []
        for item in jobs:
            runs.append({"kind": "analysis", "id": item.id, "created_at": item.created_at, "status": item.status, "engine": item.stage, "detail": item.message})
        for item in visions:
            runs.append({"kind": "vision", "id": item.id, "created_at": item.created_at, "status": item.status, "engine": item.engine_version, "detail": f"{nb(item.sample_count, 'image analysée', 'images analysées')} · {confidence_label_fr(item.confidence).lower()}"})
        for item in autos:
            runs.append({"kind": "auto", "id": item.id, "created_at": item.created_at, "status": item.status, "engine": item.engine_version, "detail": "OCR / périodes / candidats d'événements (à vérifier)"})
        runs.sort(key=lambda r: r["created_at"], reverse=True)
        total_runs += len(runs)
        rows.append({"match": match, "runs": runs, "events_count": events_count, "media_count": media_count,
                     "coded_count": coded.get(match.id, 0), "box_players": boxes.get(match.id, 0),
                     "score": scores.get(match.id), "team_sheet": match.id in sheets})
    return _render(
        request, "analysis_history.html", user=user, app_name="AquaMetric",
        rows=rows, total_runs=total_runs,
    )


@router.get("/coaches", response_class=HTMLResponse)
def coaches_page(request: Request, db: Session = Depends(get_db)):
    user = _user(request, db)
    coaches = db.scalars(select(CoachIntelligenceProfile).order_by(CoachIntelligenceProfile.team_name, CoachIntelligenceProfile.canonical_name)).all()
    return _render(request, "coaches.html", user=user, app_name="AquaMetric", coaches=coaches)


@router.get("/coach-intelligence/{coach_id}", response_class=HTMLResponse)
def coach_profile_page(coach_id: int, request: Request, db: Session = Depends(get_db)):
    user = _user(request, db)
    coach = db.get(CoachIntelligenceProfile, coach_id)
    if not coach:
        raise HTTPException(404)
    dimensions = [
        ("Identité tactique", coach.tactical_score),
        ("Gestion du match", coach.game_management_score),
        ("Supériorités / infériorités", coach.special_teams_score),
        ("Développement des joueuses", coach.development_score),
    ]
    return _render(request, "coach_intelligence_detail.html", user=user, app_name="AquaMetric", coach=coach, dimensions=dimensions)


@router.get("/api/scouting/{team_id}/coaches")
def scouting_coaches(team_id: int, request: Request, db: Session = Depends(get_db)):
    _user(request, db)
    team = db.get(ScoutingTeam, team_id)
    if not team:
        raise HTTPException(404)
    rows = db.scalars(select(CoachIntelligenceProfile).where(CoachIntelligenceProfile.team_name == team.name).order_by(CoachIntelligenceProfile.season.desc())).all()
    return {
        "team": team.name,
        "coaches": [
            {
                "id": c.id, "name": c.canonical_name, "role": c.role, "season": c.season,
                "status": c.status, "source_tier": c.source_tier, "confidence": c.confidence_score,
                "profile_url": f"/coach-intelligence/{c.id}",
            }
            for c in rows
        ],
    }


@router.get("/api/scouting/{team_id}/transfers")
def scouting_transfers(team_id: int, request: Request, db: Session = Depends(get_db)):
    _user(request, db)
    team = db.get(ScoutingTeam, team_id)
    if not team:
        raise HTTPException(404)
    aliases = {team.name.strip()}
    if team.name == "Union St-Bruno Bordeaux": aliases.update({"USB Bordeaux", "Union Saint-Bruno Bordeaux"})
    if team.name == "Taverny Sports Nautiques 95": aliases.update({"Taverny SN95", "Taverny"})
    if team.name == "Cercle des Nageurs de Marseille": aliases.update({"CN Marseille", "CNM"})
    rows = db.scalars(select(TransferSignal).where(or_(TransferSignal.to_team.in_(aliases), TransferSignal.from_team.in_(aliases))).order_by(TransferSignal.published_date.desc())).all()
    return {
        "team": team.name,
        "movements": [
            {
                "player": t.player_name,
                "direction": "arrival" if t.to_team in aliases else "departure",
                "from": t.from_team or "—", "to": t.to_team or "—", "date": t.published_date,
                "status": t.signal_type, "source_tier": t.source_tier,
                "confidence": t.confidence_score,
                "profile_url": f"/intelligence/player?name={quote_plus(t.player_name)}",
            }
            for t in rows
        ],
    }


@router.get("/security-status")
def security_status():
    """Safe production diagnostic: boolean controls only, never keys/tokens/paths."""
    return {
        "security_headers": True,
        "api_docs_public": False,
        "csrf_origin_check": True,
        "auth_rate_limit": True,
    }


def install_extensions(app):
    db = SessionLocal()
    try:
        seed_elite_match_evidence(db)
        seed_granville_match_evidence(db)
        seed_coaches(db)
    finally:
        db.close()

    blocked_docs = {"/docs", "/redoc", "/openapi.json"}
    app.router.routes[:] = [route for route in app.router.routes if getattr(route, "path", None) not in blocked_docs]

    # These product endpoints must be direct app routes. They are installed here,
    # before main.py declares its historical compatibility endpoints.
    # Mode local : l'accueil devient « Analyser un match » (sans compte, fichier lu sur ce PC).
    from local_start_routes import local_mode, router as local_start_router
    if local_mode():
        app.include_router(local_start_router)

    install_priority_analysis_routes(app)

    app.include_router(router)
    app.include_router(evidence_coverage_router)
    app.include_router(tactical_media_router)
    app.include_router(video_session_router)
    app.include_router(tracking3d_router)

    # Defensive explicit registration: nested APIRouter additions made after an
    # include_router() call are not copied into the already-included router.
    def has_route(path: str, method: str) -> bool:
        return any(
            getattr(route, "path", None) == path
            and method in (getattr(route, "methods", set()) or set())
            for route in app.routes
        )

    performance_path = "/api/matches/{match_id}/performance"
    if not has_route(performance_path, "GET"):
        app.add_api_route(performance_path, match_performance_api, methods=["GET"], name="match_performance_api")

    tactical_study_path = "/matches/{match_id}/intelligence/study-pack"
    if not has_route(tactical_study_path, "POST"):
        app.add_api_route(tactical_study_path, build_tactical_study_pack, methods=["POST"], name="build_tactical_study_pack")

    # Keep the URL review/event endpoints that are not part of the result-first
    # product surface. Product create/start routes above make the legacy create/start
    # registrations skip automatically through has_route().
    url_registrations = [
        ("/analysis/url/create", create_url_analysis, "POST", None),
        ("/matches/{match_id}/url-analysis/start", start_url_analysis, "POST", None),
        ("/matches/{match_id}/url-analysis/events", add_url_analysis_event, "POST", None),
        ("/matches/{match_id}/url-analysis", url_analysis_result, "GET", HTMLResponse),
    ]
    for path, endpoint, method, response_class in url_registrations:
        if has_route(path, method):
            continue
        kwargs = {"methods": [method]}
        if response_class is not None:
            kwargs["response_class"] = response_class
        app.add_api_route(path, endpoint, **kwargs)

    existing = {getattr(route, "path", None) for route in app.routes}
    registrations = [
        ("/matches/{match_id}/intelligence", match_intelligence_page, HTMLResponse),
        ("/intelligence/player", player_by_name, None),
        ("/profiles/players/{profile_id}", unified_player_profile, HTMLResponse),
        ("/analysis-history", analysis_history_page, HTMLResponse),
        ("/coaches", coaches_page, HTMLResponse),
        ("/coach-intelligence/{coach_id}", coach_profile_page, HTMLResponse),
        ("/api/scouting/{team_id}/coaches", scouting_coaches, None),
        ("/api/scouting/{team_id}/transfers", scouting_transfers, None),
        ("/security-status", security_status, None),
    ]
    for path, endpoint, response_class in registrations:
        if path in existing:
            continue
        kwargs = {"methods": ["GET"]}
        if response_class is not None:
            kwargs["response_class"] = response_class
        app.add_api_route(path, endpoint, **kwargs)
        existing.add(path)