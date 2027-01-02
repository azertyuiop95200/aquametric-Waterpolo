import os
import logging
import re
import uuid
import asyncio
import json
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlparse

from fastapi import BackgroundTasks, FastAPI, Request, Depends, Form, UploadFile, File, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import http_exception_handler, request_validation_exception_handler
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.sessions import SessionMiddleware
from starlette.middleware.gzip import GZipMiddleware
from sqlalchemy.orm import Session, selectinload
from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError

from db import Base, engine, get_db, SessionLocal, widen_postgres_strings
from models import (User, Club, Team, Player, Match, Event, AnalysisJob, MediaArtifact, EventContext,
                    OfficialDataSource, OfficialFixture, OfficialStanding, OfficialTeamStat, DataRefreshRun, VisionAnalysis, VisionSample, AutonomousAnalysis, AutonomousEventCandidate, TrainingSession, TeamSeasonSummary, MatchLibraryItem, LibraryPlayerMatchStat, ScoutingTeam, ScoutingPlayer, RosterUpdateRequest, SourceWatch, TransferSignal, MatchResearchTarget, PlayerIntelligenceProfile, PlayerSourceRecord, PlayerMatchMetric, FranceSquadMembership, PlayerShotObservation)
from auth import hash_password, verify_password
from services.ratings import calculate_player_rating
from services.video import youtube_embed, is_http_url, normalize_video_url
from services.event_labels import event_label, phase_label
from services.rating_labels import install_rating_labels
from services.limitation_labels import limitations_fr as _limitations_fr  # P3-49
from services.video_moment import moment_url
from services.safe_redirect import login_url_for, safe_next
from services.analysis_stub import baseline_analysis_message
from services.media import create_screenshot, create_clip, MediaGenerationError, ffmpeg_available
from services.waterpolo_knowledge import OFFICIAL_REFERENCES, TACTICAL_PHASES, ANALYSIS_DIMENSIONS
from services.research_knowledge import RESEARCH_REFERENCES, TACTICAL_LIBRARY
from services.tactical_engine import analyze_match_tactics
from services.official_data import seed_official_sources, refresh_due_sources, recurring_refresh_loop
from services.benchmark_matches import BENCHMARK_MATCHES
from services.vision_baseline import scan_local_video, VisionBaselineError
from services.scoreboard_ocr import ocr_available
from services.reporting import build_match_report
from services.club_data import ensure_granville_team, seed_library
from services.scouting_data import seed_scouting
from services.transfer_watch import seed_transfer_watch
from services.player_intelligence import seed_player_intelligence, profile_snapshot
from services.france_intelligence import seed_france_intelligence, france_dashboard
from services.advanced_metrics import METRIC_GROUPS, shot_map_summary
from services.tactical_chess import DEFENCE_PLAYBOOK, recommend_counter_plan
from services.simulation import simulate_matchup, SIM_TEAMS, absence_availability
from extensions import install_extensions
from security import install_security

BASE_DIR = Path(__file__).resolve().parent
UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", BASE_DIR / "uploads"))
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
EVIDENCE_DIR = Path(os.getenv("EVIDENCE_DIR", BASE_DIR / "evidence"))
EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
APP_NAME = os.getenv("APP_NAME", "AquaMetric")
MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "1024"))
MAX_UPLOAD_BYTES = MAX_UPLOAD_MB * 1024 * 1024
AUTO_REFRESH_OFFICIAL_DATA = os.getenv("AUTO_REFRESH_OFFICIAL_DATA", "0") == "1"
WEB_DEMO_MODE = os.getenv("WEB_DEMO_MODE", "0") == "1"
OFFICIAL_REFRESH_LOOP_MINUTES = int(os.getenv("OFFICIAL_REFRESH_LOOP_MINUTES", "30"))
ALLOWED_VIDEO_EXTENSIONS = {".mp4", ".webm", ".mov", ".m4v", ".ogv", ".ogg"}
EVENT_TYPES = (
    "goal", "assist", "key_pass", "action_created", "touch", "centre_touch", "duel_won", "duel_lost", "pass_complete", "shot_on_target", "shot_off_target", "shot_blocked",
    "block", "interception", "recovery", "save", "bad_pass", "turnover", "foul",
    "exclusion", "exclusion_earned", "exclusion_committed", "penalty_earned", "penalty_committed",
    "whistle", "power_play_start", "penalty_kill_start", "counterattack_start",
    "defensive_recovery_start", "fast_recovery", "late_recovery"
)
PHASE_TAGS = ("auto", "even_attack", "even_defence", "power_play", "penalty_kill", "counterattack", "defensive_recovery", "centre_play", "restart")
PERSPECTIVES = ("for", "against", "neutral")
EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")

@asynccontextmanager
async def lifespan(app: FastAPI):
    from services.media import tune_allocator
    tune_allocator()  # P1-833 : petit serveur (512 Mo) seulement
    from analysis_product_routes import UPLOAD_DIR as videos
    from services.analysis_resume import resume_in_background
    resume_in_background(videos)  # P1-849 : analyses coupées par l'arrêt du serveur
    from services.disk_cleanup import clean_loop
    tasks = [asyncio.create_task(clean_loop(videos))]  # P2-853, P2-854
    if AUTO_REFRESH_OFFICIAL_DATA:
        tasks.append(asyncio.create_task(recurring_refresh_loop(SessionLocal, OFFICIAL_REFRESH_LOOP_MINUTES)))
    try:
        yield
    finally:
        for task in tasks:
            task.cancel()

app = FastAPI(title=APP_NAME, lifespan=lifespan)
install_security(app)
# P3-64 : pages d'un match masculin accordées au masculin (ajouté AVANT GZip = exécuté sous la compression).
from services.match_wording_middleware import MatchWordingMiddleware
app.add_middleware(MatchWordingMiddleware)
app.add_middleware(GZipMiddleware, minimum_size=1000, compresslevel=5)
SESSION_SECRET = os.getenv("SECRET_KEY", "").strip()
if not SESSION_SECRET:
    if WEB_DEMO_MODE or os.getenv("COOKIE_SECURE", "0") == "1":
        raise RuntimeError("SECRET_KEY is required for secured web deployments")
    SESSION_SECRET = "dev-only-local-secret-change-me"
from services.session_database_identity import database_bound_session_secret
SESSION_SECRET = database_bound_session_secret(engine, SESSION_SECRET)
app.add_middleware(
    SessionMiddleware,
    secret_key=SESSION_SECRET,
    same_site="lax",
    https_only=os.getenv("COOKIE_SECURE", "0") == "1",
)
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "templates")
from services.rating_labels import media_kind_label, media_note_label, media_source_label, run_status_label  # noqa: E402
templates.env.globals.update(media_kind_label=media_kind_label, media_note_label=media_note_label, media_source_label=media_source_label,
                             run_status_label=run_status_label)  # P3-65
install_rating_labels(templates.env)

Base.metadata.create_all(engine)
widen_postgres_strings(engine)
install_extensions(app)


def seed():
    db = SessionLocal()
    try:
        exists = db.scalar(select(Club).where(Club.name == "Granville Water Polo", Club.country == "France"))
        if not exists:
            db.add(Club(
                name="Granville Water Polo",
                country="France",
                division="Elite Division 1",
                category="Women",
                is_demo=True,
            ))
            db.commit()
    finally:
        db.close()


seed()

_db_seed = SessionLocal()
try:
    seed_official_sources(_db_seed)
    seed_library(_db_seed)
    seed_scouting(_db_seed)
    seed_transfer_watch(_db_seed)
    seed_player_intelligence(_db_seed)
    seed_france_intelligence(_db_seed)
finally:
    _db_seed.close()

def current_user(request: Request, db: Session):
    uid = request.session.get("user_id")
    return db.get(User, uid) if uid else None


def require_user(request: Request, db: Session):
    user = current_user(request, db)
    if not user:
        raise HTTPException(status_code=401, detail="Connexion requise.")
    return user


def ctx(**kwargs):
    return {"app_name": APP_NAME, "web_demo_mode": WEB_DEMO_MODE, **kwargs}


def render(request: Request, template_name: str, status_code: int = 200, **kwargs):
    return templates.TemplateResponse(request, template_name, ctx(**kwargs), status_code=status_code)


def clean_text(value: str, max_len: int = 160) -> str:
    return (value or "").strip()[:max_len]


@app.exception_handler(401)
def login_required_handler(request: Request, exc: HTTPException):
    # Retour à la page demandée après connexion (chemin local seulement, P1-165).
    return RedirectResponse(login_url_for(request.url.path, request.url.query), status_code=303)


def _form_error_page(request: Request, status_code: int, detail, *, created=None):
    """P2-252 : un formulaire envoyé par le navigateur reçoit une page lisible, pas du JSON brut.

    P2-724 : ``created`` = {"title", "links": [(url, libellé), …]} quand l'envoi a DÉJÀ créé quelque chose (match +
    vidéo gardés, seuls les fichiers de stats refusés) : la page ne dit plus « Impossible de continuer » ni « renvoie
    le formulaire » (renvoyer créerait un second match et renverrait la vidéo) et mène à l'objet créé."""
    from services.html_errors import back_url, readable_detail
    with SessionLocal() as db:
        user = current_user(request, db)
        return render(request, "form_error.html", status_code=status_code, user=user,
                      code=status_code, message=readable_detail(detail, status_code), back=back_url(request),
                      is_post=request.method != "GET", created=created)


@app.exception_handler(StarletteHTTPException)
async def html_aware_http_exception_handler(request: Request, exc: StarletteHTTPException):
    from services.html_errors import wants_html_page
    from services.upload_guard import DISK_FULL_MESSAGE, is_disk_full
    if exc.status_code == 400 and is_disk_full(exc):  # P1-842 : FastAPI disait « error parsing the body »
        exc = StarletteHTTPException(status_code=507, detail=DISK_FULL_MESSAGE)
    if exc.status_code >= 400 and wants_html_page(request):
        return _form_error_page(request, exc.status_code, exc.detail)
    return await http_exception_handler(request, exc)


@app.exception_handler(OSError)
async def disk_full_handler(request: Request, exc: OSError):
    """P1-842 : disque plein pendant l'enregistrement d'un fichier = message clair ; autre erreur = 500 inchangée."""
    from services.upload_guard import DISK_FULL_MESSAGE, is_disk_full
    if not is_disk_full(exc):
        raise exc
    return await html_aware_http_exception_handler(request, StarletteHTTPException(status_code=507, detail=DISK_FULL_MESSAGE))


@app.exception_handler(RequestValidationError)
async def html_aware_validation_handler(request: Request, exc: RequestValidationError):
    from services.html_errors import wants_html_page
    if wants_html_page(request):
        return _form_error_page(request, 422, exc.errors())
    return await request_validation_exception_handler(request, exc)


@app.get("/", response_class=HTMLResponse)
def home(request: Request, db: Session = Depends(get_db)):
    return render(request, "index.html", user=current_user(request, db))

@app.get("/benchmarks", response_class=HTMLResponse)
def benchmarks_page(request: Request, db: Session = Depends(get_db)):
    return render(
        request,
        "benchmarks.html",
        user=current_user(request, db),
        benchmarks=BENCHMARK_MATCHES,
    )


@app.get("/knowledge", response_class=HTMLResponse)
def knowledge_page(request: Request, db: Session = Depends(get_db)):
    return render(
        request,
        "knowledge.html",
        user=current_user(request, db),
        references=sorted(OFFICIAL_REFERENCES, key=lambda item: (item["priority"], item["region"], item["name"])),
        tactical_phases=TACTICAL_PHASES,
        analysis_dimensions=ANALYSIS_DIMENSIONS,
        research_references=sorted(RESEARCH_REFERENCES, key=lambda item: (-item["year"], item["kind"], item["title"])),
        tactical_library=TACTICAL_LIBRARY,
    )


@app.get("/demo-login")
def demo_login(request: Request, db: Session = Depends(get_db)):
    """Create an isolated temporary demo workspace for this browser session.

    Intended for free/ephemeral web deployments. No password is required and
    the data is allowed to disappear when the free host restarts.
    """
    if not WEB_DEMO_MODE:
        raise HTTPException(status_code=404)
    current = current_user(request, db)
    if current:
        return RedirectResponse("/dashboard", status_code=303)
    token = uuid.uuid4().hex[:12]
    user = User(
        email=f"webdemo-{token}@aquametric.local",
        password_hash=hash_password(uuid.uuid4().hex),
        name="Web Demo",
        country="Demo",
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    ensure_granville_team(db, user.id)
    request.session.clear()
    request.session["user_id"] = user.id
    request.session["web_demo"] = True
    return RedirectResponse("/my-team", status_code=303)

@app.get("/register", response_class=HTMLResponse)
def register_page(request: Request):
    return render(request, "register.html")


@app.post("/register")
def register(request: Request, email: str = Form(...), password: str = Form(...), name: str = Form(""), db: Session = Depends(get_db)):
    email = email.strip().lower()
    if not EMAIL_RE.match(email):
        return render(request, "register.html", error="Saisis une adresse e-mail valide.", status_code=400)
    if len(password) < 8:
        return render(request, "register.html", error="Le mot de passe doit contenir au moins 8 caractères.", status_code=400)
    if db.scalar(select(User).where(User.email == email)):
        return render(request, "register.html", error="Cette adresse e-mail a déjà un compte : connecte-toi.", status_code=400)
    user = User(email=email, password_hash=hash_password(password), name=clean_text(name, 120))
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        # P1-354 : deux envois SIMULTANÉS (double clic) passaient tous deux la vérification ci-dessus pendant le
        # hachage du mot de passe → erreur 500 pour le second. Le navigateur affiche la réponse du dernier envoi :
        # même e-mail et même mot de passe = même personne, on la connecte au compte que l'autre envoi vient de créer.
        db.rollback()
        user = db.scalar(select(User).where(User.email == email))
        if user is None:
            raise
        if not verify_password(password, user.password_hash):
            return render(request, "register.html", error="Cette adresse e-mail a déjà un compte : connecte-toi.", status_code=400)
    else:
        db.refresh(user)
    request.session.clear()
    request.session["user_id"] = user.id
    return RedirectResponse("/dashboard", status_code=303)


@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    return render(request, "login.html", next_url=safe_next(request.query_params.get("next"), default=""))


@app.post("/login")
def login(request: Request, email: str = Form(...), password: str = Form(...), next: str = Form(""), db: Session = Depends(get_db)):
    next_url = safe_next(next or request.query_params.get("next"), default="")
    from services import login_throttle  # P1-841 : limite par compte, l'adresse IP pouvant être falsifiée
    wait = login_throttle.wait_seconds(email)
    if wait:
        minutes = (wait + 59) // 60
        return render(request, "login.html", next_url=next_url, status_code=429,
                      error=f"Trop de tentatives échouées pour ce compte : réessaie dans {minutes} minute{'s' if minutes > 1 else ''}.")
    user = db.scalar(select(User).where(User.email == email.strip().lower()))
    if not user or not verify_password(password, user.password_hash):
        login_throttle.record_failure(email)
        return render(request, "login.html", error="Adresse e-mail ou mot de passe incorrect.", next_url=next_url, status_code=400)
    login_throttle.clear(email)
    request.session.clear()
    request.session["user_id"] = user.id
    return RedirectResponse(next_url or "/dashboard", status_code=303)


@app.post("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/", status_code=303)


@app.get("/guest", response_class=HTMLResponse)
def guest(request: Request):
    return render(request, "guest.html", demo=None)


@app.post("/guest", response_class=HTMLResponse)
def guest_analyze(request: Request, video_url: str = Form("")):
    video_url = normalize_video_url(video_url)  # « youtu.be/… » sans https:// accepté comme à l'import (P2-56)
    if video_url and not is_http_url(video_url):
        return render(request, "guest.html", demo=None, error="Seuls les liens vidéo http/https sont acceptés.", status_code=400)
    embed = youtube_embed(video_url)
    demo = {
        "video_url": video_url,
        "embed": embed,
        "message": "Mode invité éphémère : aucune statistique sportive n’est inventée sans modèle d’IA ou codage vérifié.",
    }
    return render(request, "guest.html", demo=demo)


@app.get("/dashboard", response_class=HTMLResponse)
def dashboard(request: Request, db: Session = Depends(get_db)):
    user = require_user(request, db)
    teams = db.scalars(select(Team).where(Team.owner_id == user.id).order_by(Team.id.desc())).all()
    matches = db.scalars(select(Match).where(Match.owner_id == user.id).options(selectinload(Match.team)).order_by(Match.id.desc()).limit(8)).all()
    match_count = db.scalar(select(func.count(Match.id)).where(Match.owner_id == user.id))
    team_count = db.scalar(select(func.count(Team.id)).where(Team.owner_id == user.id))
    sources = db.scalars(select(OfficialDataSource).order_by(OfficialDataSource.id)).all()
    structured_records = sum(s.records_count for s in sources)
    coded, _boxes = _coded_counts(db, [m.id for m in matches])  # P2-229 : actions codées visibles dans « Reprendre »
    scores = _coded_scores(db, matches, coded, _boxes)  # P2-254 : score codé dans « Reprendre »
    return render(request, "dashboard.html", user=user, teams=teams, matches=matches, sources=sources, structured_records=structured_records, match_count=match_count, team_count=team_count, coded=coded, boxes=_boxes, scores=scores, sheets=_team_sheet_ids(db, [m.id for m in matches]))  # P3-80 : feuille de totaux


@app.get("/teams", response_class=HTMLResponse)
def teams_page(request: Request, db: Session = Depends(get_db)):
    user = require_user(request, db)
    teams = db.scalars(select(Team).where(Team.owner_id == user.id).order_by(Team.id.desc())).all()
    clubs = db.scalars(
        select(Club)
        .where(Club.owner_id.is_(None) | (Club.owner_id == user.id))
        .order_by(Club.country, Club.category, Club.name)
    ).all()
    return render(request, "teams.html", user=user, teams=teams, clubs=clubs)


@app.post("/clubs")
def create_club(
    request: Request,
    name: str = Form(...),
    country: str = Form(...),
    division: str = Form(""),
    category: str = Form("Women"),
    db: Session = Depends(get_db),
):
    user = require_user(request, db)
    name = clean_text(name)
    country = clean_text(country, 80)
    division = clean_text(division, 120)
    category = category if category in {"Women", "Men", "Mixed/Other"} else "Mixed/Other"
    if not name or not country:
        raise HTTPException(400, detail="Indiquer le nom du club et le pays.")
    existing = db.scalar(
        select(Club).where(
            Club.name == name,
            Club.country == country,
            Club.category == category,
            Club.owner_id.is_(None) | (Club.owner_id == user.id),
        )
    )
    if existing:
        return RedirectResponse(f"/teams?club_exists={existing.id}", status_code=303)
    db.add(Club(name=name, country=country, division=division, category=category, owner_id=user.id))
    db.commit()
    return RedirectResponse("/teams", status_code=303)


@app.post("/teams")
def create_team(request: Request, name: str = Form(...), club_id: int = Form(...), category: str = Form("Women"), db: Session = Depends(get_db)):
    user = require_user(request, db)
    from security import sql_id_in_range  # P1-584 : identifiant hors plage = club introuvable, pas une erreur 500
    club = db.get(Club, club_id) if sql_id_in_range(club_id) else None
    if not club or (club.owner_id is not None and club.owner_id != user.id):
        raise HTTPException(400, detail="Le club choisi n’existe pas ou n’est pas accessible.")
    name = clean_text(name)
    if not name:
        raise HTTPException(400, detail="Indiquer le nom de l’équipe.")
    category = category if category in {"Women", "Men", "Mixed/Other"} else "Mixed/Other"
    # P2-338 : un double envoi (ou un 2ᵉ clic) ne crée pas une 2ᵉ équipe identique (même club, nom, catégorie)
    # P3 (passage 232) : comparaison casefold en Python — lower() SQLite ne connaît que l'ASCII (« ÉQUIPE » ≠ « équipe »)
    existing = next((t for t in db.scalars(select(Team).where(Team.owner_id == user.id, Team.club_id == club_id,
                                                               Team.category == category)).all()
                     if (t.name or "").strip().casefold() == name.casefold()), None)
    if existing:
        return RedirectResponse(f"/teams/{existing.id}", status_code=303)
    db.add(Team(name=name, club_id=club_id, owner_id=user.id, category=category))
    db.commit()
    return RedirectResponse("/teams", status_code=303)


@app.get("/teams/{team_id}", response_class=HTMLResponse)
def team_detail(team_id: int, request: Request, db: Session = Depends(get_db)):
    user = require_user(request, db)
    team = db.get(Team, team_id)
    if not team or team.owner_id != user.id:
        raise HTTPException(404)
    try:  # P2-265 : joueuses lues dans les matchs codés / importés, absentes de l'effectif
        from services.player_coded_stats import team_coded_roster
        coded_roster = team_coded_roster(db, team, user.id)
    except Exception:
        coded_roster = None
    team_matches = db.scalars(select(Match).where(Match.owner_id == user.id, Match.team_id == team.id)
                              .order_by(Match.id.desc()).limit(30)).all()
    coded, boxes = _coded_counts(db, [m.id for m in team_matches])
    scores = _coded_scores(db, team_matches, coded, boxes)
    sheets = _team_sheet_ids(db, [m.id for m in team_matches])  # P2-510 : colonne « Statistiques »
    try:  # P2-270 : cumul des statistiques codées / importées de l'équipe
        from services.team_season_stats import team_season_stats
        season = team_season_stats(db, team, user.id, scores)
    except Exception:
        season = None
    try:  # P2-271 : cumul par joueuse de l'effectif (mêmes règles que la fiche joueuse)
        from services.player_coded_stats import team_roster_totals
        roster_totals = team_roster_totals(db, team, user.id) if team.players else None
    except Exception:
        roster_totals = None
    return render(request, "team_detail.html", user=user, team=team, coded_roster=coded_roster, season=season,
                  roster_totals=roster_totals,
                  team_matches=team_matches, coded=coded, boxes=boxes, scores=scores, sheets=sheets,
                  record=_team_record(team, team_matches, scores))


def _team_record(team, matches, scores):
    """P2-266 : bilan V / N / D et buts pour / contre de l'équipe d'après les scores codés ou importés.

    Seuls les matchs dont les deux scores sont connus (entiers) et dont l'équipe est reconnue d'un côté du codage
    comptent ; les autres sont dénombrés à part (« non comptés »), jamais supposés."""
    from services.club_names import team_side
    rec = {"played": 0, "won": 0, "drawn": 0, "lost": 0, "gf": 0, "ga": 0, "skipped": 0, "partial": 0, "one_team": 0, "doubt": 0}
    for m in matches:
        sc = scores.get(m.id)
        if not sc:
            continue
        if sc.get("missing_periods"):  # P2-267 : codage arrêté avant la fin -> score partiel, hors bilan
            rec["partial"] += 1
            continue
        if sc.get("silent_teams"):  # P1-318 : une équipe sans aucune action codée -> son « 0 » n'est pas mesuré
            rec["one_team"] += 1
            continue
        if sc.get("doubt"):  # P2-2431 : score de la feuille « à vérifier » (feuille incohérente, P2-2423) -> hors bilan, dit
            rec["doubt"] += 1
            continue
        a, b = str(sc.get("a") or ""), str(sc.get("b") or "")
        if not (a.isdigit() and b.isdigit()):  # « ? » = score d'une équipe inconnu (codage partiel)
            rec["skipped"] += 1
            continue
        a, b = int(a), int(b)
        # P1-461 : même règle que le cumul et les fiches joueuses (adversaire reconnu, homonymes du même club)
        side = team_side(sc.get("name_a"), sc.get("name_b"), team.name, getattr(m, "opponent", None))
        if side == "A":
            gf, ga = a, b
        elif side == "B":
            gf, ga = b, a
        else:
            rec["skipped"] += 1
            continue
        rec["played"] += 1
        rec["gf"] += gf
        rec["ga"] += ga
        rec["won" if gf > ga else "drawn" if gf == ga else "lost"] += 1
    return rec


@app.post("/teams/{team_id}/players")
def add_player(team_id: int, request: Request, name: str = Form(...), cap_number: str = Form(""), db: Session = Depends(get_db)):
    user = require_user(request, db)
    team = db.get(Team, team_id)
    if not team or team.owner_id != user.id:
        raise HTTPException(404)
    name = clean_text(name)
    if not name:
        raise HTTPException(400, detail="Indiquer le nom de la joueuse.")
    cap = None
    if cap_number.strip():
        if not cap_number.strip().isdigit():
            raise HTTPException(400, detail="Le numéro de bonnet doit être un nombre.")
        cap = int(cap_number)
        if cap < 0 or cap > 99:
            raise HTTPException(400, detail="Le numéro de bonnet doit être compris entre 0 et 99.")
    # P2-338 : même joueuse (nom + bonnet) déjà dans l'effectif → pas de doublon (ses statistiques seraient
    # partagées entre deux fiches)
    same = select(Player).where(Player.team_id == team.id,
                                Player.cap_number.is_(None) if cap is None else Player.cap_number == cap)
    # P2-473 : « DUPONT Marie » = « Marie Dupont » (ordre des mots, casse, accents ignorés)
    from services.player_coded_stats import _norm as _player_key
    if not any(_player_key(p.name) == _player_key(name) for p in db.scalars(same).all()):
        db.add(Player(team_id=team.id, name=name, cap_number=cap))
        db.commit()
    return RedirectResponse(f"/teams/{team_id}", status_code=303)


def _owned_team(team_id: int, request: Request, db: Session):
    user = require_user(request, db)
    team = db.get(Team, team_id)
    if not team or team.owner_id != user.id:
        raise HTTPException(404)
    return user, team


def _team_blockers(db: Session, team: Team) -> dict:
    """P2-342 : ce qui empêche de supprimer une équipe sans perdre de données (matchs, séances, saisons…, puis
    actions / évaluations attribuées à ses joueuses)."""
    from db import Base
    rows = 0
    for tbl in Base.metadata.tables.values():
        if tbl.name == "players":
            continue
        for fk in tbl.foreign_keys:
            if fk.column.table.name == "teams" and fk.column.name == "id":
                rows += db.scalar(select(func.count()).select_from(tbl).where(fk.parent == team.id)) or 0
    matches = db.scalar(select(func.count(Match.id)).where(Match.team_id == team.id)) or 0
    player_refs = sum(_player_references(db, p.id) for p in team.players)
    return {"matches": matches, "other": rows - matches, "player_refs": player_refs,
            "blocked": bool(rows or player_refs)}


@app.get("/teams/{team_id}/modifier", response_class=HTMLResponse)
def team_edit_page(team_id: int, request: Request, db: Session = Depends(get_db)):
    """P2-342 : corriger le nom d'une équipe, ou la supprimer si rien ne s'y rattache."""
    user, team = _owned_team(team_id, request, db)
    return render(request, "team_edit.html", user=user, team=team, blockers=_team_blockers(db, team))


@app.post("/teams/{team_id}/modifier")
def team_edit_save(team_id: int, request: Request, name: str = Form(""), db: Session = Depends(get_db)):
    """P2-342 : nom seulement — la catégorie fixe le bassin des matchs déjà analysés. Un nom déjà porté par une autre
    équipe du même club et de la même catégorie est refusé (deux équipes indiscernables)."""
    user, team = _owned_team(team_id, request, db)
    name = clean_text(name)
    if not name:
        raise HTTPException(400, detail="Indiquer le nom de l’équipe.")
    siblings = db.scalars(select(Team).where(Team.owner_id == user.id, Team.id != team.id,
                                             Team.club_id == team.club_id, Team.category == team.category)).all()
    if any((t.name or "").strip().casefold() == name.casefold() for t in siblings):  # SQLite lower() : ASCII seul
        raise HTTPException(409, detail="Une autre de vos équipes de ce club et de cette catégorie porte déjà ce nom.")
    team.name = name
    db.commit()
    return RedirectResponse(f"/teams/{team.id}?equipe_modifiee=1", status_code=303)


@app.post("/teams/{team_id}/supprimer")
def team_delete(team_id: int, request: Request, confirmation: str = Form(""), db: Session = Depends(get_db)):
    """P2-342 : supprime une équipe créée par erreur et son effectif. Refusé (409) tant qu'un match, une séance, une
    saison… s'y rattache ou que des actions sont attribuées à une de ses joueuses (supprimer d'abord les matchs)."""
    _user, team = _owned_team(team_id, request, db)
    if (confirmation or "").strip().lower() != "supprimer":
        raise HTTPException(400, detail="Confirmation manquante : l’équipe n’a pas été supprimée.")
    b = _team_blockers(db, team)
    if b["blocked"]:
        raise HTTPException(409, detail=f"L’équipe {team.name} est encore utilisée ({b['matches']} match(s), "
                                        f"{b['other']} autre(s) donnée(s), {b['player_refs']} action(s) de joueuses) : "
                                        "supprimez d’abord ses matchs.")
    for p in list(team.players):
        db.delete(p)
    db.delete(team)
    db.commit()
    return RedirectResponse("/teams?equipe_supprimee=1", status_code=303)


def _owned_player(player_id: int, request: Request, db: Session):
    user = require_user(request, db)
    player = db.get(Player, player_id)
    if not player or player.team is None or player.team.owner_id != user.id:
        raise HTTPException(404)
    return user, player


def _player_references(db: Session, player_id: int) -> int:
    """P2-341 : nombre de lignes (toutes tables) qui pointent sur cette joueuse (clé étrangère ``players.id``)."""
    from db import Base
    total = 0
    for tbl in Base.metadata.tables.values():
        for fk in tbl.foreign_keys:
            if fk.column.table.name == "players" and fk.column.name == "id":
                total += db.scalar(select(func.count()).select_from(tbl).where(fk.parent == player_id)) or 0
    return total


@app.get("/players/{player_id}/modifier", response_class=HTMLResponse)
def player_edit_page(player_id: int, request: Request, db: Session = Depends(get_db)):
    """P2-341 : corriger le nom ou le numéro de bonnet d'une joueuse, ou la retirer de l'effectif."""
    user, player = _owned_player(player_id, request, db)
    return render(request, "player_edit.html", user=user, player=player,
                  references=_player_references(db, player.id))


@app.post("/players/{player_id}/modifier")
def player_edit_save(player_id: int, request: Request, name: str = Form(""), cap_number: str = Form(""),
                     db: Session = Depends(get_db)):
    """P2-341 : le bonnet de l'effectif sert au rapprochement des statistiques codées / importées : une faute de
    bonnet attribuait les actions d'une autre joueuse. Un bonnet déjà porté par une autre joueuse de l'équipe est
    refusé (rapprochement ambigu)."""
    _user, player = _owned_player(player_id, request, db)
    name = clean_text(name)
    if not name:
        raise HTTPException(400, detail="Indiquer le nom de la joueuse.")
    cap = None
    raw = (cap_number or "").strip()
    if raw:
        if not raw.isdigit():
            raise HTTPException(400, detail="Le numéro de bonnet doit être un nombre.")
        cap = int(raw)
        if cap > 99:
            raise HTTPException(400, detail="Le numéro de bonnet doit être compris entre 0 et 99.")
        other = db.scalar(select(Player).where(Player.team_id == player.team_id, Player.id != player.id,
                                               Player.cap_number == cap))
        if other is not None:
            raise HTTPException(409, detail=f"Le bonnet n° {cap} est déjà celui de {other.name} dans cette équipe : "
                                            "changez d’abord son numéro (les statistiques sont rapprochées par le bonnet).")
    player.name = name
    player.cap_number = cap
    db.commit()
    return RedirectResponse(f"/teams/{player.team_id}?joueuse_modifiee=1", status_code=303)


@app.post("/players/{player_id}/supprimer")
def player_delete(player_id: int, request: Request, confirmation: str = Form(""), db: Session = Depends(get_db)):
    """P2-341 : retirer une joueuse ajoutée par erreur. Refusé (409) si des actions saisies ou des évaluations lui sont
    attribuées : les supprimer effacerait des statistiques (les statistiques codées / importées, rapprochées par le
    bonnet, ne dépendent pas de la fiche et restent dans les matchs)."""
    _user, player = _owned_player(player_id, request, db)
    if (confirmation or "").strip().lower() != "supprimer":
        raise HTTPException(400, detail="Confirmation manquante : la joueuse n’a pas été retirée.")
    refs = _player_references(db, player.id)
    if refs:
        raise HTTPException(409, detail=f"{refs} action(s) ou évaluation(s) sont attribuées à {player.name} : "
                                        "elle reste dans l’effectif (corrigez plutôt son nom ou son bonnet).")
    team_id = player.team_id
    db.delete(player)
    db.commit()
    return RedirectResponse(f"/teams/{team_id}?joueuse_retiree=1", status_code=303)


@app.get("/players", response_class=HTMLResponse)
def players_page(request: Request, db: Session = Depends(get_db)):
    user = require_user(request, db)
    teams = db.scalars(select(Team).where(Team.owner_id == user.id).order_by(Team.name)).all()
    players = [player for team in teams for player in team.players]
    return render(request, "players.html", user=user, players=players)


@app.get("/players/{player_id}", response_class=HTMLResponse)
def player_detail(player_id: int, request: Request, db: Session = Depends(get_db)):
    user = require_user(request, db)
    player = db.get(Player, player_id)
    if not player or player.team.owner_id != user.id:
        raise HTTPException(404)
    events = db.scalars(
        select(Event)
        .join(Match, Event.match_id == Match.id)
        .where(Event.player_id == player.id, Match.owner_id == user.id)
        .order_by(Event.id.desc())
    ).all()
    rating, confidence, evidence = calculate_player_rating(events, role=player.primary_role)
    from services.measurement_report import player_statistics, LABELS
    from services.video_action_report import automatic_player_history, AUTO_LABELS
    return render(request, "player_detail.html", user=user, player=player, events=events, rating=rating, confidence=confidence, evidence=evidence,
                  player_statistics=player_statistics(events), measurement_labels=LABELS,
                  automatic_player_history=automatic_player_history(db, player, user.id), automatic_labels=AUTO_LABELS,
                  coded_history=_player_coded_history(db, player, user.id))


def _player_coded_history(db, player, owner_id):
    """P2-264 : statistiques codées / importées de la joueuse, match par match (fiche joueuse)."""
    try:
        from services.player_coded_stats import player_coded_history
        return player_coded_history(db, player, owner_id)
    except Exception:
        return None


@app.get("/matches", response_class=HTMLResponse)
def matches_page(request: Request, db: Session = Depends(get_db)):
    user = require_user(request, db)
    matches = db.scalars(select(Match).where(Match.owner_id == user.id).order_by(Match.id.desc())).all()
    # P2-227 : la liste disait seulement « Sans vidéo » pour un match créé depuis des fichiers de stats (codage invisible).
    coded, boxes = _coded_counts(db, [m.id for m in matches])
    scores = _coded_scores(db, matches, coded, boxes)
    # P2-289 : deux équipes du même nom (ex. « Club A » femmes et hommes, P1-334) : la catégorie est écrite à côté du
    # nom, sinon les deux lignes de la liste sont indiscernables.
    by_name = {}
    for m in matches:
        if m.team is not None:
            by_name.setdefault((m.team.name or "").strip().casefold(), set()).add(m.team.id)
    homonyms = {name for name, ids in by_name.items() if len(ids) > 1}
    return render(request, "matches.html", user=user, matches=matches, coded=coded, boxes=boxes, scores=scores,
                  homonyms=homonyms, sheets=_team_sheet_ids(db, [m.id for m in matches]),
                  video_part_counts=_video_part_counts(db, matches))


def _video_part_counts(db, matches):
    """P3-1195 : {match_id: nombre de parties} des matchs dont la vidéo vient de plusieurs fichiers importés ou de
    plusieurs liens YouTube (colonne « Vidéo » de « Vos matchs » : avant, « YouTube » / « Fichier importé » sans le dire)."""
    counts = {}
    ids = [m.id for m in matches if not m.video_path and m.video_source in ("youtube", "url")]
    if ids:
        try:
            from match_stats_models import MatchYoutubeParts
            from services.youtube_parts import loads
            for row in db.scalars(select(MatchYoutubeParts).where(MatchYoutubeParts.match_id.in_(ids))):
                n = len(loads(row.parts_json) or [])
                if n >= 2:
                    counts[row.match_id] = n
        except Exception:
            pass
    for m in matches:
        if m.video_source == "upload" and m.video_path:
            try:
                from analysis_result_clean_v2 import _video_parts
                n = len(_video_parts(m))
            except Exception:
                n = 0
            if n >= 2:
                counts[m.id] = n
    return counts


def _team_sheet_ids(db, ids):
    """P2-512 : ids des matchs ayant un tableau de totaux par équipe importé (colonne « Statistiques » des listes)."""
    if not ids:
        return set()
    try:
        from match_stats_models import MatchTeamSheet
        return set(db.scalars(select(MatchTeamSheet.match_id).where(MatchTeamSheet.match_id.in_(list(ids)))))
    except Exception:
        return set()


def _coded_scores(db, matches, coded, boxes):
    """P2-254 : {match_id: score codé} pour les listes de matchs (« Vos matchs », « Reprendre une analyse »).

    Sans lui, la liste ne donnait jamais le résultat d'un match codé ou importé depuis des fichiers de stats. Même source
    et mêmes règles que le bandeau du rapport (``coded_stats_notice`` : buts codés, inconnu = « ? », jamais 0) ; rien
    pour un match sans codage ni feuille de totaux, ni quand les deux scores sont inconnus. ``same_order`` : les équipes
    du codage sont celles des colonnes Équipe / Adversaire (sinon les noms sont écrits avec le score).
    """
    from services.coded_stats_notice import coded_stats_notice
    out = {}
    sheets = _team_sheet_ids(db, [m.id for m in matches])  # P2-508 : tableau de totaux par équipe importé seul
    for m in matches:
        if not ((coded or {}).get(m.id) or (boxes or {}).get(m.id) or m.id in sheets):
            continue
        try:
            notice = coded_stats_notice(db, m)
        except Exception:
            notice = None
        if not notice or (notice["score_a"] == "?" and notice["score_b"] == "?") or notice.get("partial_scope"):
            continue  # P2-2391 : feuille d'une partie du match seulement : pas de score du match dans les listes
        team_name = (getattr(m.team, "name", "") or "").strip().casefold()
        same = (notice["name_a"].strip().casefold() == team_name
                and notice["name_b"].strip().casefold() == (m.opponent or "").strip().casefold())
        out[m.id] = {"a": notice["score_a"], "b": notice["score_b"], "name_a": notice["name_a"],
                     "name_b": notice["name_b"], "same_order": same,
                     "missing_periods": notice.get("missing_periods") or [],
                     "silent_teams": notice.get("silent_teams") or [],
                     "doubt": bool(notice.get("score_doubt")),  # P2-2423
                     # P3-1633 : d'où vient le score (codage, feuille par joueuse, tableau d'équipes) : les listes
                     # disaient « buts codés » / « buts de la feuille » pour le score d'un tableau d'équipes importé seul.
                     "source": ("tableau" if notice.get("team_sheet_only") else "feuille" if notice.get("box_only")
                                else "codage")}
    return out


class CodedCount(int):
    """P2-1188 : nombre d'actions codées HORS séance de tirs au but, avec les tirs au but à part (``shootout``).
    Vrai dès qu'un codage existe (match codé avec sa seule séance : le lien Statistiques reste) ; ``label`` = texte affiché."""

    def __new__(cls, actions, shootout=0):
        obj = super().__new__(cls, actions)
        obj.shootout = int(shootout or 0)
        return obj

    def __bool__(self):
        return int(self) > 0 or self.shootout > 0

    @property
    def label(self):
        parts = []
        if int(self) or not self.shootout:
            parts.append(f"{int(self)} {'action codée' if int(self) < 2 else 'actions codées'}")
        if self.shootout:
            parts.append(f"{self.shootout} {'tir au but' if self.shootout < 2 else 'tirs au but'}")
        return " + ".join(parts)


def _csv_shootout_rows(text):
    """Lignes du CSV normalisé du codage dont la situation est la séance de tirs au but."""
    import csv
    import io
    try:
        return sum(1 for row in csv.DictReader(io.StringIO(text or ""))
                   if (row.get("situation") or "").strip() == "tirs_au_but")
    except Exception:
        return 0


def _coded_counts(db, ids):
    """P2-227 : {match_id: actions codées}, {match_id: joueuses de la feuille de totaux} en deux requêtes groupées."""
    if not ids:
        return {}, {}
    try:
        from match_stats_models import MatchBoxScore, MatchStatCoding
        coded = {mid: CodedCount(int(n or 0)) for mid, n in db.execute(
            select(MatchStatCoding.match_id, MatchStatCoding.event_count).where(MatchStatCoding.match_id.in_(ids)))}
        # P2-1188 : la séance de tirs au but n'est pas une action du match (même règle que le bandeau P2-1187) — seul le CSV
        # des codages qui en contiennent une est relu.
        for mid, text in db.execute(select(MatchStatCoding.match_id, MatchStatCoding.csv_text).where(
                MatchStatCoding.match_id.in_(ids), MatchStatCoding.csv_text.like("%tirs_au_but%"))):
            shootout = _csv_shootout_rows(text)
            if shootout:
                coded[mid] = CodedCount(max(coded.get(mid, 0) - shootout, 0), shootout)
        boxes = {mid: int(n or 0) for mid, n in db.execute(
            select(MatchBoxScore.match_id, MatchBoxScore.player_count).where(MatchBoxScore.match_id.in_(ids)))}
    except Exception:
        return {}, {}
    return coded, boxes


@app.get("/matches/{match_id}/video")
def match_video(match_id: int, request: Request, db: Session = Depends(get_db)):
    user = require_user(request, db)
    match = db.get(Match, match_id)
    if not match or match.owner_id != user.id or not match.video_path:
        raise HTTPException(404)
    path = UPLOAD_DIR / Path(match.video_path).name
    if not path.exists():
        raise HTTPException(404)
    return FileResponse(path)


@app.get("/matches/{match_id}", response_class=HTMLResponse)
def match_detail(match_id: int, request: Request, db: Session = Depends(get_db)):
    user = require_user(request, db)
    match = db.get(Match, match_id)
    if not match or match.owner_id != user.id:
        raise HTTPException(404)
    players = match.team.players
    ratings = []
    for p in players:
        pevents = [e for e in match.events if e.player_id == p.id]
        rating, conf, evidence = calculate_player_rating(pevents, role=p.primary_role)
        ratings.append((p, rating, conf, evidence))
    job = db.scalar(select(AnalysisJob).where(AnalysisJob.match_id == match.id).order_by(AnalysisJob.id.desc()))
    return render(
        request,
        "match_detail.html",
        user=user,
        match=match,
        players=players,
        ratings=ratings,
        embed=youtube_embed(match.video_url),
        job=job,
        event_types=EVENT_TYPES,
        event_label=event_label,
        phase_label=phase_label,
        media_artifacts=sorted(match.media_artifacts, key=lambda a: a.created_at, reverse=True),
        ffmpeg_ready=ffmpeg_available(),
        tactical_report=analyze_match_tactics(match),
        phase_tags=PHASE_TAGS,
        perspectives=PERSPECTIVES,
        latest_vision=db.scalar(select(VisionAnalysis).where(VisionAnalysis.match_id == match.id).order_by(VisionAnalysis.id.desc())),
        youtube_parts=_match_youtube_parts(db, match),
        video_parts=_match_file_parts(match),
        coded_notice=_coded_notice(db, match),
    )


def _match_file_parts(match: Match) -> list[dict]:
    """P2-250 : fichiers d'origine d'une vidéo importée en plusieurs parties (les liens « ▶ » des rapports arrivent
    ici avec ``#t=`` = instant de la vidéo assemblée) ; [] pour un seul fichier. Jamais bloquant."""
    try:
        from analysis_result_clean_v2 import _video_parts
        parts = _video_parts(match)
        return parts if len(parts) >= 2 else []
    except Exception:  # noqa: BLE001
        return []


def _coded_notice(db: Session, match: Match):
    from services.coded_stats_notice import coded_stats_notice
    return coded_stats_notice(db, match)


def _match_youtube_parts(db: Session, match: Match) -> list[dict]:
    """Parties YouTube d'un match en plusieurs liens (liste vide sinon ou si le module est indisponible)."""
    try:
        from analysis_result_clean_v2 import _youtube_parts
    except ImportError:
        return []
    return _youtube_parts(db, match)


@app.get("/matches/{match_id}/vision", response_class=HTMLResponse)
def match_vision(match_id: int, request: Request, db: Session = Depends(get_db)):
    user = require_user(request, db)
    match = db.get(Match, match_id)
    if not match or match.owner_id != user.id:
        raise HTTPException(404)
    analysis = db.scalar(select(VisionAnalysis).where(VisionAnalysis.match_id == match.id).order_by(VisionAnalysis.id.desc()))
    samples = []
    active_windows = []
    interesting_moments = []
    scoreboard_candidates = []
    limitations = []
    if analysis:
        samples = db.scalars(select(VisionSample).where(VisionSample.analysis_id == analysis.id).order_by(VisionSample.second)).all()
        try: active_windows = json.loads(analysis.active_windows_json or "[]")
        except Exception: active_windows = []
        try: interesting_moments = json.loads(analysis.interesting_moments_json or "[]")
        except Exception: interesting_moments = []
        try: scoreboard_candidates = json.loads(analysis.scoreboard_candidates_json or "[]")
        except Exception: scoreboard_candidates = []
        if not isinstance(scoreboard_candidates, list):
            scoreboard_candidates = []
        scoreboard_candidates = [c for c in scoreboard_candidates if isinstance(c, dict)
                                 and all(isinstance(c.get(k), (int, float)) for k in ("x", "y", "score"))]
        try: limitations = json.loads(analysis.limitations_json or "[]")
        except Exception: limitations = []
    return render(request, "vision.html", user=user, match=match, analysis=analysis, samples=samples,
                  active_windows=active_windows, interesting_moments=interesting_moments,
                  scoreboard_candidates=scoreboard_candidates, limitations=limitations)


@app.post("/matches/{match_id}/vision/scan")
def run_vision_scan(match_id: int, request: Request, db: Session = Depends(get_db)):
    user = require_user(request, db)
    match = db.get(Match, match_id)
    if not match or match.owner_id != user.id:
        raise HTTPException(404)
    if match.video_source != "upload" or not match.video_path:
        # Third-party videos remain timestamp/reference-only. We intentionally do not download them.
        job = AnalysisJob(match_id=match.id, stage="visual_baseline", progress=0, status="local_video_required",
                          message="The baseline vision scan requires an owned/uploaded local video. Third-party URLs remain bookmark-only until a provider-authorized analysis path is connected.")
        db.add(job); db.commit()
        return RedirectResponse(f"/matches/{match_id}/vision", status_code=303)
    source_path = UPLOAD_DIR / Path(match.video_path).name
    if not source_path.exists():
        raise HTTPException(404, detail="Fichier vidéo importé absent : importer à nouveau la vidéo.")
    try:
        result = scan_local_video(source_path, EVIDENCE_DIR)
    except VisionBaselineError as exc:
        raise HTTPException(422, detail=str(exc))
    analysis = VisionAnalysis(
        match_id=match.id, status="complete", engine_version="visual-baseline-v1", source_kind="upload",
        duration_seconds=result.duration_seconds, fps=result.fps, width=result.width, height=result.height,
        sample_interval_seconds=result.sample_interval_seconds, sample_count=len(result.samples),
        video_type=result.video_type, confidence=result.video_type_confidence,
        avg_pool_ratio=result.avg_pool_ratio, avg_motion_score=result.avg_motion_score,
        scene_cut_rate=result.scene_cut_rate, active_seconds_estimate=result.active_seconds_estimate,
        active_windows_json=json.dumps(result.active_windows),
        interesting_moments_json=json.dumps(result.interesting_moments),
        scoreboard_candidates_json=json.dumps([c.__dict__ for c in result.scoreboard_candidates]),
        contact_sheet_file=result.contact_sheet_file, limitations_json=json.dumps(result.limitations),
    )
    db.add(analysis); db.flush()
    for sample in result.samples:
        db.add(VisionSample(analysis_id=analysis.id, second=sample.second, pool_ratio=sample.pool_ratio,
                            motion_score=sample.motion_score, scene_change=sample.scene_change,
                            active_score=sample.active_score, action_score=sample.action_score))
    job = AnalysisJob(match_id=match.id, stage="visual_baseline", progress=100, status="baseline_complete",
                      message=f"Visual baseline completed on {len(result.samples)} sampled frames. This is pre-analysis, not event recognition.")
    match.status = "baseline_scanned"
    db.add(job); db.commit()
    return RedirectResponse(f"/matches/{match_id}/vision", status_code=303)


@app.get("/matches/{match_id}/vision/contact-sheet")
def vision_contact_sheet(match_id: int, request: Request, db: Session = Depends(get_db)):
    user = require_user(request, db)
    match = db.get(Match, match_id)
    if not match or match.owner_id != user.id:
        raise HTTPException(404)
    analysis = db.scalar(select(VisionAnalysis).where(VisionAnalysis.match_id == match.id).order_by(VisionAnalysis.id.desc()))
    if not analysis or not analysis.contact_sheet_file:
        raise HTTPException(404)
    path = EVIDENCE_DIR / Path(analysis.contact_sheet_file).name
    if not path.exists():
        raise HTTPException(404)
    return FileResponse(path, media_type="image/jpeg")


@app.post("/matches/{match_id}/vision/review-pack")
def vision_review_pack(match_id: int, request: Request, db: Session = Depends(get_db)):
    user = require_user(request, db)
    match = db.get(Match, match_id)
    if not match or match.owner_id != user.id:
        raise HTTPException(404)
    if match.video_source != "upload" or not match.video_path:
        raise HTTPException(400, detail="Les images et extraits ne peuvent être produits que depuis une vidéo importée (fichier).")
    analysis = db.scalar(select(VisionAnalysis).where(VisionAnalysis.match_id == match.id).order_by(VisionAnalysis.id.desc()))
    if not analysis:
        raise HTTPException(400, detail="Lancer d’abord l’analyse visuelle de base.")
    try: moments = json.loads(analysis.interesting_moments_json or "[]")
    except Exception: moments = []
    source_path = UPLOAD_DIR / Path(match.video_path).name
    created = 0
    for item in moments[:8]:
        second = float(item.get("second", 0))
        if any(a.source == "vision_baseline_candidate" and abs(a.second - second) < 0.5 for a in match.media_artifacts):
            continue
        try:
            generated = create_clip(source_path, EVIDENCE_DIR, second, before=3, after=4)
        except MediaGenerationError:
            continue
        artifact = MediaArtifact(match_id=match.id, artifact_type="clip", analysis_type="action",
            title="Visual review candidate", note="Automatically selected for review from visual activity only. Not classified as a water-polo event.",
            second=second, start_second=generated.start_second, end_second=generated.end_second,
            file_path=generated.filename, mime_type=generated.mime_type, is_downloadable=False, source="vision_baseline_candidate")
        db.add(artifact); created += 1
    db.commit()
    return RedirectResponse(f"/matches/{match_id}/vision", status_code=303)


@app.post("/matches/{match_id}/evidence")
def create_evidence(
    match_id: int,
    request: Request,
    artifact_type: str = Form(...),
    analysis_type: str = Form("action"),
    second: float = Form(0),
    event_id: str = Form(""),
    title: str = Form("Study moment"),
    note: str = Form(""),
    before: float = Form(4),
    after: float = Form(6),
    downloadable: str = Form(""),
    db: Session = Depends(get_db),
):
    user = require_user(request, db)
    match = db.get(Match, match_id)
    if not match or match.owner_id != user.id:
        raise HTTPException(404)
    if artifact_type not in {"screenshot", "clip", "bookmark"}:
        raise HTTPException(400, detail="Type de preuve non pris en charge.")
    if analysis_type not in {"action", "tactic", "technique", "referee", "transition"}:
        raise HTTPException(400, detail="Catégorie d’analyse non prise en charge.")
    if second < 0 or second > 12 * 60 * 60:
        raise HTTPException(400, detail="Instant de la preuve hors de la durée acceptée.")
    linked_event = None
    if event_id:
        if not event_id.isdigit():
            raise HTTPException(400, detail="Action liée invalide.")
        linked_event = db.get(Event, int(event_id))
        if not linked_event or linked_event.match_id != match.id:
            raise HTTPException(400, detail="L'événement lié n'appartient pas à ce match.")

    artifact = MediaArtifact(
        match_id=match.id,
        event_id=linked_event.id if linked_event else None,
        artifact_type=artifact_type,
        analysis_type=analysis_type,
        title=clean_text(title, 180) or "Study moment",
        note=clean_text(note, 1000),
        second=second,
        start_second=second,
        end_second=second,
        is_downloadable=downloadable in {"1", "true", "on", "yes"},
        source="manual",
    )

    if match.video_source == "upload" and match.video_path:
        video_path = UPLOAD_DIR / Path(match.video_path).name
        if not video_path.exists():
            raise HTTPException(404, detail="Fichier vidéo source absent : importer à nouveau la vidéo.")
        try:
            if artifact_type == "screenshot":
                generated = create_screenshot(video_path, EVIDENCE_DIR, second)
            elif artifact_type == "clip":
                generated = create_clip(video_path, EVIDENCE_DIR, second, before=before, after=after)
            else:
                generated = None
        except MediaGenerationError as exc:
            raise HTTPException(422, detail=f"Échec de l'extraction du média : {exc}")
        if generated:
            artifact.file_path = generated.filename
            artifact.mime_type = generated.mime_type
            artifact.start_second = generated.start_second
            artifact.end_second = generated.end_second
        else:
            artifact.external_url = f"/matches/{match.id}#t={int(second)}"
            artifact.is_downloadable = False
    elif match.video_url:
        # For third-party/YouTube sources we create a timestamp bookmark only.
        # The server does not download or copy third-party video.
        artifact.artifact_type = "bookmark"
        artifact.external_url = moment_url(match, second)
        artifact.is_downloadable = False
    else:
        raise HTTPException(400, detail="Ce match n’a pas de vidéo.")

    db.add(artifact)
    db.commit()
    return RedirectResponse(f"/matches/{match_id}?workspace=1#evidence", status_code=303)  # P2-1236


@app.post("/matches/{match_id}/evidence/auto")
def auto_create_evidence(match_id: int, request: Request, db: Session = Depends(get_db)):
    """Build a study pack from already verified/detected events.

    Today this operates on tagged events. Future CV/event workers can create the same
    Event rows and immediately reuse this evidence-generation layer.
    """
    user = require_user(request, db)
    match = db.get(Match, match_id)
    if not match or match.owner_id != user.id:
        raise HTTPException(404)
    if not (match.video_path or match.video_url):
        raise HTTPException(400, detail="Ce match n’a pas de vidéo.")

    interesting = {
        "goal": ("action", "Goal sequence"),
        "shot_on_target": ("action", "Shot on target"),
        "save": ("action", "Goalkeeper save"),
        "block": ("tactic", "Defensive block"),
        "interception": ("transition", "Interception / transition"),
        "turnover": ("transition", "Turnover"),
        "exclusion": ("tactic", "Exclusion / numerical phase"),
        "fast_recovery": ("transition", "Fast defensive recovery"),
        "late_recovery": ("transition", "Late defensive recovery"),
    }
    created = 0
    existing_event_ids = {a.event_id for a in match.media_artifacts if a.event_id}
    for event in sorted(match.events, key=lambda e: e.second):
        if event.id in existing_event_ids or event.event_type not in interesting:
            continue
        analysis_type, title = interesting[event.event_type]
        if str(getattr(event, "confidence", "CONFIRMED") or "").upper() not in {"CONFIRMED", "VERIFIED"}:
            # Un événement non confirmé reste un candidat jusque dans le titre du signet (P1-119).
            title = f"Candidat à vérifier — {title}"
        artifact = MediaArtifact(
            match_id=match.id, event_id=event.id, artifact_type="bookmark",
            analysis_type=analysis_type, title=title, note=event.note or "",
            second=event.second, start_second=event.second, end_second=event.second,
            is_downloadable=False, source="auto_from_event",
        )
        if match.video_source == "upload" and match.video_path:
            source_path = UPLOAD_DIR / Path(match.video_path).name
            if not source_path.exists():
                continue
            try:
                generated = create_clip(source_path, EVIDENCE_DIR, event.second, before=4, after=6)
            except MediaGenerationError:
                continue
            artifact.artifact_type = "clip"
            artifact.file_path = generated.filename
            artifact.mime_type = generated.mime_type
            artifact.start_second = generated.start_second
            artifact.end_second = generated.end_second
        else:
            artifact.external_url = moment_url(match, event.second)
        db.add(artifact)
        created += 1
    db.commit()
    return RedirectResponse(f"/matches/{match_id}?workspace=1#evidence", status_code=303)  # P2-1236


@app.get("/matches/{match_id}/evidence/{artifact_id}")
def view_evidence(match_id: int, artifact_id: int, request: Request, db: Session = Depends(get_db)):
    user = require_user(request, db)
    match = db.get(Match, match_id)
    artifact = db.get(MediaArtifact, artifact_id)
    if not match or match.owner_id != user.id or not artifact or artifact.match_id != match.id or not artifact.file_path:
        raise HTTPException(404)
    path = EVIDENCE_DIR / Path(artifact.file_path).name
    if not path.exists():
        raise HTTPException(404)
    return FileResponse(path, media_type=artifact.mime_type or None)


@app.get("/matches/{match_id}/evidence/{artifact_id}/download")
def download_evidence(match_id: int, artifact_id: int, request: Request, db: Session = Depends(get_db)):
    user = require_user(request, db)
    match = db.get(Match, match_id)
    artifact = db.get(MediaArtifact, artifact_id)
    if not match or match.owner_id != user.id or not artifact or artifact.match_id != match.id:
        raise HTTPException(404)
    if not artifact.is_downloadable or not artifact.file_path:
        raise HTTPException(403, detail="Le téléchargement est désactivé pour ce média d’étude.")
    path = EVIDENCE_DIR / Path(artifact.file_path).name
    if not path.exists():
        raise HTTPException(404)
    return FileResponse(path, media_type=artifact.mime_type or None, filename=path.name)


@app.post("/matches/{match_id}/events")
def add_event(
    match_id: int,
    request: Request,
    event_type: str = Form(...),
    second: float = Form(0),
    player_id: str = Form(""),
    note: str = Form(""),
    perspective: str = Form("for"),
    phase_tag: str = Form("auto"),
    db: Session = Depends(get_db),
):
    user = require_user(request, db)
    match = db.get(Match, match_id)
    if not match or match.owner_id != user.id:
        raise HTTPException(404)
    if event_type not in EVENT_TYPES:
        raise HTTPException(400, detail="Type d’action non pris en charge.")
    if second < 0 or second > 12 * 60 * 60:
        raise HTTPException(400, detail="Instant de l’action hors de la durée acceptée.")

    pid = None
    if player_id:
        if not player_id.isdigit():
            raise HTTPException(400, detail="Joueuse invalide.")
        player = db.get(Player, int(player_id))
        if not player or player.team_id != match.team_id:
            raise HTTPException(400, detail="Cette joueuse n'appartient pas à l'équipe de ce match.")
        pid = player.id

    if perspective not in PERSPECTIVES:
        perspective = "neutral"
    if phase_tag not in PHASE_TAGS:
        phase_tag = "auto"
    # P1-206 : une joueuse de NOTRE effectif au camp « adversaire » serait créditée à sa fiche tout en comptant pour
    # l'adversaire dans les statistiques d'équipe (et un « but encaissé » gonflerait les buts encaissés adverses).
    if pid and perspective == "against":
        raise HTTPException(400, detail="Une joueuse de notre effectif ne peut pas être saisie au camp « Adversaire » : choisissez « Notre équipe », ou laissez la joueuse vide pour une action adverse.")
    # P1-207 : une joueuse de notre effectif est de notre camp par définition ; « Neutre / incertain » l'écarterait
    # des statistiques d'équipe et de sa ligne dans l'espace d'analyse (filtre « Notre équipe ») tout en la créditant
    # sur sa fiche joueuse → chiffres contradictoires. On enregistre donc « Notre équipe ».
    if pid and perspective == "neutral":
        perspective = "for"
    event = Event(
        match_id=match.id,
        player_id=pid,
        second=second,
        event_type=event_type,
        note=clean_text(note, 500),
        confidence="CONFIRMED",
        source="manual",
    )
    db.add(event)
    db.flush()
    db.add(EventContext(event_id=event.id, perspective=perspective, phase_tag=phase_tag))
    db.commit()
    if match.video_source == "upload" and match.video_path:
        # P2-1466 : tableau relu (2 images) à l'instant de l'action validée s'il n'y a aucune lecture proche, et gardé :
        # le rapport sans codage lit alors période et chrono au tableau au lieu de les approximer.
        try:
            from match_stats_routes import read_board_at
            read_board_at(db, match, [second])
        except Exception:  # noqa: BLE001 - l'action est enregistrée ; seule la datation au tableau manque
            logging.getLogger(__name__).exception("relecture du tableau à l'action %s impossible", event.id)
    # P2-1234 : « /matches/{id} » seul est redirigé vers le rapport par premium-product.js quand le statut est dans
    # analysis_flow : l'événement était enregistré mais la page quittée, sans le voir dans la chronologie.
    return RedirectResponse(f"/matches/{match_id}?workspace=1#matchTimeline", status_code=303)


@app.get("/calendar", response_class=HTMLResponse)
def calendar_page(request: Request, db: Session = Depends(get_db)):
    user = require_user(request, db)
    own_matches = db.scalars(select(Match).where(Match.owner_id == user.id).order_by(Match.match_date, Match.id)).all()
    fixtures = db.scalars(select(OfficialFixture).order_by(OfficialFixture.start_text.desc()).limit(250)).all()
    sources = db.scalars(select(OfficialDataSource).order_by(OfficialDataSource.region, OfficialDataSource.name)).all()
    return render(request, "calendar.html", user=user, own_matches=own_matches, fixtures=fixtures, sources=sources, auto_refresh=AUTO_REFRESH_OFFICIAL_DATA)


@app.post("/official-data/refresh")
def refresh_official_data(request: Request, force: str = Form(""), db: Session = Depends(get_db)):
    require_user(request, db)
    refresh_due_sources(db, force=force in {"1", "true", "on", "yes"}, max_sources=30)
    return RedirectResponse(request.headers.get("referer") or "/calendar", status_code=303)


@app.get("/matches/{match_id}/tactics", response_class=HTMLResponse)
def match_tactics(match_id: int, request: Request, db: Session = Depends(get_db)):
    user = require_user(request, db)
    match = db.get(Match, match_id)
    if not match or match.owner_id != user.id:
        raise HTTPException(404)
    report = analyze_match_tactics(match)
    from services.coded_stats_notice import coded_stats_notice
    return render(request, "tactics.html", user=user, match=match, report=report, tactical_library=TACTICAL_LIBRARY,
                  coded_notice=coded_stats_notice(db, match))


@app.post("/matches/{match_id}/autonomy/run")
def run_autonomous_analysis(match_id: int, request: Request, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    user = require_user(request, db)
    match = db.get(Match, match_id)
    if not match or match.owner_id != user.id:
        raise HTTPException(404)
    if match.video_source != "upload" or not match.video_path:
        raise HTTPException(400, detail="L’analyse image par image demande une vidéo importée (fichier), pas un simple lien.")
    if not (UPLOAD_DIR / Path(match.video_path).name).exists():
        raise HTTPException(404, detail="Fichier vidéo importé absent : importer à nouveau la vidéo.")
    # P1-875 : même analyse que la page résultat (file d'attente, progression, relectures autour de chaque but). Avant : une
    # lecture à part, 48 images sans relecture, qui devenait la dernière analyse et REMPLAÇAIT la bonne dans le rapport.
    from analysis_product_routes import start_real_analysis
    return start_real_analysis(match_id, request, background_tasks, "1", db)


_AUTONOMY_LEVEL_CODE = re.compile(r"^\s*L\d+(?:\.\d+)?\s*[—–-]\s*")
_AUTONOMY_LEVEL_OLD_FR = {
    "scoreboard + visual + audio evidence": "Tableau d'affichage, indices visuels et sonores — à vérifier",
    "score validé par un tableau d'affichage stable + filtre ralentis / pauses + revue visuelle":
        "Score lu sur un tableau d'affichage stable, ralentis et pauses écartés, revue visuelle à faire",
}


def _autonomy_level_fr(level):
    """P2-225 : retire le code de niveau interne (« L1.7 — ») des analyses déjà enregistrées."""
    text = _AUTONOMY_LEVEL_CODE.sub("", str(level or "")).strip()
    text = _AUTONOMY_LEVEL_OLD_FR.get(text, text)
    return (text[:1].upper() + text[1:]) if text else ""


@app.get("/matches/{match_id}/autonomy", response_class=HTMLResponse)
def autonomy_page(match_id: int, request: Request, db: Session = Depends(get_db)):
    user = require_user(request, db)
    match = db.get(Match, match_id)
    if not match or match.owner_id != user.id:
        raise HTTPException(404)
    analysis = db.scalar(select(AutonomousAnalysis).where(AutonomousAnalysis.match_id == match.id).order_by(AutonomousAnalysis.id.desc()))
    observations = []; periods = []; summary = {}; limitations = []; candidates = []
    if analysis:
        try: observations = json.loads(analysis.observations_json or "[]")
        except Exception: pass
        try: periods = json.loads(analysis.periods_json or "[]")
        except Exception: pass
        try: summary = json.loads(analysis.summary_json or "{}")
        except Exception: pass
        if isinstance(summary, dict) and summary.get("autonomy_level"):
            summary["autonomy_level"] = _autonomy_level_fr(summary["autonomy_level"])
        try: limitations = json.loads(analysis.limitations_json or "[]")
        except Exception: pass
        candidates = db.scalars(select(AutonomousEventCandidate).where(AutonomousEventCandidate.analysis_id == analysis.id).order_by(AutonomousEventCandidate.second)).all()
        # P3-2526 : match en plusieurs liens YouTube capturés partie par partie : l'interpréteur ne montrait que la
        # dernière capture (instants de la vidéo de sa partie) ; il montre le rapport agrégé (toutes les parties,
        # chronologie du match), comme la page résultat et le rapport coach.
        from services.reporting import report_auto_inputs
        proxy, merged = report_auto_inputs(db, match, analysis, candidates)
        if proxy is not analysis:
            from services.analysis_product import cached_snapshot
            agg = (cached_snapshot(db, match) or {}).get("automatic") or {}
            candidates = list(merged)
            for c in candidates:
                try:
                    c.confidence_score = float(c.confidence_score or 0)
                except (TypeError, ValueError):
                    c.confidence_score = 0.0
            candidates.sort(key=lambda c: c.second)
            observations = [o for o in agg.get("observations") or [] if isinstance(o, dict)]
            periods = [p for p in agg.get("periods") or [] if isinstance(p, dict)] or periods
            try:
                summary = json.loads(proxy.summary_json or "{}")
            except Exception:
                pass
            if isinstance(summary, dict) and summary.get("autonomy_level"):
                summary["autonomy_level"] = _autonomy_level_fr(summary["autonomy_level"])
            # P3-2651 (sonde 705) : limites identiques de chaque capture répétées « Partie 1 : … », « Partie 2 : … » (7 fois
            # deux) : regroupées comme sur la page résultat (P3-2230), recouvrement mesuré gardé (pas d'autre diagnostic ici).
            from analysis_result_clean_v2 import _automatic_limits, _is_link_capture
            limitations = (_automatic_limits(agg, {}, keep_overlap=True, capture=_is_link_capture(match))
                           or [str(x) for x in agg.get("limitations") or []] or limitations)
    return render(request, "autonomy.html", user=user, match=match, analysis=analysis, observations=observations,
                  periods=periods, summary=summary, limitations=_limitations_fr(limitations) if isinstance(limitations, list) else [], candidates=candidates, ocr_ready=ocr_available())


@app.get("/matches/{match_id}/report", response_class=HTMLResponse)
def report_page(match_id: int, request: Request, db: Session = Depends(get_db)):
    user = require_user(request, db)
    match = db.get(Match, match_id)
    if not match or match.owner_id != user.id:
        raise HTTPException(404)
    auto = db.scalar(select(AutonomousAnalysis).where(AutonomousAnalysis.match_id == match.id).order_by(AutonomousAnalysis.id.desc()))
    auto_candidates = []
    if auto:
        auto_candidates = db.scalars(select(AutonomousEventCandidate).where(AutonomousEventCandidate.analysis_id == auto.id).order_by(AutonomousEventCandidate.second)).all()
    from services.reporting import report_auto_inputs
    auto, auto_candidates = report_auto_inputs(db, match, auto, auto_candidates)  # P1-2525 : toutes les parties YouTube
    report = build_match_report(match, auto, auto_candidates)
    from services.coded_stats_notice import coded_stats_notice
    return render(request, "report.html", user=user, match=match, report=report, coded_notice=coded_stats_notice(db, match))


@app.get("/matches/{match_id}/report.json")
def report_json(match_id: int, request: Request, db: Session = Depends(get_db)):
    from services.coded_stats_notice import coded_stats_json
    user = require_user(request, db)
    match = db.get(Match, match_id)
    if not match or match.owner_id != user.id:
        raise HTTPException(404)
    auto = db.scalar(select(AutonomousAnalysis).where(AutonomousAnalysis.match_id == match.id).order_by(AutonomousAnalysis.id.desc()))
    candidates = db.scalars(
        select(AutonomousEventCandidate)
        .where(AutonomousEventCandidate.analysis_id == auto.id)
        .order_by(AutonomousEventCandidate.second)
    ).all() if auto else []
    from services.reporting import report_auto_inputs
    auto, candidates = report_auto_inputs(db, match, auto, candidates)  # P1-2525 : toutes les parties YouTube
    report = build_match_report(match, auto, candidates)
    return {
        "match": {"team": match.team.name, "opponent": match.opponent, "competition": match.competition, "date": match.match_date},
        "executive_summary": report["executive_summary"],
        "headline": report["headline"],
        "data_quality": report["data_quality"],
        "auto_summary": report["auto_summary"],
        "auto_candidates": [{"second": c.second, "event_type": c.event_type, "confidence": c.confidence_label, "summary": c.summary,
                             **({"partie": c.partie, "instant_partie_s": c.local_second} if getattr(c, "partie", None) else {})}
                            for c in candidates],
        "coded_stats": coded_stats_json(db, match),
    }



def _upcoming_fixtures(fixtures, today=None):
    """P2-255 : matchs non terminés à partir d'aujourd'hui (UTC, date « AAAA-MM-JJ » en tête de ``start_text``)."""
    import datetime as _dt
    today = today or _dt.datetime.now(_dt.timezone.utc).date().isoformat()
    return [f for f in fixtures if (f.start_text or "")[:10] >= today and (f.status or "") != "finished"]


from services.club_names import same_club as _same_club  # noqa: E402  (P2-259, partagé avec le repérage)


@app.get("/my-team", response_class=HTMLResponse)
def my_team_page(request: Request, db: Session = Depends(get_db)):
    user = require_user(request, db)
    team = ensure_granville_team(db, user.id)
    training = db.scalars(select(TrainingSession).where(TrainingSession.team_id == team.id).order_by(TrainingSession.id)).all()
    summary = db.scalar(select(TeamSeasonSummary).where(TeamSeasonSummary.team_id == team.id, TeamSeasonSummary.season == "2025-2026"))
    current_fixtures = db.scalars(select(OfficialFixture).where(OfficialFixture.season == "2026-2027", OfficialFixture.competition == "Elite Féminine", ((OfficialFixture.home_team.contains("Granville")) | (OfficialFixture.away_team.contains("Granville")))).order_by(OfficialFixture.start_text.asc())).all()
    results = db.scalars(select(OfficialFixture).where(OfficialFixture.season == "2025-2026", OfficialFixture.status == "finished", ((OfficialFixture.home_team.contains("Granville")) | (OfficialFixture.away_team.contains("Granville")))).order_by(OfficialFixture.start_text.desc())).all()
    scout_teams = db.scalars(select(ScoutingTeam).where(ScoutingTeam.team_type == "club").order_by(ScoutingTeam.priority.desc())).all()
    scout_by_name = {x.name.lower(): x for x in scout_teams}
    def scout_for(name):
        n=(name or "").lower()
        for key, value in scout_by_name.items():
            if key in n or n in key:
                return value
        return None
    # P2-255 : « Prochain match » / « Prochains adversaires » prenaient les premiers matchs de la saison, déjà joués
    # (« 09-12 » affiché le 10 décembre). Seuls les matchs non terminés à partir d'aujourd'hui (UTC) sont « à venir ».
    future_fixtures = _upcoming_fixtures(current_fixtures)
    next_opponents=[]
    for fixture in future_fixtures[:5]:
        opp = fixture.away_team if "granville" in fixture.home_team.lower() else fixture.home_team
        next_opponents.append({"fixture":fixture,"opponent":opp,"scout":scout_for(opp)})
    # P2-259 : « Mon équipe » ignorait les matchs analysés par l'utilisateur (codés, importés) : onglet « Matchs
    # analysés » (score codé, même source que « Vos matchs ») et, sur chaque prochain adversaire, les analyses déjà faites.
    own_matches = db.scalars(select(Match).where(Match.owner_id == user.id).options(selectinload(Match.team))
                             .order_by(Match.id.desc()).limit(60)).all()
    own_coded, own_boxes = _coded_counts(db, [m.id for m in own_matches])
    own_scores = _coded_scores(db, own_matches[:10], own_coded, own_boxes)
    own_sheets = _team_sheet_ids(db, [m.id for m in own_matches[:10]])  # P3-1196 : tableau d'équipes importé seul
    for row in next_opponents:
        row["analysed"] = [m for m in own_matches if _same_club(m.opponent, row["opponent"])
                           or _same_club(getattr(m.team, "name", ""), row["opponent"])]
    granville_scout = db.scalar(select(ScoutingTeam).where(ScoutingTeam.external_key == "club-fr-granville-w-elite"))
    granville_players = db.scalars(select(ScoutingPlayer).where(ScoutingPlayer.scouting_team_id == granville_scout.id).order_by(ScoutingPlayer.cap_number.nullslast(), ScoutingPlayer.name)).all() if granville_scout else []
    return render(request, "my_team.html", user=user, team=team, training=training, summary=summary, upcoming=current_fixtures, next_fixture=(future_fixtures[0] if future_fixtures else None), results=results, next_opponents=next_opponents, granville_scout=granville_scout, granville_players=granville_players, own_matches=own_matches[:10], own_coded=own_coded, own_boxes=own_boxes, own_scores=own_scores, own_sheets=own_sheets)

@app.get("/scouting", response_class=HTMLResponse)
def scouting_page(request: Request, kind: str = "club", db: Session = Depends(get_db)):
    user = require_user(request, db)
    q = select(ScoutingTeam).order_by(ScoutingTeam.priority.desc(), ScoutingTeam.name.asc())
    if kind in ("club", "national_team"):
        q=q.where(ScoutingTeam.team_type == kind)
    teams=db.scalars(q).all()
    return render(request, "scouting.html", user=user, teams=teams, selected_kind=kind)

@app.post("/scouting/request")
def scouting_request(request: Request, request_type: str = Form(...), query: str = Form(...), source_hint: str = Form(""), db: Session = Depends(get_db)):
    user=require_user(request, db)
    query=query.strip()
    if not query: raise HTTPException(400, detail="Indiquer un nom de joueuse ou d’équipe.")
    db.add(RosterUpdateRequest(requested_by_user_id=user.id, request_type=request_type[:40], query=query[:220], source_hint=source_hint[:2000], status="queued"))
    db.commit()
    return RedirectResponse('/scouting?requested=1', status_code=303)

@app.get("/transfer-watch", response_class=HTMLResponse)
def transfer_watch_page(request: Request, db: Session = Depends(get_db)):
    user = require_user(request, db)
    transfers = db.scalars(select(TransferSignal).order_by(TransferSignal.published_date.desc(), TransferSignal.id.desc())).all()
    sources = db.scalars(select(SourceWatch).where(SourceWatch.enabled == True).order_by(SourceWatch.trust_level, SourceWatch.name)).all()
    targets = db.scalars(select(MatchResearchTarget).order_by(MatchResearchTarget.priority.desc(), MatchResearchTarget.event_date.desc())).all()
    profile_by_name={p.canonical_name:p.id for p in db.scalars(select(PlayerIntelligenceProfile)).all()}
    return render(request, "transfer_watch.html", user=user, transfers=transfers, sources=sources, targets=targets, profile_by_name=profile_by_name, confirmed=sum(x.signal_type=="confirmed" for x in transfers), rumours=sum(x.signal_type=="rumour" for x in transfers))

@app.get("/player-data", response_class=HTMLResponse)
def player_data_page(request: Request, db: Session = Depends(get_db)):
    user = require_user(request, db)
    scout_players = db.scalars(select(ScoutingPlayer).order_by(ScoutingPlayer.name)).all()
    library_stats = db.scalars(select(LibraryPlayerMatchStat)).all()
    from services.public_player_statistics import public_player_rows
    team_names = {team.id: team.name for team in db.scalars(select(ScoutingTeam)).all()}
    rows = public_player_rows(library_stats, scout_players, team_names)
    return render(request,"player_data.html",user=user,rows=rows,total_players=len(rows),covered=sum(r["has_data"] for r in rows))


@app.get("/player-intelligence", response_class=HTMLResponse)
def player_intelligence_page(request: Request, q: str = "", db: Session = Depends(get_db)):
    user = require_user(request, db)
    stmt = select(PlayerIntelligenceProfile).order_by(PlayerIntelligenceProfile.confidence_score.desc(), PlayerIntelligenceProfile.canonical_name.asc())
    if q.strip():
        term=q.strip()
        stmt=stmt.where((PlayerIntelligenceProfile.canonical_name.contains(term)) | (PlayerIntelligenceProfile.current_club.contains(term)) | (PlayerIntelligenceProfile.current_national_team.contains(term)))
    profiles=db.scalars(stmt).all()
    rows=[]
    for p in profiles:
        snap=profile_snapshot(db,p)
        rows.append({"profile":p,"snapshot":snap})
    requests=db.scalars(select(RosterUpdateRequest).where(RosterUpdateRequest.requested_by_user_id==user.id).order_by(RosterUpdateRequest.created_at.desc()).limit(8)).all()
    return render(request,"player_intelligence.html",user=user,rows=rows,query=q,requests=requests,covered=sum(r["snapshot"]["matches"]>0 for r in rows))

@app.get("/player-intelligence/{profile_id}", response_class=HTMLResponse)
def player_intelligence_detail(profile_id: int, request: Request, db: Session = Depends(get_db)):
    user=require_user(request,db)
    profile=db.get(PlayerIntelligenceProfile,profile_id)
    if not profile: raise HTTPException(404,detail="Profil de joueuse introuvable.")
    sources=db.scalars(select(PlayerSourceRecord).where(PlayerSourceRecord.profile_id==profile.id).order_by(PlayerSourceRecord.observed_at.desc())).all()
    metrics=db.scalars(select(PlayerMatchMetric).where(PlayerMatchMetric.profile_id==profile.id).order_by(PlayerMatchMetric.library_match_id.desc().nullslast(),PlayerMatchMetric.metric)).all()
    match_ids=sorted({m.library_match_id for m in metrics if m.library_match_id}, reverse=True)
    matches={mid:db.get(MatchLibraryItem,mid) for mid in match_ids}
    grouped=[]
    for mid in match_ids:
        grouped.append({"match":matches[mid],"metrics":[m for m in metrics if m.library_match_id==mid]})
    standalone=[m for m in metrics if not m.library_match_id]
    transfers=db.scalars(select(TransferSignal).where(TransferSignal.player_name==profile.canonical_name).order_by(TransferSignal.published_date.desc())).all()
    snap=profile_snapshot(db,profile)
    shot_map=shot_map_summary(db, profile.id)
    memberships=db.scalars(select(FranceSquadMembership).where(FranceSquadMembership.profile_id==profile.id).order_by(FranceSquadMembership.year.desc())).all()
    coverage={"identity":bool(profile.nationality),"roster":profile.roster_status not in ("research_required","roster_refresh_required"),"match_stats":snap["matches"]>0,"video":any(g["match"] and g["match"].video_url for g in grouped),"advanced_ai":shot_map["count"]>0}
    return render(request,"player_intelligence_detail.html",user=user,profile=profile,sources=sources,grouped=grouped,standalone=standalone,transfers=transfers,snapshot=snap,coverage=coverage,shot_map=shot_map,metric_groups=METRIC_GROUPS,memberships=memberships)

@app.post("/player-intelligence/request")
def player_intelligence_request(request: Request, query: str = Form(...), source_hint: str = Form(""), db: Session = Depends(get_db)):
    user=require_user(request,db)
    query=clean_text(query,220)
    if not query: raise HTTPException(400,detail="Indiquer un nom de joueuse ou d’équipe.")
    db.add(RosterUpdateRequest(requested_by_user_id=user.id,request_type="player_intelligence",query=query,source_hint=source_hint[:2000],status="queued"))
    db.commit()
    return RedirectResponse('/player-intelligence?requested=1',status_code=303)


@app.get("/france-intelligence", response_class=HTMLResponse)
def france_intelligence_page(request: Request, db: Session = Depends(get_db)):
    user=require_user(request,db)
    data=france_dashboard(db)
    return render(request,"france_intelligence.html",user=user,**data,metric_groups=METRIC_GROUPS)

@app.get("/tactical-chess", response_class=HTMLResponse)
def tactical_chess_page(request: Request, defence: str = "press", db: Session = Depends(get_db)):
    user=require_user(request,db)
    if defence not in DEFENCE_PLAYBOOK: defence="press"
    plan=recommend_counter_plan(defence,{})
    return render(request,"tactical_chess.html",user=user,playbook=DEFENCE_PLAYBOOK,selected=defence,plan=plan)

@app.get("/simulation", response_class=HTMLResponse)
def simulation_page(request: Request, team_a: str = "Granville Water Polo", team_b: str = "Lille UC Métropole Water-Polo", tactic_a: str = "balanced", tactic_b: str = "balanced", availability_a: int = 100, availability_b: int = 100, form_a: int = 50, form_b: int = 50, rest_a: int = 3, rest_b: int = 3, venue: str = "neutral", absences_a: str = "", absences_b: str = "", scenario_a: str = "auto", scenario_b: str = "auto", db: Session = Depends(get_db)):
    user=require_user(request,db)
    if team_a not in SIM_TEAMS: team_a="Granville Water Polo"
    if team_b not in SIM_TEAMS: team_b="Lille UC Métropole Water-Polo"
    allowed={"balanced","transition","centre_pressure","zone_plus_focus","defence_first"}
    if tactic_a not in allowed: tactic_a="balanced"
    if tactic_b not in allowed: tactic_b="balanced"
    if venue not in {"neutral","team_a_home","team_b_home"}: venue="neutral"
    availability_a = absence_availability(SIM_TEAMS[team_a], absences_a[:3000].split("|"))
    availability_b = absence_availability(SIM_TEAMS[team_b], absences_b[:3000].split("|"))
    form_a=max(30,min(70,form_a)); form_b=max(30,min(70,form_b))
    rest_a=max(0,min(7,rest_a)); rest_b=max(0,min(7,rest_b))
    result=simulate_matchup(team_a,team_b,tactic_a,tactic_b,n=5000,availability_a=availability_a,availability_b=availability_b,form_a=form_a,form_b=form_b,rest_a=rest_a,rest_b=rest_b,venue=venue,scenario_a=scenario_a,scenario_b=scenario_b)
    return render(request,"match_simulation.html",user=user,teams=SIM_TEAMS,result=result,tactic_a=tactic_a,tactic_b=tactic_b,availability_a=availability_a,availability_b=availability_b,form_a=form_a,form_b=form_b,rest_a=rest_a,rest_b=rest_b,venue=venue,scenario_a=scenario_a,scenario_b=scenario_b)

@app.get("/health")
def health():
    payload = {"ok": True, "app": APP_NAME}
    render_commit = os.getenv("RENDER_GIT_COMMIT", "").strip()
    if render_commit:
        payload["git_commit"] = render_commit
    return payload
