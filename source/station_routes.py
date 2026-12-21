"""Station d'analyse : le logiciel local envoie les RÉSULTATS d'un match au site en ligne (jamais la vidéo).

Site en ligne :
  GET  /station                      clés de station (créer, révoquer) + en mode local : réglages d'envoi
  POST /station/tokens               crée une clé (affichée une seule fois)
  POST /station/tokens/{id}/revoke   révoque une clé
  POST /api/station/import           (Authorization: Bearer <clé>) crée ou met à jour le match de la station

Logiciel local (AQUAMETRIC_LOCAL=1) :
  POST /station/config               adresse du site en ligne + clé (gardées dans settings.json sur ce PC)
  POST /matches/{id}/station/send    envoie codage, feuille de totaux et suivi vidéo du match

Les données envoyées sont validées comme un import (lignes invalides rejetées) ; rien n'est inventé. Les clés
sont stockées hachées (SHA-256) : une clé perdue se révoque et se recrée.
"""
from __future__ import annotations

import hashlib
import json
import os
import secrets
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, select
from sqlalchemy.orm import Mapped, Session, mapped_column
from starlette.concurrency import run_in_threadpool

from db import Base, get_db
from models import Match, User
from services.accords import nb

router = APIRouter()
templates = Jinja2Templates(directory=Path(__file__).resolve().parent / "templates")
from services.rating_labels import heure_fr as _heure_fr  # noqa: E402  (P2-424 : heures à l'heure de Paris)
templates.env.globals["heure_fr"] = _heure_fr
MAX_IMPORT_BYTES = 40 * 1024 * 1024       # résultats (codage + suivi), jamais de vidéo
TOKEN_PREFIX = "aqs_"


class StationToken(Base):
    """Clé personnelle d'une station d'analyse locale (hachée). Table nouvelle (create_all)."""

    __tablename__ = "station_tokens"

    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    label: Mapped[str] = mapped_column(String(80), default="")
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class StationMatchLink(Base):
    """Match en ligne créé par une station : un nouvel envoi du même match local le met à jour."""

    __tablename__ = "station_match_links"

    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    station_key: Mapped[str] = mapped_column(String(120), index=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id"), index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))


def local_mode() -> bool:
    return os.getenv("AQUAMETRIC_LOCAL", "0") == "1"


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _session_user(request: Request, db: Session) -> User:
    uid = request.session.get("user_id")
    user = db.get(User, uid) if uid else None
    if not user:
        raise HTTPException(status_code=401, detail="Connexion requise.")
    return user


def _local_settings_path() -> Path | None:
    raw = os.getenv("AQUAMETRIC_SETTINGS", "")
    return Path(raw) if raw else None


def read_local_settings() -> dict:
    path = _local_settings_path()
    try:
        return json.loads(path.read_text(encoding="utf-8")) if path else {}
    except (OSError, ValueError):
        return {}


def _write_local_settings(update: dict) -> None:
    path = _local_settings_path()
    if not path:
        raise HTTPException(status_code=409, detail="Réglages locaux indisponibles (lancer AquaMetric avec le raccourci).")
    settings = read_local_settings()
    settings.update(update)
    path.write_text(json.dumps(settings, indent=2), encoding="utf-8")


def valid_remote_url(url: str) -> str:
    """https obligatoire (sauf adresse locale de test) ; renvoie l'URL sans / final."""
    url = (url or "").strip().rstrip("/")
    parsed = urlparse(url)
    local_host = parsed.hostname in {"127.0.0.1", "localhost"}
    if parsed.scheme not in {"https", "http"} or not parsed.hostname or (parsed.scheme == "http" and not local_host):
        raise ValueError("Adresse du site en ligne invalide (https://… requis).")
    return url


# --------------------------------------------------------------------------- pages


@router.get("/station", response_class=HTMLResponse)
def station_page(request: Request, db: Session = Depends(get_db)):
    user = _session_user(request, db)
    tokens = db.scalars(select(StationToken).where(StationToken.owner_id == user.id).order_by(StationToken.id.desc())).all()
    settings = read_local_settings() if local_mode() else {}
    return templates.TemplateResponse(request, "station.html", {
        "request": request, "user": user, "app_name": "AquaMetric", "tokens": tokens,
        "new_token": request.session.pop("station_new_token", None), "local": local_mode(),
        "remote_url": settings.get("remote_url", ""), "has_remote_token": bool(settings.get("station_token")),
        "message": request.session.pop("station_message", None),
    })


@router.post("/station/tokens")
def station_create_token(request: Request, label: str = Form(""), db: Session = Depends(get_db)):
    user = _session_user(request, db)
    token = TOKEN_PREFIX + secrets.token_urlsafe(32)
    db.add(StationToken(owner_id=user.id, token_hash=_hash(token), label=(label or "Mon ordinateur").strip()[:80]))
    db.commit()
    request.session["station_new_token"] = token
    return RedirectResponse("/station", status_code=303)


@router.post("/station/tokens/{token_id}/revoke")
def station_revoke_token(token_id: int, request: Request, db: Session = Depends(get_db)):
    user = _session_user(request, db)
    row = db.get(StationToken, token_id)
    if not row or row.owner_id != user.id:
        raise HTTPException(status_code=404)
    row.revoked = True
    db.commit()
    return RedirectResponse("/station", status_code=303)


# --------------------------------------------------------------------------- réception (site en ligne)


def _token_user(request: Request, db: Session) -> User | None:
    """Compte de la clé « Bearer » (None si absente, inconnue ou révoquée). Pas d'exception 401 : le site
    redirige les 401 vers la page de connexion, ce qui n'a pas de sens pour un logiciel."""
    header = request.headers.get("authorization", "")
    token = header[7:].strip() if header.lower().startswith("bearer ") else ""
    row = db.scalar(select(StationToken).where(StationToken.token_hash == _hash(token))) if token else None
    if not row or row.revoked:
        return None
    row.last_used_at = datetime.now(timezone.utc)
    return db.get(User, row.owner_id)


def validate_payload(payload: dict) -> dict:
    """Contrôle du contenu envoyé (ValueError sinon). Codage relu comme un import ; suivi : structure vérifiée."""
    if not isinstance(payload, dict):
        raise ValueError("Contenu illisible.")
    key = str(payload.get("station_key") or "").strip()
    if not key or len(key) > 120:
        raise ValueError("Identifiant du match local manquant.")
    opponent = str(payload.get("opponent") or "").strip()
    if not opponent:
        raise ValueError("Adversaire requis.")
    out = {"station_key": key, "opponent": opponent[:160], "team_name": str(payload.get("team_name") or "")[:160],
           "category": str(payload.get("category") or "")[:40], "competition": str(payload.get("competition") or "")[:160],
           "match_date": str(payload.get("match_date") or "")[:32], "video_url": str(payload.get("video_url") or "")[:500]}
    # Réglages du match local (facultatifs ; absents = réglages du match en ligne inchangés) : sans eux, un match
    # de jeunes (4 x 7) ou un bassin de 25 m pour des hommes serait recalculé faux en ligne.
    from analytics import events as ev
    from analytics.pool import parse_pool_length
    period_s = ev.parse_period_length(payload.get("period_s")) if payload.get("period_s") not in (None, "") else None
    overtime_s = (ev.parse_period_length(payload.get("overtime_s"))
                  if payload.get("overtime_s") not in (None, "", 0) else None)
    if period_s:
        out["settings"] = {"duree_periode": str(period_s), "duree_prolongation": str(overtime_s or "")}
    if "pool_length" in payload:
        length = parse_pool_length(payload.get("pool_length"))
        out.setdefault("settings", {})["longueur_terrain"] = "" if length is None else str(length)
    coding = payload.get("coding") or None
    if coding:
        text = str(coding.get("csv") or "")
        rows, errors = ev.load_events(text, period_s=period_s or ev.PERIOD_S, overtime_s=overtime_s)
        if text.strip() and not rows:
            raise ValueError("Codage illisible : " + "; ".join(errors[:3]))
        out["coding"] = {"csv": text, "events": len(rows), "team_a": str(coding.get("team_a") or "")[:80],
                         "team_b": str(coding.get("team_b") or "")[:80],
                         "category": "hommes" if coding.get("category") == "hommes" else "femmes",
                         "rejected": len(errors)}
    box = payload.get("box_score_csv")
    if box:
        from analytics import box_score
        out["box_score"] = box_score.from_csv(str(box))
    tracking = payload.get("tracking")
    if tracking:
        ok = (isinstance(tracking, dict) and isinstance(tracking.get("frames"), list)
              and isinstance(tracking.get("tracks"), dict) and isinstance(tracking.get("quality"), dict)
              and isinstance(tracking.get("attack"), dict))
        if not ok:
            raise ValueError("Suivi vidéo illisible.")
        out["tracking"] = tracking
    if not any(k in out for k in ("coding", "box_score", "tracking")):
        raise ValueError("Rien à envoyer : ni codage, ni feuille de totaux, ni suivi vidéo.")
    return out


@router.post("/api/station/import")
async def station_import(request: Request, db: Session = Depends(get_db)):
    user = _token_user(request, db)
    if user is None:
        return JSONResponse({"detail": "Clé de station invalide ou révoquée."}, status_code=401)
    body = await request.body()
    if len(body) > MAX_IMPORT_BYTES:
        raise HTTPException(status_code=413, detail="Résultats trop volumineux (la vidéo ne doit pas être envoyée).")
    # P1-828 : lecture et enregistrement (suivi vidéo de plusieurs Mo) dans un fil, jamais sur la boucle d'événements ;
    # un envoi à la fois par compte (deux envois simultanés du même match local ne créent pas deux matchs en ligne).
    return await run_in_threadpool(_station_save, request, db, user, body)


def _station_save(request: Request, db: Session, user: User, body: bytes) -> JSONResponse:
    from services.match_write_lock import match_write_lock
    with match_write_lock("station", user.id):  # sans vider la session : ``last_used_at`` de la clé y est en attente
        return _station_save_locked(request, db, user, body)


def _station_save_locked(request: Request, db: Session, user: User, body: bytes) -> JSONResponse:
    from analytics.csv_safe import load_json
    try:
        data = validate_payload(load_json(body or b"{}"))
    except (ValueError, TypeError, AttributeError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    from match_stats_models import MatchStatCoding, MatchTracking
    from match_stats_routes import _box_score, _coding, _save_box_score, _save_period_settings, _save_pool_length
    from premium_ingest_routes import _resolve_team
    link = db.scalar(select(StationMatchLink).where(StationMatchLink.owner_id == user.id,
                                                    StationMatchLink.station_key == data["station_key"]))
    match = db.get(Match, link.match_id) if link else None
    if match is None or match.owner_id != user.id:
        team = _resolve_team(db, user, None, data["team_name"] or "Mon équipe", data["category"])
        match = Match(owner_id=user.id, team_id=team.id, opponent=data["opponent"], competition=data["competition"],
                      match_date=data["match_date"], video_source="url" if data["video_url"] else "none",
                      video_url=data["video_url"], video_path="", status="station_results")
        db.add(match)
        db.flush()
        if link:
            link.match_id = match.id
        else:
            link = StationMatchLink(owner_id=user.id, station_key=data["station_key"], match_id=match.id)
            db.add(link)
    link.updated_at = datetime.now(timezone.utc)
    now = datetime.now(timezone.utc)
    if "settings" in data:
        _save_period_settings(db, match, user.id, data["settings"])
        _save_pool_length(db, match, user.id, data["settings"])
    if "coding" in data:
        coding = _coding(db, match.id) or MatchStatCoding(match_id=match.id, owner_id=user.id)
        db.add(coding)
        c = data["coding"]
        coding.csv_text, coding.event_count, coding.category = c["csv"], c["events"], c["category"]
        coding.team_a, coding.team_b = c["team_a"], c["team_b"]
        coding.revision = (coding.revision or 0) + 1
        coding.updated_at = now
    if "box_score" in data:
        _save_box_score(db, match, user, data["box_score"])
    if "tracking" in data:
        from analysis_product_routes import UPLOAD_DIR
        folder = UPLOAD_DIR / ".tracking"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"match_{match.id}.json"
        path.write_text(json.dumps(data["tracking"], separators=(",", ":")), encoding="utf-8")
        row = db.scalar(select(MatchTracking).where(MatchTracking.match_id == match.id)) or \
            MatchTracking(match_id=match.id, owner_id=user.id, calibration_json="")
        db.add(row)
        row.status, row.progress, row.result_path, row.updated_at = "done", 100, str(path), now
        row.message = "Suivi calculé sur la station d'analyse locale (vidéo restée sur l'ordinateur)."
    db.commit()
    base = str(request.base_url).rstrip("/")
    return JSONResponse({"ok": True, "match_id": match.id, "url": f"{base}/matches/{match.id}/analysis/result",
                         "events": data.get("coding", {}).get("events", 0),
                         "rejected": data.get("coding", {}).get("rejected", 0),
                         "tracking": "tracking" in data, "box_score_players": len(data.get("box_score") or [])})


# --------------------------------------------------------------------------- envoi (logiciel local)


@router.post("/station/config")
def station_config(request: Request, remote_url: str = Form(""), station_token: str = Form(""),
                   db: Session = Depends(get_db)):
    _session_user(request, db)
    if not local_mode():
        raise HTTPException(status_code=404)
    try:
        update = {"remote_url": valid_remote_url(remote_url)}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if station_token.strip():
        if not station_token.strip().startswith(TOKEN_PREFIX):
            raise HTTPException(status_code=400, detail="Clé de station invalide (elle commence par aqs_).")
        update["station_token"] = station_token.strip()
    _write_local_settings(update)
    request.session["station_message"] = "Réglages d'envoi enregistrés sur cet ordinateur."
    return RedirectResponse("/station", status_code=303)


def build_payload(db: Session, match: Match) -> dict:
    """Résultats du match local à envoyer (codage, feuille de totaux, suivi) — jamais la vidéo."""
    from match_stats_routes import _box_score, _coding
    from tracking_routes import load_tracking
    coding = _coding(db, match.id)
    box = _box_score(db, match.id)
    payload = {"station_key": f"local-{match.id}-{int(match.created_at.timestamp()) if getattr(match, 'created_at', None) else 0}",
               "team_name": getattr(match.team, "name", "") or "", "opponent": match.opponent,
               "category": getattr(match.team, "category", "") or "", "competition": match.competition or "",
               "match_date": match.match_date or "", "video_url": match.video_url or ""}
    from match_stats_models import MatchStatSettings
    from match_stats_routes import pool_length
    local_settings = db.scalar(select(MatchStatSettings).where(MatchStatSettings.match_id == match.id))
    if local_settings and local_settings.period_s:
        payload["period_s"] = int(local_settings.period_s)
        payload["overtime_s"] = int(local_settings.overtime_s or 0)
    length = pool_length(db, match.id)
    if length:
        payload["pool_length"] = length
    if coding and coding.event_count:
        payload["coding"] = {"csv": coding.csv_text, "team_a": coding.team_a, "team_b": coding.team_b,
                             "category": coding.category}
    if box and box.player_count:
        payload["box_score_csv"] = box.csv_text
    tracking = load_tracking(db, match)
    if tracking:
        payload["tracking"] = {k: tracking[k] for k in ("frames", "tracks", "quality", "attack") if k in tracking}
        payload["tracking"]["mi_temps_s"] = tracking.get("mi_temps_s")
        if tracking.get("longueur_m"):
            payload["tracking"]["longueur_m"] = tracking["longueur_m"]
    return payload


@router.post("/matches/{match_id}/station/send")
def station_send(match_id: int, request: Request, db: Session = Depends(get_db)):
    user = _session_user(request, db)
    if not local_mode():
        raise HTTPException(status_code=404)
    match = db.get(Match, match_id)
    if not match or match.owner_id != user.id:
        raise HTTPException(status_code=404)
    settings = read_local_settings()
    if not settings.get("remote_url") or not settings.get("station_token"):
        request.session["station_message"] = "Renseignez d'abord l'adresse du site en ligne et la clé de station."
        return RedirectResponse("/station", status_code=303)
    payload = build_payload(db, match)
    if not any(k in payload for k in ("coding", "box_score_csv", "tracking")):
        request.session["station_message"] = "Ce match n'a encore ni codage, ni feuille de totaux, ni suivi vidéo à envoyer."
        return RedirectResponse("/station", status_code=303)
    import httpx
    try:
        response = httpx.post(settings["remote_url"] + "/api/station/import", json=payload, timeout=120,
                              headers={"Authorization": f"Bearer {settings['station_token']}"})
        result = response.json() if response.headers.get("content-type", "").startswith("application/json") else {}
    except httpx.HTTPError as exc:
        request.session["station_message"] = f"Envoi impossible ({type(exc).__name__}) : vérifiez la connexion et l'adresse."
        return RedirectResponse("/station", status_code=303)
    if response.status_code != 200:
        request.session["station_message"] = f"Le site en ligne a refusé l'envoi : {result.get('detail') or response.status_code}."
    else:
        request.session["station_message"] = (f"Envoyé : {nb(result.get('events', 0), 'événement codé', 'événements codés')}"
                                              + (", suivi vidéo" if result.get("tracking") else "")
                                              + f". Rapport en ligne : {result.get('url', '')}")
    return RedirectResponse("/station", status_code=303)
