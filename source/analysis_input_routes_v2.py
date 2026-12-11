"""Équipes libres pour la création d'analyse (``_free_team``, utilisé par ``analysis_input_routes_v3``).

L'analyse ne dépend pas d'un catalogue d'équipes pré-rempli : un entraîneur saisit deux noms d'équipe quelconques
et une catégorie (hommes / femmes / mixte). Les anciennes routes de création de ce module
(``create_flexible_url_analysis``, ``create_flexible_uploaded_match``), masquées par ``analysis_input_routes_v3`` et
``premium_ingest_routes``, ont été retirées (P3-1).
"""
from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from models import Club, Team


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
