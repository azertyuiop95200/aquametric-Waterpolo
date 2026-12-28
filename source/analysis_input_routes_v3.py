"""URL analysis input V3: full-match scope by default.

A YouTube ``t=``/``start=`` marker is only a viewing cursor. Automatic analysis
must scan the whole source from 0:00 so early goals are never dropped. Trimming
is allowed only when the user explicitly chooses manual scope.
"""
from __future__ import annotations

import math
from urllib.parse import urlencode

from fastapi import Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from db import get_db
from models import Club, Match, Team
from analysis_product_routes import _user
from services.video import (is_http_url, normalize_video_url, truncated_youtube_link, youtube_embed, youtube_links,
                            youtube_listing_reason)


# Équipes libres (ex-`analysis_input_routes_v2`, fusionné ici, P3-99) : deux noms quelconques + une catégorie.
def _category(value: str) -> str:
    token = (value or "").strip().lower()
    if token in {"women", "woman", "female", "f", "feminin", "féminin", "feminine", "féminine"}:
        return "Women"
    if token in {"men", "man", "male", "m", "masculin", "masculine"}:
        return "Men"
    return "Mixed/Other"


def _free_team(db: Session, user, name: str, competition: str, category: str) -> Team:
    clean = (name or "").strip()[:160]
    if not clean:
        raise HTTPException(status_code=400, detail="Le nom de l'équipe est obligatoire.")
    cat = _category(category)
    # P1-334 : même nom mais autre catégorie = autre équipe (bassin 30 m hommes / 25 m femmes).
    from premium_ingest_routes import _same_name_team
    team = _same_name_team(db, user, clean, cat)
    if team:
        if not (team.category or "").strip():
            team.category = cat
        return team
    club = db.scalar(
        select(Club).where(
            Club.owner_id == user.id,
            func.lower(Club.name) == clean.lower(),
        )
    )
    if not club:
        club = Club(
            name=clean,
            country="Analysis",
            division=(competition or "Video analysis")[:120],
            category=cat,
            owner_id=user.id,
        )
        db.add(club)
        db.flush()
    team = Team(name=clean, club_id=club.id, owner_id=user.id, category=cat)
    db.add(team)
    db.flush()
    return team


def _scope_query(scope_mode: str, scope_start_second: float, scope_end_second: float) -> str:
    mode = (scope_mode or "auto").strip().lower()
    if mode not in {"auto", "single", "manual", "multiple"}:
        mode = "auto"

    if mode == "manual":
        # P1-289 : « inf » / « nan » (accepté par le champ float) → 0 (vidéo entière), jamais « scope_start=inf ».
        start = float(scope_start_second or 0.0)
        end = float(scope_end_second or 0.0)
        start = max(0.0, start) if math.isfinite(start) else 0.0
        end = max(0.0, end) if math.isfinite(end) else 0.0
        if end and end <= start:
            end = 0.0
    else:
        # Auto/single/multiple always see the complete video. URL timestamps are
        # never interpreted as proof of a match boundary.
        start = 0.0
        end = 0.0

    return urlencode({"scope_mode": mode, "scope_start": f"{start:.3f}", "scope_end": f"{end:.3f}"})


def _youtube_parts_from_form(url: str, extra: str, main_text: str = "") -> list[dict]:
    """Autres liens YouTube du même match (une vidéo par période/partie), un par ligne, après le lien principal.

    Aucun lien supplémentaire : [] (match à une vidéo, comportement inchangé). Liste invalide (lien non YouTube,
    doublon, trop de liens) : 400 et rien n'est créé, pour ne pas décaler la chronologie en silence."""
    extra = (extra or "").strip()
    if main_text:
        # P2-1397 : plusieurs liens dans le champ principal — texte d'origine lu tel quel (libellés « Q2 : » gardés).
        if len(main_text) > 20_000:
            raise HTTPException(status_code=413, detail="Liste de liens trop longue.")
        url = main_text
    elif not extra:
        return []
    if len(extra) > 20_000:
        raise HTTPException(status_code=413, detail="Liste de liens trop longue.")
    from services.youtube_parts import parse_links
    # Plusieurs liens par ligne déjà reconnus par parse_links : seules les virgules collées (« lien1,lien2 ») sont
    # séparées. Avant, chaque espace coupait la ligne : « https://youtu.be/… (partie 2) » (exemple du formulaire) ou
    # « Q2 : https://… » donnait des morceaux « (partie », « 2) », « Q2 » refusés -> 400 (P1-121).
    parts, errors = parse_links(url + "\n" + extra.replace(",", " "))
    if errors:
        raise HTTPException(status_code=400, detail="Liens refusés : " + " ; ".join(errors))
    return parts if len(parts) > 1 else []


def create_flexible_url_analysis(
    request: Request,
    team_name: str = Form(""),
    opponent: str = Form(...),
    category: str = Form("Women"),
    competition: str = Form(""),
    match_date: str = Form(""),
    video_url: str = Form(...),
    input_device: str = Form("desktop"),
    scope_mode: str = Form("auto"),
    scope_start_second: float = Form(0.0),
    scope_end_second: float = Form(0.0),
    extra_video_urls: str = Form(""),
    db: Session = Depends(get_db),
):
    user = _user(request, db)
    url = normalize_video_url(video_url)  # « youtu.be/… » sans https://, lien entouré de texte (P2-56)
    if not url or not is_http_url(url):
        raise HTTPException(status_code=400, detail="Un lien vidéo http/https valide est obligatoire.")
    if truncated_youtube_link(url):  # P2-1590 : lien coupé à l'affichage (« youtu.be/dQw4w9W… ») : autre vidéo, inexistante
        raise HTTPException(status_code=400, detail="Ce lien YouTube semble tronqué (un identifiant de vidéo fait 11 "
                            "caractères) : recopiez le lien complet depuis le bouton « Partager » de YouTube.")
    listing = youtube_listing_reason(url)  # sonde 597 : liste de lecture / chaîne / recherche, aucune vidéo à capturer
    if listing:
        raise HTTPException(status_code=400, detail=listing)
    opponent = (opponent or "").strip()[:160]
    if not opponent:
        raise HTTPException(status_code=400, detail="Le nom de l'adversaire est obligatoire.")

    if input_device not in {"desktop", "phone"}:
        raise HTTPException(status_code=400, detail="Mode d’appareil invalide.")
    # P2-407 : tous les liens collés dans le champ PRINCIPAL (« Q1 lien ; Q2 lien », un par ligne…) : avant, seul le 1er
    # était gardé et les autres parties du match perdues sans le dire. Les suivants passent avant les liens « autres
    # parties » (même ordre que dans le texte ; doublon = 400 comme ailleurs).
    main_links = youtube_links(video_url)
    main_text = "\n".join(line for line in (video_url or "").splitlines() if youtube_links(line))  # lignes sans lien : ignorées
    parts = _youtube_parts_from_form(url, extra_video_urls, main_text if len(main_links) > 1 else "")

    team = _free_team(db, user, team_name, competition, category)
    match = Match(
        owner_id=user.id,
        team_id=team.id,
        opponent=opponent,
        competition=(competition or "")[:160],
        match_date=(match_date or "")[:32],
        video_source="youtube" if youtube_embed(url) else "url",
        video_url=url,
        video_path="",
        status="source_link_saved" if input_device == "phone" else "url_capture_required",
    )
    db.add(match)
    db.commit()
    db.refresh(match)
    if parts:
        from match_stats_models import MatchYoutubeParts
        from services.youtube_parts import dumps
        db.add(MatchYoutubeParts(match_id=match.id, owner_id=user.id, parts_json=dumps(parts)))
        db.commit()

    if input_device == "phone":
        return RedirectResponse(f"/matches/{match.id}/analysis/result", status_code=303)

    query = _scope_query(scope_mode, scope_start_second, scope_end_second)
    if parts:  # match en plusieurs liens : capture de la partie 1 (début connu : 0:00), les suivantes ensuite
        query += "&partie=1"
    return RedirectResponse(f"/matches/{match.id}/analysis/browser-capture?{query}", status_code=303)
