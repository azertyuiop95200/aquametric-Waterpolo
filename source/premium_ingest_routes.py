from __future__ import annotations

import math
import os
import uuid
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from db import SessionLocal, get_db
from models import Club, Match, ScoutingTeam, Team, User
from services.analysis_product import run_product_analysis
from services.deep_analysis_sequences import materialize_deep_sequence_pack
from services import resumable_upload
from services.video import is_http_url, youtube_embed

router = APIRouter()
BASE_DIR = Path(__file__).resolve().parent
UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", BASE_DIR / "uploads")); UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
EVIDENCE_DIR = Path(os.getenv("EVIDENCE_DIR", BASE_DIR / "evidence")); EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "1024")); MAX_UPLOAD_BYTES = MAX_UPLOAD_MB * 1024 * 1024
# P2-119 : .mkv / .avi / .mts… sont acceptés puis convertis en .mp4 (lisible dans le rapport) avant l'analyse.
from services.video_convert import CONVERT_EXTENSIONS  # noqa: E402
ALLOWED_VIDEO_EXTENSIONS = {".mp4", ".webm", ".mov", ".m4v", ".ogv", ".ogg"} | CONVERT_EXTENSIONS
MAX_VIDEO_PARTS = 12


def _user(request: Request, db: Session):
    uid = request.session.get("user_id")
    user = db.get(User, uid) if uid else None
    if not user:
        raise HTTPException(status_code=401, detail="Connexion requise.")
    return user


def _clean(value: str, length: int = 160):
    return (value or "").strip()[:length]


def _form_category(value: str) -> str:
    token = (value or "").strip().lower()
    if token in {"women", "woman", "female", "f", "feminin", "féminin", "feminine", "féminine", "femmes"}:
        return "Women"
    if token in {"men", "man", "male", "m", "masculin", "masculine", "hommes"}:
        return "Men"
    if token in {"mixed/other", "mixed", "mixte", "other"}:
        return "Mixed/Other"
    return ""


def _same_name_team(db: Session, user: User, name: str, chosen: str):
    """Équipe de l'utilisateur portant ce nom ET compatible avec la catégorie choisie (P1-334).

    Avant : la première équipe du même nom était réutilisée quelle que soit sa catégorie ; « Club A » hommes importé
    après « Club A » femmes devenait un match féminin (bassin 25 m au lieu de 30 m, libellé « Féminin »). Une équipe
    sans catégorie reste compatible (elle la reçoit) ; sans catégorie choisie, la plus ancienne est reprise comme avant.
    """
    teams = list(db.scalars(select(Team).where(Team.owner_id == user.id, func.lower(Team.name) == name.lower())
                            .order_by(Team.id)))
    if not chosen:
        return teams[0] if teams else None
    exact = next((t for t in teams if (t.category or "").strip() == chosen), None)
    return exact or next((t for t in teams if not (t.category or "").strip()), None)


def _resolve_team(db: Session, user: User, team_id: int | None, team_name: str, category: str = ""):
    """Resolve both legacy per-user team ids and the universal catalogue selector.

    Catalogue teams are materialised as a private workspace team for the user so
    match events, players and analysis remain isolated from other accounts.
    """
    if team_id:
        from security import sql_id_in_range  # P1-584 : identifiant hors plage = équipe introuvable, pas une erreur 500
        team = db.get(Team, team_id) if sql_id_in_range(team_id) else None
        if team and team.owner_id == user.id:
            return team
        raise HTTPException(status_code=400, detail="L'équipe choisie n'est pas disponible dans cet espace.")

    name = _clean(team_name)
    if not name:
        raise HTTPException(status_code=400, detail="Choisir une équipe AquaMetric ou saisir le nom d'une équipe du catalogue.")
    chosen = _form_category(category)
    existing = _same_name_team(db, user, name, chosen)
    if existing:
        if chosen and not (existing.category or "").strip():
            existing.category = chosen
        return existing

    scouting = db.scalar(select(ScoutingTeam).where(func.lower(ScoutingTeam.name) == name.lower()))
    country = scouting.country if scouting else "International"
    division = scouting.competition if scouting else "AquaMetric analysis catalogue"
    # La catégorie choisie par l'utilisateur prime : elle fixe le bassin (30 m hommes / 25 m femmes).
    category = chosen or (scouting.category if scouting and scouting.category else "Women")
    club = db.scalar(select(Club).where(Club.owner_id == user.id, func.lower(Club.name) == name.lower()))
    if not club:
        club = Club(name=name, country=country or "International", division=division or "", category=category, owner_id=user.id)
        db.add(club); db.flush()
    team = Team(name=name, club_id=club.id, owner_id=user.id, category=category)
    db.add(team); db.flush()
    return team


def video_format_message(suffix: str) -> str:
    return (f"Format vidéo non accepté : « {suffix or 'sans extension'} » — formats acceptés : "
            + ", ".join(sorted(ALLOWED_VIDEO_EXTENSIONS)))


def _save_upload(file: UploadFile, user_id: int, team_id: int):
    original = Path(file.filename or "video").name
    suffix = Path(original).suffix.lower()
    if suffix not in ALLOWED_VIDEO_EXTENSIONS:
        raise HTTPException(status_code=400, detail=video_format_message(suffix))
    if file.content_type and not (file.content_type.startswith("video/") or file.content_type == "application/octet-stream"):
        raise HTTPException(status_code=400, detail="Le fichier importé n'est pas reconnu comme une vidéo.")
    safe = f"u{user_id}_t{team_id}_{uuid.uuid4().hex}{suffix}"
    target = UPLOAD_DIR / safe
    if isinstance(file, resumable_upload.ReceivedFile):  # P1-846 : déjà sur le disque, déplacé sans recopie
        try:
            file.move_to(target)
        except resumable_upload.UploadProblem as problem:
            raise HTTPException(status_code=problem.status, detail=problem.message)
        return safe
    total = 0
    try:
        with target.open("wb") as out:
            while True:
                chunk = file.file.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_UPLOAD_BYTES:
                    raise HTTPException(status_code=413, detail=f"Vidéo trop volumineuse (max {MAX_UPLOAD_MB} Mo par fichier).")
                out.write(chunk)
    except Exception:
        target.unlink(missing_ok=True)
        raise
    finally:
        file.file.close()
    if not total:
        target.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="Le fichier vidéo importé est vide.")
    return safe


def _video_uploads(video_file, user_id: int = 0, envois=()) -> list:
    """Fichiers vidéo du formulaire, plus ceux déjà reçus par morceaux (P1-846 : ``video_envois``)."""
    uploads = [f for f in (video_file or []) if f is not None and (f.filename or "")]
    from match_stats_routes import STATS_FILE_EXTENSIONS
    stats = [Path(f.filename).name for f in uploads if Path(f.filename).suffix.lower() in STATS_FILE_EXTENSIONS]
    if stats:  # P3-723 : fichier de stats choisi comme vidéo d'un match existant -> dire où l'importer
        raise HTTPException(status_code=400, detail=f"{', '.join(stats[:3])} : fichier de statistiques, pas une vidéo. "
                                                    "Importe-le avec « Importer un fichier de stats » de la page "
                                                    "résultat du match.")
    try:
        uploads += resumable_upload.received_files(UPLOAD_DIR, user_id, envois)
    except resumable_upload.UploadProblem as problem:
        raise HTTPException(status_code=problem.status, detail=problem.message)
    if len(uploads) > MAX_VIDEO_PARTS:
        raise HTTPException(status_code=400, detail=f"Trop de fichiers vidéo (max {MAX_VIDEO_PARTS} parties).")
    return uploads


def _undo_stored(uploads: list, stored: list) -> None:
    """Import refusé : copies effacées ; un fichier envoyé par morceaux est remis de côté (P1-846)."""
    for upload, name in zip(uploads, stored):
        target = UPLOAD_DIR / name
        if isinstance(upload, resumable_upload.ReceivedFile) and target.is_file():
            try:
                upload.put_back(target)
                continue
            except OSError:
                pass
        target.unlink(missing_ok=True)


def _store_uploads(uploads: list, user_id: int, team_id: int):
    """Enregistre un fichier (chemin direct) ou plusieurs parties (assemblées plus tard)."""
    from services.video_parts import audio_only, audio_only_message
    if len(uploads) == 1:
        stored = _save_upload(uploads[0], user_id, team_id)
        if audio_only(UPLOAD_DIR / stored):  # P3-412 : fichier son seul → refus clair avant de créer le match
            _undo_stored(uploads, [stored])
            raise HTTPException(status_code=400, detail=audio_only_message([Path(uploads[0].filename or "fichier").name]))
        return stored, []
    # Plusieurs parties du même match : l'ordre de sélection d'un navigateur n'est pas fiable,
    # elles sont donc triées par nom de fichier en ordre naturel (Q1, Q2 … Q10), puis
    # assemblées en tâche de fond.
    from services.natural_order import natural_key
    uploads = sorted(uploads, key=lambda f: natural_key(f.filename or ""))
    parts = []
    try:
        for upload in uploads:
            parts.append((_save_upload(upload, user_id, team_id), Path(upload.filename or "video").name))
    except Exception:
        _undo_stored(uploads, [stored for stored, _ in parts])
        raise
    sound = [name for stored, name in parts if audio_only(UPLOAD_DIR / stored)]
    if sound:  # P3-412 : une partie « son seul » faisait échouer l'assemblage en tâche de fond, match déjà créé
        _undo_stored(uploads, [stored for stored, _ in parts])
        raise HTTPException(status_code=400, detail=audio_only_message(sound))
    from services.video_parts import duplicate_message, duplicate_parts
    found = duplicate_parts([(UPLOAD_DIR / stored, name) for stored, name in parts])
    if found:  # P1-295 : même fichier sélectionné deux fois → durée et actions doublées
        _undo_stored(uploads, [stored for stored, _ in parts])
        raise HTTPException(status_code=400, detail=duplicate_message(found))
    return "", parts


def _remember_single_name(video_path: str, uploads) -> None:
    """P1-2562 : vidéo importée seule : son nom d'origine est gardé à côté du fichier enregistré (table des parties quand
    d'autres parties lui sont ajoutées plus tard). Plusieurs parties : le manifeste d'assemblage les nomme déjà."""
    if not video_path or len(uploads or []) != 1:
        return
    from services.video_parts import remember_original_name
    remember_original_name(UPLOAD_DIR / Path(video_path).name, Path(uploads[0].filename or "").name)


def _natural(filename) -> tuple:
    from services.natural_order import natural_key
    return natural_key(filename or "")


def _discard_stored(video_path: str, part_names: list) -> None:
    for name in [video_path, *part_names]:
        if name:
            (UPLOAD_DIR / Path(name).name).unlink(missing_ok=True)


def _queue_upload_workflow(db: Session, background_tasks: BackgroundTasks, match: Match, parts: list):
    # Même chemin que « Lancer l'analyse » : un AnalysisJob visible par la page résultat
    # (progression) et qui empêche un second lancement concurrent de la même vidéo.
    from models import AnalysisJob
    from video_action_routes import upload_analysis_background, upload_parts_background
    job = AnalysisJob(match_id=match.id, stage="video_workflow", status="queued", progress=0,
                      message="Analyse en attente : lecture du fichier vidéo.")
    db.add(job); db.commit()
    if parts:
        background_tasks.add_task(upload_parts_background, match.id, job.id,
                                  [stored for stored, _ in parts], [name for _, name in parts], True)
    else:
        background_tasks.add_task(upload_analysis_background, match.id, job.id, True)


@router.post("/matches/{match_id}/video/append")
def append_match_video(
    match_id: int,
    background_tasks: BackgroundTasks,
    request: Request,
    video_file: list[UploadFile] | None = File(None),
    video_envois: list[str] = Form([]),
    position: str = Form("fin"),
    db: Session = Depends(get_db),
):
    """P2-62 / P2-64 : ``position`` = « fin » (défaut) ou numéro de la partie AVANT laquelle insérer (1 = au début ;
    partie oubliée entre deux autres : les instants déjà codés après la coupe sont décalés).

    P2-62 : ajoute des parties (ex. Q3, Q4 importées plus tard) À LA FIN de la vidéo déjà importée d'un match.

    La vidéo existante reste le début de la chronologie (instants codés / analysés inchangés) ; elle n'est
    remplacée qu'après un assemblage réussi et contrôlé, puis l'analyse est relancée sur le match entier.
    """
    from analysis_product_routes import _owned_match
    from models import AnalysisJob
    from services.video_parts import read_manifest
    from video_action_routes import append_parts_background, workflow_active
    user, match = _owned_match(match_id, request, db)
    if not (match.video_source == "upload" and match.video_path and (UPLOAD_DIR / Path(match.video_path).name).is_file()):
        raise HTTPException(status_code=409, detail="Ce match n’a pas encore de vidéo importée : utilise « Importer la vidéo ».")
    if workflow_active(db, match.id):
        raise HTTPException(status_code=409, detail="Une analyse vidéo est déjà en cours pour ce match.")
    uploads = _video_uploads(video_file, user.id, video_envois)
    if not uploads:
        raise HTTPException(status_code=400, detail="Sélectionne au moins un fichier vidéo à ajouter.")
    current = len((read_manifest(UPLOAD_DIR / Path(match.video_path).name) or {}).get("parts") or []) or 1
    raw_position = str(position or "").strip().lower()
    insert_before = None
    if raw_position not in {"", "fin", "end"}:
        if not raw_position.isdigit() or not 1 <= int(raw_position) <= current:
            raise HTTPException(status_code=400, detail=f"Position invalide : choisis « à la fin » ou une partie de 1 à {current}.")
        insert_before = int(raw_position) - 1
    if current + len(uploads) > MAX_VIDEO_PARTS:
        raise HTTPException(status_code=400, detail=f"Trop de parties vidéo pour ce match (max {MAX_VIDEO_PARTS}).")
    from services.natural_order import natural_key
    uploads = sorted(uploads, key=lambda f: natural_key(f.filename or ""))
    stored = []
    try:
        for upload in uploads:
            stored.append((_save_upload(upload, user.id, match.team_id), Path(upload.filename or "video").name))
    except Exception:
        _undo_stored(uploads, [name for name, _ in stored])
        raise
    from services.video_parts import duplicate_message, duplicate_of_manifest, duplicate_parts
    current_video = UPLOAD_DIR / Path(match.video_path).name
    new_files = [(UPLOAD_DIR / name, orig) for name, orig in stored]
    found = duplicate_parts([(current_video, "la vidéo déjà importée")] + new_files)
    found += duplicate_of_manifest(read_manifest(current_video), new_files)
    if found:  # P1-295 : partie déjà importée ou sélectionnée deux fois → durée et actions doublées
        _undo_stored(uploads, [name for name, _ in stored])
        raise HTTPException(status_code=400, detail=duplicate_message(found))
    # P2-1253 : une partie ajoutée illisible (export incomplet, faux .mp4) n'était découverte qu'à l'assemblage en
    # arrière-plan (« Ajout impossible », sans dire quel fichier) : refus immédiat, fichier(s) nommé(s), rien assemblé.
    from services.video_readable import refused_at_import
    unreadable = [(orig, UPLOAD_DIR / name) for name, orig in stored if refused_at_import(UPLOAD_DIR / name)]
    if unreadable:
        listed = _refusal_list(unreadable)  # P2-1256 : motif lu avant d'effacer les copies
        _undo_stored(uploads, [name for name, _ in stored])
        raise HTTPException(status_code=400, detail=(
            f"Partie illisible ({listed}). Rien n’a été ajouté ; la vidéo déjà importée est "
            "conservée telle quelle. Réexporte cette partie en MP4 H.264 (ou télécharge-la de nouveau en entier), "
            "puis ajoute-la de nouveau."))
    from video_action_routes import workflow_start_guard
    try:  # P1-351 : double envoi = parties ajoutées une seule fois, pas d'assemblage concurrent
        with workflow_start_guard(db, match.id):
            match.status = "analysis_queued"
            job = AnalysisJob(match_id=match.id, stage="video_workflow", status="queued", progress=0,
                              message="Analyse en attente : ajout des nouvelles parties vidéo.")
            db.add(job); db.commit()
    except HTTPException:
        _discard_stored("", [name for name, _ in stored])
        raise
    background_tasks.add_task(append_parts_background, match.id, job.id,
                              [name for name, _ in stored], [orig for _, orig in stored], True, insert_before)
    return RedirectResponse(f"/matches/{match.id}/analysis/result", status_code=303)


def _run_remote_reference(match_id: int):
    db = SessionLocal()
    try:
        match = db.get(Match, match_id)
        if not match:
            return
        match.status = "url_analysis_running"; db.commit()
        try:
            run_product_analysis(db, match, UPLOAD_DIR, EVIDENCE_DIR, include_audio=False)
            materialize_deep_sequence_pack(db, match, UPLOAD_DIR, EVIDENCE_DIR, max_targets=72, max_clips=0, max_image_targets=0)
            match.status = "url_reference_ready"; db.commit()
        except Exception as exc:
            match.status = "analysis_failed"; db.commit()
            print(f"[premium-ingest] URL analysis failed for match {match_id}: {type(exc).__name__}: {exc}")
    finally:
        db.close()


@router.post("/matches")
def premium_create_match(
    background_tasks: BackgroundTasks,
    request: Request,
    team_id: int | None = Form(None),
    team_name: str = Form(""),
    category: str = Form(""),
    opponent: str = Form(...),
    competition: str = Form(""),
    match_date: str = Form(""),
    video_url: str = Form(""),
    extra_video_urls: str = Form(""),
    video_file: list[UploadFile] | None = File(None),
    video_envois: list[str] = Form([]),
    files: list[UploadFile] | None = File(None),
    duree_periode: str = Form(""),
    longueur_terrain: str = Form(""),
    notre_equipe: str = Form(""),
    equipe_fichiers: str = Form(""),
    colonne_temps: str = Form(""),
    fichiers_inverses: list[str] = Form([]),
    periodes_fichiers: list[str] = Form([]),
    periodes_absentes_zero: str = Form(""),
    equipes_fichiers: list[str] = Form([]),
    sigles_fichiers: list[str] = Form([]),
    db: Session = Depends(get_db),
):
    user = _user(request, db)
    team = _resolve_team(db, user, team_id, team_name, category)
    opponent = _clean(opponent)
    if not opponent:
        raise HTTPException(status_code=400, detail="Indiquer l’adversaire.")
    video_url = (video_url or "").strip()
    # P2-1402 : liens YouTube d'un match en plusieurs vidéos (« Autres liens YouTube du même match », ou plusieurs liens
    # dans le champ principal « Q1 : lien ; Q2 : lien ») : cette route les ignorait — partie 2 perdue sans un mot, lignes
    # « partie 2 » des stats importées avec le match rejetées. Même lecture que /analysis/url/create (P2-407 / P2-1397).
    from services.video import normalize_video_url, youtube_links
    raw_url, main_links = video_url, youtube_links(video_url)
    youtube_list = []
    if main_links and (len(main_links) > 1 or not is_http_url(video_url)):
        video_url = normalize_video_url(video_url) or video_url  # lien entouré de texte (« Q1 : https://… »)
    if video_url and is_http_url(video_url) and (len(main_links) > 1 or (extra_video_urls or "").strip()):
        from analysis_input_routes_v3 import _youtube_parts_from_form
        main_text = "\n".join(line for line in raw_url.splitlines() if youtube_links(line))
        try:
            youtube_list = _youtube_parts_from_form(video_url, extra_video_urls, main_text if len(main_links) > 1 else "")
        except HTTPException:
            # fichier vidéo choisi aussi : c'est lui la vidéo du match, les liens ne servent pas (rien n'est refusé)
            if not any(f is not None and (f.filename or "").strip() for f in (video_file or [])) and not video_envois:
                raise
    if video_url and not is_http_url(video_url):
        raise HTTPException(status_code=400, detail="Seuls les liens vidéo http/https sont acceptés.")
    if video_url and not any(f is not None and (f.filename or "").strip() for f in (video_file or [])) and not video_envois:
        from services.video import youtube_listing_reason  # sonde 597 : liste de lecture / chaîne, aucune vidéo
        if youtube_listing_reason(video_url):
            raise HTTPException(status_code=400, detail=youtube_listing_reason(video_url))
    # P1-356 : fichiers de statistiques choisis dans le même formulaire que la vidéo (champ « files ») : avant,
    # perdus en silence. Réglages vérifiés AVANT de créer quoi que ce soit (même règle que /stats/import/new).
    stats_files = [f for f in (files or []) if f is not None and (f.filename or "").strip()]
    # P2-722 : fichier de stats (.csv, .xlsx…) déposé avec les vidéos (glisser-déposer, « Tous les fichiers ») : avant,
    # refus « Format vidéo non accepté : .csv » et rien n'était créé. Il rejoint désormais les fichiers de stats.
    from match_stats_routes import STATS_FILE_EXTENSIONS
    from services import stats_archive
    moved = [f for f in (video_file or []) if f is not None
             and (Path(f.filename or "").suffix.lower() in STATS_FILE_EXTENSIONS
                  # P2-807 : archive .zip : fichiers de stats seulement si elle en contient (sinon refus vidéo habituel)
                  or stats_archive.is_archive(f.filename) and stats_archive.contains_stats(f.file, STATS_FILE_EXTENSIONS))]
    if moved:
        video_file = [f for f in video_file if f not in moved]
        stats_files += moved
    # P2-1263 : durée de période / longueur du terrain choisies avec une vidéo SANS fichier de stats : elles étaient
    # ignorées (match à 4 × 7 min codé et analysé en 4 × 8). Validées et enregistrées dans tous les cas.
    from analytics.events import parse_period_length
    from analytics.pool import parse_pool_length
    try:
        parse_period_length(duree_periode)
        parse_pool_length(longueur_terrain)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    stats_settings = {k: v for k, v in (("duree_periode", duree_periode), ("longueur_terrain", longueur_terrain))
                      if (v or "").strip()}
    if stats_files:
        from analytics.app_bridge import normalize_file_team, normalize_time_column, parse_venue
        try:
            parse_venue(notre_equipe)
            normalize_file_team(equipe_fichiers)
            normalize_time_column(colonne_temps)  # P2-357
            # P1-806 : période déclarée de chaque fichier : la page l'envoyait, cette route l'ignorait (feuilles de
            # période prises pour la feuille du match quand une vidéo est importée en même temps).
            from analytics.team_sheet import parse_declared_periods
            from match_stats_routes import _parse_absent_zero
            parse_declared_periods(periodes_fichiers)
            from analytics.app_bridge import parse_declared_teams
            parse_declared_teams(equipes_fichiers)  # P2-1220
            from analytics.app_bridge import parse_declared_acronyms
            parse_declared_acronyms(sigles_fichiers)  # P2-1319
            _parse_absent_zero(periodes_absentes_zero)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    uploads = _video_uploads(video_file, user.id, video_envois)
    video_source = "none"; video_path = ""; parts = []
    if uploads:
        video_path, parts = _store_uploads(uploads, user.id, team.id)
        video_source = "upload"
        # P2-1255 : une vidéo illisible (export incomplet, faux .mp4) créait le match ; l'échec n'apparaissait qu'après
        # l'analyse en arrière-plan : refus immédiat, fichier(s) nommé(s), aucun match créé (saisie rétablie au retour).
        from services.video_readable import refused_at_import
        stored = [(video_path, Path(uploads[0].filename or "fichier").name)] if video_path else parts
        unreadable = [(name, UPLOAD_DIR / Path(name_stored).name) for name_stored, name in stored
                      if refused_at_import(UPLOAD_DIR / Path(name_stored).name)]
        if unreadable:
            listed = _refusal_list(unreadable)  # P2-1256 : motif lu avant d'effacer les copies
            _undo_stored(sorted(uploads, key=lambda f: _natural(f.filename)) if parts else uploads,
                         [name_stored for name_stored, _ in stored])
            raise HTTPException(status_code=400, detail=(
                f"Fichier vidéo illisible ({listed}). Aucun match n’a été créé. Réexporte la "
                "vidéo en MP4 H.264 (ou télécharge-la de nouveau en entier), puis relance l’analyse."))
    elif video_url:
        video_source = "youtube" if youtube_embed(video_url) else "url"

    status = "analysis_queued" if video_source == "upload" else "url_analysis_queued" if video_url else "created_no_video"
    match = Match(
        owner_id=user.id, team_id=team.id, opponent=opponent,
        competition=_clean(competition), match_date=_clean(match_date, 32),
        video_source=video_source, video_url=video_url, video_path=video_path, status=status,
    )
    db.add(match); db.commit(); db.refresh(match)
    if youtube_list and video_source == "youtube":  # P2-1402 (fichier vidéo importé : c'est lui la vidéo du match)
        from match_stats_models import MatchYoutubeParts
        from services.youtube_parts import dumps
        db.add(MatchYoutubeParts(match_id=match.id, owner_id=user.id, parts_json=dumps(youtube_list)))
        db.commit()
    if stats_settings and not stats_files:  # P2-1263 (avec fichiers de stats : enregistrées par l'import)
        from match_stats_routes import _save_period_settings, _save_pool_length
        _save_period_settings(db, match, user.id, stats_settings)
        _save_pool_length(db, match, user.id, stats_settings)
        db.commit()

    if video_source == "upload":
        _remember_single_name(video_path, uploads)
        _queue_upload_workflow(db, background_tasks, match, parts)
    elif video_url:
        from services.match_activity import tracked  # P2-346 : suppression du match refusée pendant la tâche
        background_tasks.add_task(tracked(match.id, _run_remote_reference), match.id)

    if stats_files:
        from match_stats_routes import pending_parts
        offsets, duration = _pending_part_offsets(parts) if video_source == "upload" else (None, None)
        with pending_parts(match.id, offsets, duration, [name for _, name in parts] if offsets else None):  # P2-1390 / P2-1394
            return _import_stats_with_new_match(request, db, match, team, user, stats_files, stats_settings,
                                                notre_equipe, equipe_fichiers, colonne_temps,
                                                fichiers_inverses=fichiers_inverses,
                                                periodes_fichiers=periodes_fichiers,
                                                periodes_absentes_zero=periodes_absentes_zero,
                                                equipes_fichiers=equipes_fichiers, sigles_fichiers=sigles_fichiers)

    # Compatibility: many internal tools parse the match id from this canonical
    # location. The browser then auto-opens the Ultimate result via premium JS
    # whenever analysis is queued/running/ready.
    return RedirectResponse(f"/matches/{match.id}", status_code=303)


def _pending_part_offsets(parts) -> tuple[list[float] | None, float | None]:
    """P2-1390 : décalages des parties pas encore assemblées, mesurés comme l'assemblage (``concat_parts`` : durée
    ffprobe de chaque partie, cumulée dans l'ordre d'assemblage). Rien si une seule partie, si une durée est inconnue
    (WebM sans durée, réparée seulement à l'assemblage) ou si une partie doit être convertie (durée possiblement
    changée) : les lignes « partie » restent alors refusées comme avant, aucun instant n'est deviné."""
    if len(parts or []) < 2:
        return None, None
    from services.browser_capture_media import ffprobe_video
    from services.video_convert import needs_conversion
    offsets, total = [], 0.0
    for stored, _ in parts:
        path = UPLOAD_DIR / Path(stored).name
        try:
            if needs_conversion(path):
                return None, None
            meta = ffprobe_video(path)
            duration = float(meta.get("duration") or 0) if meta.get("ok") else 0.0
        except Exception:
            return None, None
        if not (duration > 0 and math.isfinite(duration)):
            return None, None
        offsets.append(round(total, 3))
        total += duration
    return offsets, round(total, 3)


def _import_stats_with_new_match(request, db, match, team, user, stats_files, stats_settings, notre_equipe,
                                 equipe_fichiers, colonne_temps="", fichiers_inverses=(), periodes_fichiers=(),
                                 periodes_absentes_zero="", equipes_fichiers=(), sigles_fichiers=()):
    """P1-356 : import des fichiers de statistiques dans le match qui vient d'être créé avec sa vidéo.

    Même import que ``/matches/{id}/codage/import`` (mode remplacer) : succès = page d'import (lignes rejetées
    listées). Refus = le match et sa vidéo sont gardés (l'analyse vidéo part quand même : la réponse est une page,
    pas une exception, pour que les tâches de fond s'exécutent) et la page d'erreur dit quoi faire."""
    from functools import partial

    import anyio
    from match_stats_routes import _save_period_settings, _save_pool_length, coding_import
    if stats_settings:
        _save_period_settings(db, match, user.id, stats_settings)
        _save_pool_length(db, match, user.id, stats_settings)
        db.commit()
    categorie = "hommes" if (getattr(team, "category", "") or "").strip().lower() == "men" else "femmes"
    try:
        return anyio.from_thread.run(partial(
            coding_import, match.id, request, files=stats_files, mode="remplacer", equipe_a="", equipe_b="",
            categorie=categorie, notre_equipe=notre_equipe, equipe_fichiers=equipe_fichiers,
            colonne_temps=colonne_temps, fichiers_inverses=list(fichiers_inverses or []),
            periodes_fichiers=list(periodes_fichiers or []), periodes_absentes_zero=periodes_absentes_zero,
            equipes_fichiers=list(equipes_fichiers) if isinstance(equipes_fichiers, (list, tuple)) else [],
            sigles_fichiers=list(sigles_fichiers) if isinstance(sigles_fichiers, (list, tuple)) else [], db=db))
    except HTTPException as exc:
        db.rollback()
        from main import _form_error_page
        from services.html_errors import wants_html_page
        detail = exc.detail if isinstance(exc.detail, str) else "fichiers non lus."
        message = (f"Le match est créé{' et sa vidéo est en cours d’analyse' if match.video_source == 'upload' else ''}, "
                   f"mais les fichiers de statistiques n’ont pas été importés : {detail} "
                   f"Corrige-les puis importe-les depuis la page du match : /matches/{match.id}/analysis/result")
        status = exc.status_code if exc.status_code >= 400 else 400
        if not wants_html_page(request):
            from fastapi.responses import JSONResponse
            return JSONResponse({"detail": message, "match_id": match.id}, status_code=status)
        links = [(f"/matches/{match.id}/codage#importShort", "Importer les statistiques dans ce match")]
        if match.video_source == "upload":
            links.append((f"/matches/{match.id}/analysis/result", "Suivre l’analyse de la vidéo"))
        html_message = message.rsplit(" Corrige-les puis", 1)[0] + " Corrige-les puis importe-les dans ce match :"
        return _form_error_page(request, status, html_message, created={
            "title": "Match créé — statistiques non importées", "links": links})


@router.post("/matches/{match_id}/video/replace")
def replace_unreadable_match_video(
    match_id: int,
    background_tasks: BackgroundTasks,
    request: Request,
    video_file: list[UploadFile] | None = File(None),
    video_envois: list[str] = Form([]),
    db: Session = Depends(get_db),
):
    """P1-359 : remplace le fichier vidéo importé d'un match quand il est ILLISIBLE (aucune image décodable).

    Avant : la page disait « réexporte la vidéo puis importe-la de nouveau », mais l'import était refusé (409 « ce match
    a déjà une vidéo importée ») et « Ajouter des parties » assemblait avec le fichier illisible : seule issue, recréer le
    match (codage, fichiers de stats et réglages perdus). Une vidéo lisible n'est jamais remplacée ici (ses instants
    codés, son suivi et ses candidats s'y rapportent)."""
    from analysis_product_routes import _owned_match
    from services.video_readable import refused_at_import, video_decodes
    from video_action_routes import workflow_active, workflow_start_guard
    user, match = _owned_match(match_id, request, db)
    current = UPLOAD_DIR / Path(match.video_path or "").name if match.video_path else None
    if not (match.video_source == "upload" and current is not None):
        raise HTTPException(status_code=409, detail="Ce match n’a pas de vidéo importée à remplacer : utilise « Importer la vidéo ».")
    if workflow_active(db, match.id):
        raise HTTPException(status_code=409, detail="Une analyse vidéo est déjà en cours pour ce match.")
    if video_decodes(current):
        raise HTTPException(status_code=409, detail=(
            "La vidéo importée de ce match est lisible : elle n’est pas remplacée (les instants codés et analysés s’y "
            "rapportent). Pour compléter le match, utilise « Ajouter des parties » ; pour un autre match, crée une "
            "nouvelle analyse."))
    uploads = _video_uploads(video_file, user.id, video_envois)
    if not uploads:
        raise HTTPException(status_code=400, detail="Sélectionne au moins un fichier vidéo.")
    video_path, parts = _store_uploads(uploads, user.id, match.team_id)
    # P2-1251 : un remplaçant lui aussi illisible était accepté, l'analyse échouait de nouveau et la page redisait
    # « illisible : remplace-le » sans dire que c'était le NOUVEAU fichier : refus immédiat, fichier(s) nommé(s).
    stored = [(video_path, Path(uploads[0].filename or "fichier").name)] if video_path else parts
    unreadable = [(name, UPLOAD_DIR / Path(name_stored).name) for name_stored, name in stored
                  if refused_at_import(UPLOAD_DIR / Path(name_stored).name)]
    if unreadable:
        listed = _refusal_list(unreadable)  # P2-1256 : motif lu avant d'effacer les copies
        _discard_stored(video_path, [s for s, _ in parts])
        raise HTTPException(status_code=400, detail=(
            f"Le fichier choisi pour remplacer la vidéo est lui aussi illisible ({listed}). "
            "Rien n’a été remplacé. Réexporte la vidéo en MP4 H.264 (ou télécharge-la de nouveau en entier), puis réessaie."))
    old = match.video_path
    try:  # P1-351 : double envoi = un seul remplacement, une seule analyse
        with workflow_start_guard(db, match.id):
            db.refresh(match)
            if match.video_path != old:
                raise HTTPException(status_code=409, detail="La vidéo de ce match vient déjà d’être remplacée.")
            match.video_path, match.status = video_path, "analysis_queued"
            db.commit()
            _remember_single_name(video_path, uploads)
            _queue_upload_workflow(db, background_tasks, match, parts)
    except HTTPException:
        _discard_stored(video_path, [stored for stored, _ in parts])
        raise
    _discard_unreadable(db, match.id, old)
    return RedirectResponse(f"/matches/{match.id}/analysis/result", status_code=303)


def _refusal_list(refused) -> str:
    """P2-1254 / P2-1256 : « Q2.mp4 » : aucune image décodable ; « Q3.mp4 » : fichier incomplet… (motif par fichier)."""
    from services.video_readable import refusal_reason
    reasons = []
    for name, path in refused:
        try:
            reason = refusal_reason(path)
        except Exception:
            reason = "aucune image décodable"
        reasons.append(f"« {name} » : {reason}")
    return " ; ".join(reasons)


def _discard_unreadable(db: Session, match_id: int, old_name: str) -> None:
    """Efface l'ancien fichier illisible (et son manifeste de parties) s'il n'est référencé par aucun autre match."""
    from services.video_parts import manifest_path
    name = Path(old_name or "").name
    if not name:
        return
    if db.scalar(select(Match.id).where(Match.id != match_id, Match.video_path.in_([old_name, name]))) is not None:
        return
    old = UPLOAD_DIR / name
    old.unlink(missing_ok=True)
    manifest_path(old).unlink(missing_ok=True)
    from services.video_parts import original_name_path
    original_name_path(old).unlink(missing_ok=True)  # P1-2562


@router.post("/matches/{match_id}/video/attach")
def attach_match_video(
    match_id: int,
    background_tasks: BackgroundTasks,
    request: Request,
    video_file: list[UploadFile] | None = File(None),
    video_envois: list[str] = Form([]),
    db: Session = Depends(get_db),
):
    """Ajoute le(s) fichier(s) vidéo d'un match enregistré par lien (YouTube) ou sans vidéo.

    Un lien YouTube ne donne aucun pixel au serveur (pas de téléchargement, CGU) : importer le
    fichier du même match permet l'analyse Vision/OCR complète en gardant le lien comme référence.
    """
    from analysis_product_routes import _owned_match
    from video_action_routes import workflow_active
    user, match = _owned_match(match_id, request, db)
    if match.video_source == "upload" and match.video_path:
        raise HTTPException(status_code=409, detail="Ce match a déjà une vidéo importée : utilise « Lancer / relancer l’analyse ».")
    if workflow_active(db, match.id):
        raise HTTPException(status_code=409, detail="Une analyse vidéo est déjà en cours pour ce match.")
    uploads = _video_uploads(video_file, user.id, video_envois)
    if not uploads:
        raise HTTPException(status_code=400, detail="Sélectionne au moins un fichier vidéo.")
    video_path, parts = _store_uploads(uploads, user.id, match.team_id)
    # P2-1254 : un fichier illisible (export incomplet, faux .mp4) était rattaché, l'analyse échouait en arrière-plan et
    # il fallait ensuite le « remplacer » : refus immédiat, fichier(s) nommé(s), le match garde son lien et son codage.
    from services.video_readable import refused_at_import
    stored = [(video_path, Path(uploads[0].filename or "fichier").name)] if video_path else parts
    unreadable = [(name, UPLOAD_DIR / Path(name_stored).name) for name_stored, name in stored
                  if refused_at_import(UPLOAD_DIR / Path(name_stored).name)]
    if unreadable:
        listed = _refusal_list(unreadable)  # P2-1256 : motif lu avant d'effacer les copies
        _undo_stored(sorted(uploads, key=lambda f: _natural(f.filename)) if parts else uploads,
                     [s for s, _ in stored])
        raise HTTPException(status_code=400, detail=(
            f"Fichier vidéo illisible ({listed}). Rien n’a été importé ; le match garde son "
            "lien et son codage. Réexporte la vidéo en MP4 H.264 (ou télécharge-la de nouveau en entier), puis "
            "importe-la de nouveau."))
    from video_action_routes import workflow_start_guard
    try:  # P1-351 : double envoi du formulaire = une seule vidéo rattachée, une seule analyse
        with workflow_start_guard(db, match.id):
            db.refresh(match)
            if match.video_source == "upload" and match.video_path:
                raise HTTPException(status_code=409, detail="Ce match a déjà une vidéo importée : utilise « Lancer / relancer l’analyse ».")
            # P1-318 : instants du codage relevés sur le lien YouTube → « à vérifier » sur le fichier importé.
            from services.coding_timebase import record_on_attach
            record_on_attach(db, match, user.id)
            match.video_source, match.video_path, match.status = "upload", video_path, "analysis_queued"
            db.commit()
            _remember_single_name(video_path, uploads)
            _queue_upload_workflow(db, background_tasks, match, parts)
    except HTTPException:
        _discard_stored(video_path, [stored for stored, _ in parts])
        raise
    return RedirectResponse(f"/matches/{match.id}/analysis/result", status_code=303)
