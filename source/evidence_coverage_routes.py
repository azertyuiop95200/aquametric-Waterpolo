from pathlib import Path

from fastapi import APIRouter, Request, Depends, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import Session

from db import get_db
from models import User, ScoutingTeam, OfficialFixture
from services.team_evidence_coverage import team_evidence_coverage, coverage_totals
from services.scouting_player_resources import scouting_player_resources, scouting_team_resource_summary
from analysis_product_routes import router as analysis_product_router
from analysis_match_routes import router as analysis_match_router
from analysis_library_routes_v2 import router as analysis_library_router

BASE_DIR = Path(__file__).resolve().parent
TEMPLATES = Jinja2Templates(directory=BASE_DIR / "templates")
from services.rating_labels import install_rating_labels  # noqa: E402
install_rating_labels(TEMPLATES.env)  # pct() et libellés français (P3-38)
router = APIRouter()


def _user(request: Request, db: Session):
    uid = request.session.get("user_id")
    user = db.get(User, uid) if uid else None
    if not user:
        raise HTTPException(status_code=401, detail="Connexion requise.")
    return user


@router.get("/evidence-coverage", response_class=HTMLResponse)
def evidence_coverage_page(request: Request, db: Session = Depends(get_db)):
    user = _user(request, db)
    rows = team_evidence_coverage(db)
    totals = coverage_totals(rows)
    return TEMPLATES.TemplateResponse(
        request,
        "evidence_coverage.html",
        {"request": request, "user": user, "app_name": "AquaMetric", "rows": rows, "totals": totals},
    )


@router.get("/api/evidence-coverage")
def evidence_coverage_api(request: Request, db: Session = Depends(get_db)):
    _user(request, db)
    rows = team_evidence_coverage(db)
    return {
        "totals": coverage_totals(rows),
        "teams": [
            {
                "id": r["team"].id,
                "name": r["team"].name,
                "team_type": r["team"].team_type,
                "country": r["team"].country,
                "competition": r["team"].competition,
                "season": r["team"].season_label,
                "age_group": r["team"].age_group,
                "roster_status": r["team"].roster_status,
                "state": r["state"],
                "coverage_score": r["coverage_score"],
                "roster_players": r["roster_players"],
                "evidence_players": r["evidence_players"],
                "performance_players": r["performance_players"],
                "documented_matches": r["documented_matches"],
                "performance_matches": r["performance_matches"],
                "lineup_only_matches": r["lineup_only_matches"],
                "missing_player_evidence": r["missing_player_evidence"],
                "evidence_seasons": r["evidence_seasons"],
            }
            for r in rows
        ],
    }


@router.get("/scouting/{team_id}", response_class=HTMLResponse)
def enriched_scouting_detail(team_id: int, request: Request, db: Session = Depends(get_db)):
    """Resource-rich Scouting dossier registered before main.py's legacy route."""
    user = _user(request, db)
    team = db.get(ScoutingTeam, team_id)
    if not team:
        raise HTTPException(404, detail="Équipe de scouting introuvable.")

    players = scouting_player_resources(db, team.id)
    resource_summary = scouting_team_resource_summary(players)
    fixtures = []
    if team.team_type == "club":
        team_token = team.name.split(" — ")[0]
        fixtures = db.scalars(
            select(OfficialFixture)
            .where(
                OfficialFixture.season == "2026-2027",
                OfficialFixture.competition == "Elite Féminine",
                (OfficialFixture.home_team.contains(team_token)) | (OfficialFixture.away_team.contains(team_token)),
            )
            .order_by(OfficialFixture.start_text)
        ).all()

    # P2-260 : la fiche de repérage d'une équipe ignorait les matchs que l'utilisateur a analysés contre elle.
    from sqlalchemy.orm import selectinload
    from models import Match
    from services.club_names import same_club
    team_token = team.name.split(" — ")[0]
    own = db.scalars(select(Match).where(Match.owner_id == user.id).options(selectinload(Match.team))
                     .order_by(Match.id.desc()).limit(200)).all()
    analysed = [m for m in own if same_club(m.opponent, team_token) or same_club(getattr(m.team, "name", ""), team_token)][:10]

    return TEMPLATES.TemplateResponse(
        request,
        "scouting_detail.html",
        {
            "request": request,
            "user": user,
            "app_name": "AquaMetric",
            "scout_team": team,
            "players": players,
            "resource_summary": resource_summary,
            "fixtures": fixtures,
            "analysed_matches": analysed,
        },
    )


# Route order is intentional. The real result-first analysis product must be
# installed before both the older operational library and main.py's historical
# placeholder routes. FastAPI resolves the first matching route.
router.include_router(analysis_product_router)
router.include_router(analysis_library_router)
router.include_router(analysis_match_router)
