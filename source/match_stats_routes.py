"""Codage statistique d'un match et rapport statistique complet.

  GET  /matches/{id}/codage              page de codage vidéo (raccourcis, carte de tir)
  GET  /api/matches/{id}/codage          codage enregistré (JSON)
  POST /api/matches/{id}/codage          enregistrement (JSON {events, equipes, categorie, revision})
  GET  /matches/{id}/statistiques        rapport statistique HTML
  GET  /matches/{id}/statistiques.csv    export CSV du codage
  POST /matches/{id}/codage/import       import d'un ou plusieurs CSV d'événements (fusion)

Source des données du rapport : le codage s'il existe, sinon les événements vérifiés
déjà saisis dans l'appli (convertis, chronologie approximée et signalée).
"""
from __future__ import annotations

from contextlib import contextmanager
import copy
import csv
import hashlib
import io
import json
import math
import re
import threading
from collections import OrderedDict
from datetime import datetime, timezone
from pathlib import Path

from fastapi import BackgroundTasks, APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from analytics.app_bridge import (COLS, IGNORED_PREFIX, OVERLAP_MARK, MAX_IMPORT_BYTES, MAX_IMPORT_FILES, app_events_to_rows, group_rejections, merge_csv_files, normalize_file_team, normalize_time_column,
                                  parse_venue, team_aliases,
                                  rows_to_csv, validate_payload)
from html import escape
from analytics.csv_safe import load_json, safe_csv_text
from analytics import box_score
from analytics import roster_sheet
from analytics import team_sheet as team_sheet_mod
from analytics.cli import generate_report
from db import get_db
from match_stats_models import (MatchBoxPeriodSheets, MatchDeclaredAcronyms, MatchTeamPeriodSheets, MatchBoxScore, MatchPoolSettings, MatchStatCoding, MatchStatSettings, MatchStatSheetForms, MatchTeamSheet,
                                MatchYoutubeParts, MatchPendingPartInstants)
from services import stats_archive, youtube_parts
from services.accords import nb, pl
from models import Match, User

router = APIRouter()
templates = Jinja2Templates(directory=Path(__file__).resolve().parent / "templates")
MAX_BODY = 2_000_000


# Extensions des fichiers de statistiques lus par l'import (P2-722 : partagé avec POST /matches).
STATS_FILE_EXTENSIONS = frozenset({".csv", ".tsv", ".txt", ".xlsx", ".xlsm", ".xls", ".ods", ".xml", ".json"})

def _owned_match(match_id: int, request: Request, db: Session) -> tuple[User, Match]:
    uid = request.session.get("user_id")
    user = db.get(User, uid) if uid else None
    if not user:
        raise HTTPException(status_code=401, detail="Connexion requise.")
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


def _default_category(match: Match, coding: MatchStatCoding | None) -> str:
    """Bassin du rapport : celui du codage, sinon celui de la catégorie de l'équipe (``analytics.rules``)."""
    if coding and coding.category in ("femmes", "hommes"):
        return coding.category
    return "hommes" if (getattr(match.team, "category", "") or "").strip().lower() == "men" else "femmes"


def _rows(csv_text: str) -> list[dict]:
    return [dict(r) for r in csv.DictReader(io.StringIO(csv_text or ""))]


def _video_running_notice(db: Session, match: Match) -> str:
    """P2-681 : vidéo(s) + fichier(s) de stats importés ensemble (« Analyser sur téléphone » / « Importer et analyser ») :
    l'import redirige vers ce rapport pour montrer les lignes rejetées, mais rien n'y disait que l'analyse vidéo
    tournait encore — le rapport (« Pas assez de données codées ») semblait être tout le résultat. Avis + lien vers la
    page du match, seulement pendant une analyse réellement en cours (même règle que le refus d'un 2ᵉ lancement)."""
    try:
        from video_action_routes import workflow_active
        if not workflow_active(db, match.id):
            return ""
    except Exception:  # noqa: BLE001 — un avis facultatif ne doit jamais casser le rapport
        return ""
    return (f'<div id="videoAnalysisRunning" class="noprint" role="status" style="font:14px system-ui;margin:10px 28px;'
            f'padding:10px 14px;border-radius:10px;border:1px solid #3b82f6;background:rgba(59,130,246,.08)">'
            f'<b>Analyse vidéo en cours.</b> Ce rapport ne contient que les statistiques importées / codées ; les '
            f'candidats repérés dans la vidéo (à vérifier) apparaîtront sur la page du match. '
            f'<a href="/matches/{match.id}/analysis/result">Suivre l\'analyse vidéo</a></div>')


LINK_NOT_ANALYSED = {"source_link_saved", "url_capture_required"}


def _link_not_analysed_notice(db: Session, match: Match) -> str:
    """P2-1476 : lien YouTube + fichier(s) de stats envoyés ensemble (« Analyser sur ordinateur », confirmation
    « créer le match depuis ces fichiers en gardant le lien » acceptée, P2-219) : l'import redirige ici et rien ne
    disait que la vidéo du lien n'était pas encore analysée ni comment lancer la capture (seul « ← Retour au match »
    y menait). Avis + lien vers le partage d'onglet, seulement tant qu'aucune capture n'a été faite (statut du match
    « lien enregistré » / « capture requise », aucun fichier vidéo importé)."""
    if (not (match.video_url or "").strip() or (match.video_path or "").strip()
            or (match.status or "") not in LINK_NOT_ANALYSED):
        return ""
    query = ""
    try:
        if db.scalar(select(MatchYoutubeParts.id).where(MatchYoutubeParts.match_id == match.id)):
            query = "?partie=1"  # match en plusieurs liens : la capture commence par la partie 1
    except Exception:  # noqa: BLE001 — un avis facultatif ne doit jamais casser le rapport
        query = ""
    return (f'<div id="linkNotAnalysed" class="noprint" role="status" style="font:14px system-ui;margin:10px 28px;'
            f'padding:10px 14px;border-radius:10px;border:1px solid #3b82f6;background:rgba(59,130,246,.08)">'
            f'<b>Vidéo du lien pas encore analysée.</b> Ce rapport ne contient que les statistiques importées / codées ; '
            f'le lien est enregistré avec le match (lecteur et « ▶ » sur les actions datées). Pour l\'analyse '
            f'automatique de la vidéo (tableau, candidats à vérifier) : '
            f'<a href="/matches/{match.id}/analysis/browser-capture{query}">Analyser le lien (partage d\'onglet, sur '
            f'ordinateur)</a>.</div>')


def unsaved_coding_notice(db: Session, match: Match) -> str:
    """P2-525 : avis (caché par défaut) « codage non enregistré sur cet appareil » pour le rapport et la page résultat.

    La copie locale de « Coder le match » (``localStorage['aquametric_codage_<id>']``, P2-523 / P3-524) n'était
    proposée qu'en revenant sur la page de codage : le rapport affichait des statistiques sans ces actions sans le
    dire. Le script applique EXACTEMENT la règle de la page de codage (copie modifiée, même liste de liens YouTube,
    plus longue que le codage enregistré ou différente à révision inchangée, copie d'un « Remplacer » abouti ignorée)
    après lecture du codage enregistré (``GET /api/matches/{id}/codage``) ; il n'enregistre et ne restaure rien.
    """
    sig = "" if match.video_path else ",".join(p.get("video_id", "") for p in _youtube_parts(db, match.id))
    import json as _json
    sig_js = _json.dumps(sig).replace("<", "\\u003c")
    mid = int(match.id)
    return (
        f'<div id="unsavedCodingNotice" role="alert" hidden style="font:14px system-ui;margin:10px 0;padding:10px 14px;'
        f'border-radius:10px;border:1px solid #dc2626;background:rgba(220,38,38,.08)"><b>Codage non enregistré sur cet '
        f'appareil :</b> <span data-unsaved-text></span> Ces statistiques ne les comptent pas. '
        f'<a href="/matches/{mid}/codage">Ouvrir « Coder le match » pour le restaurer et l\'enregistrer</a>.</div>'
        "<script>(function(){try{var s=JSON.parse(localStorage.getItem('aquametric_codage_" + str(mid) + "')||'null');"
        f"if(!s||!s.dirty||!Array.isArray(s.ev)||(s.parts||'')!=={sig_js})return;"
        f"fetch('/api/matches/{mid}/codage',{{credentials:'same-origin'}}).then(function(r){{return r.ok?r.json():null}})"
        ".then(function(j){if(!j||!Array.isArray(j.events))return;var n=j.events.length,rev=j.revision;"
        "if(s.replacing&&s.rev!==rev)return;"
        "if(!(s.ev.length>n||(s.rev===rev&&JSON.stringify(s.ev)!==JSON.stringify(j.events))))return;"
        "var el=document.getElementById('unsavedCodingNotice');if(!el)return;"
        "el.querySelector('[data-unsaved-text]').textContent=s.ev.length+(s.ev.length>1?' actions':' action')+' sur cet "
        "appareil contre '+n+' enregistrée'+(n>1?'s':'')+(s.ev.length<=n?' (actions corrigées ou supprimées)':'')+'.';"
        "el.hidden=false}).catch(function(){})}catch(e){}})();</script>")


@router.get("/matches/{match_id}/codage", response_class=HTMLResponse)
def coding_page(match_id: int, request: Request, db: Session = Depends(get_db)):
    _, match = _owned_match(match_id, request, db)
    recal = {} if match.video_path else _recalibrate_pending(db, match, _youtube_parts(db, match.id))  # P2-1400
    coding = _coding(db, match.id)
    a, b = _names(match, coding)
    from analytics.rules import rules_for
    return templates.TemplateResponse(request, "match_coding.html", {
        "recal_notice": _recal_notice(recal),
        "match": match, "team_a": a, "team_b": b,
        "events": _rows(coding.csv_text) if coding else [],
        "revision": coding.revision if coding else 0,
        "category": _default_category(match, coding),
        "period_s": _period_settings(db, match.id)[0],
        "overtime_s": _period_settings(db, match.id)[1] or 0,
        "pool_length": pool_length(db, match.id),
        "men_length": rules_for(match.match_date).men_length_m,  # P1-888
        "video_src": f"/matches/{match.id}/video" if match.video_path else "",
        "youtube_id": _coding_youtube_id(match, db),
        "youtube_parts": [] if match.video_path else _youtube_parts(db, match.id),
        "video_parts": [p for p in _assembled_video_parts(db, match) if p.get("kind") == "fichier"],  # P2-249
        "review": _review_candidates(db, match, a, b),
        "board": _board_for_coding(db, match),
        "timebase_notice": _timebase_notice(db, match, coding),
        "kept_acronyms": sorted((code.upper(), side) for code, side in _remembered_acronyms(db, match.id).items()),  # P2-1330
        "board_longer": _video_diag(db, match, "period_length_contradicted"),  # P2-2574
    })


def _recal_notice(recal: dict) -> str:
    """P2-1400 : phrase de la page de codage sur les instants vidéo recalés / encore en attente."""
    done, waiting, check = recal.get("instants_recales") or 0, recal.get("instants_en_attente") or 0, recal.get("instants_a_verifier") or []
    said = []
    if done:
        said.append(f"{done} {'instant vidéo du fichier importé posé' if done < 2 else 'instants vidéo du fichier importé posés'} "
                    "maintenant que la durée des parties précédentes est relevée (instant dans la partie + début de la partie)")
    if waiting:
        said.append(f"{waiting} {'instant vidéo' if waiting < 2 else 'instants vidéo'} du fichier importé en attente : "
                    f"ouvrir chaque partie dans le lecteur (sa durée est relevée), {'il sera posé' if waiting < 2 else 'ils seront posés'}"
                    + (" — " + " ; ".join(check[:3]) if check else ""))
    return " · ".join(said)


@router.post("/matches/{match_id}/codage/sigles/effacer")
def clear_kept_acronym(match_id: int, request: Request, sigle: str = Form(""), db: Session = Depends(get_db)):
    """P2-1330 : efface un sigle gardé (P2-1320) depuis la page « Coder le match », sans devoir refaire un import ; sigle vide = tous.
    Ne change ni le codage ni les imports déjà faits : seul le choix proposé aux prochains imports est oublié."""
    from services.match_write_lock import match_write_lock
    with match_write_lock("codage", match_id, db):
        _, match = _owned_match(match_id, request, db)
        code = (sigle or "").strip().lower()[:12]
        row = db.scalar(select(MatchDeclaredAcronyms).where(MatchDeclaredAcronyms.match_id == match.id))
        if row is not None:
            kept = _remembered_acronyms(db, match.id)
            if code and code not in kept:
                raise HTTPException(404, detail=f"Aucun choix gardé pour le sigle « {(sigle or '').strip()[:12]} ».")
            kept = {k: v for k, v in kept.items() if code and k != code}
            if kept:
                row.acronyms_json = json.dumps(kept, sort_keys=True)
            else:
                db.delete(row)
            db.commit()
        elif code:
            raise HTTPException(404, detail=f"Aucun choix gardé pour le sigle « {(sigle or '').strip()[:12]} ».")
        return RedirectResponse(f"/matches/{match.id}/codage#keptAcronymsCoding", status_code=303)


MAX_BOARD_READINGS = 20000


def _board_for_coding(db: Session, match: Match) -> list[list]:
    """P2-67 : lectures fiables du tableau [seconde vidéo, période, chrono restant] pour que la page de codage lise
    la période et le chrono à l'instant vidéo (au lieu du chrono qui défile depuis la synchronisation manuelle)."""
    readings = _board_readings(db, match)
    if len(readings) > MAX_BOARD_READINGS:
        step = len(readings) / MAX_BOARD_READINGS
        readings = [readings[int(i * step)] for i in range(MAX_BOARD_READINGS)]
    return [[round(sec, 2), per, clock] for sec, per, clock in readings]


def _review_candidates(db: Session, match: Match, team_a: str, team_b: str) -> dict:
    """Candidats vidéo/IA placés sur la vidéo du match, à revoir pendant le codage (P2-30) ; vide si indisponible."""
    empty = {"rows": [], "total": 0, "truncated": False}
    try:
        from analysis_result_clean_v2 import _linked_auto_actions
        from services.analysis_product import analysis_snapshot
        from services.unified_timeline import review_candidates, unified_timeline
        snapshot = analysis_snapshot(db, match)
        automatic, actions = snapshot.get("automatic") or {}, snapshot.get("video_actions") or {}
        # P1-68 : candidats détectés sur une version antérieure de la vidéo (P1-62/P1-65) = instants peut-être décalés,
        # jamais proposés pour un saut à l'image pendant le codage.
        timeline = unified_timeline(candidates=[] if automatic.get("stale_source") else automatic.get("candidates"),
                                    video_actions=[] if actions.get("stale_source") else actions.get("events"),
                                    auto_actions=_linked_auto_actions(db, match), max_rows=2000)
        return review_candidates(timeline, team_a, team_b)
    except Exception:  # noqa: BLE001 - jamais bloquant pour la page de codage
        import logging
        logging.getLogger(__name__).exception("candidats non chargés pour le codage (match %s)", match.id)
        return empty


def _period_settings(db: Session, match_id: int) -> tuple[int, int | None]:
    """(durée d'une période, durée d'une prolongation ou None) en secondes ; défaut 4 x 8 min."""
    row = db.scalar(select(MatchStatSettings).where(MatchStatSettings.match_id == match_id))
    if not row:
        return 480, None
    return int(row.period_s or 480), (int(row.overtime_s) if row.overtime_s else None)


def _period_length_set(db: Session, match_id: int, observations: list | None = None) -> bool:
    """P2-1522 : durée de période réglée par l'utilisatrice (sinon 8:00 par défaut, seulement supposé).

    P2-2190 : réglage 4 × 8:00 sans prolongation (sélecteur par défaut de « Coder le match », P2-1262) qu'aucun chrono lu
    au tableau au-delà de 7:00 ne confirme (``observations`` de la vidéo) : supposé, comme pour le diagnostic
    (``analysis_product._explicit_period_s``) — sinon un début de période non filmé était dit « 3:00 de jeu » sans
    réserve sur la page Statistiques, alors que la page résultat dit « si les périodes durent 8:00 »."""
    try:
        row = db.scalar(select(MatchStatSettings).where(MatchStatSettings.match_id == match_id))
        if not (row and row.period_s):
            return False
        if observations and int(row.period_s) == 480 and not int(row.overtime_s or 0):
            from services.autonomous_engine import period_length_evidenced
            return period_length_evidenced(observations, 480)
        return True
    except Exception:  # noqa: BLE001 — un avis facultatif ne casse jamais la page
        return False


def _save_period_settings(db: Session, match: Match, owner_id: int, payload: dict) -> None:
    """Enregistre duree_periode / duree_prolongation (minutes ou m:ss) si présentes ; ValueError si invalides."""
    if "duree_periode" not in payload and "duree_prolongation" not in payload:
        return
    from analytics.events import parse_period_length
    period_s = parse_period_length(payload.get("duree_periode")) or 480
    overtime_s = parse_period_length(payload.get("duree_prolongation")) or 0
    row = db.scalar(select(MatchStatSettings).where(MatchStatSettings.match_id == match.id))
    if not row:
        row = MatchStatSettings(match_id=match.id, owner_id=owner_id)
        db.add(row)
    row.period_s, row.overtime_s = period_s, overtime_s
    row.updated_at = datetime.now(timezone.utc)


def pool_length(db: Session, match_id: int) -> float | None:
    """Longueur du terrain réglée pour le match (mètres), ou None (défaut de la catégorie)."""
    row = db.scalar(select(MatchPoolSettings).where(MatchPoolSettings.match_id == match_id))
    return float(row.length_m) if row and row.length_m else None


def match_pool(db: Session, match: Match, category: str | None = None):
    """Bassin du match : catégorie (codage, sinon équipe) + longueur réglée pour le match si elle existe."""
    from analytics.pool import Pool
    from analytics.rules import rules_for
    if category is None:
        category = _default_category(match, _coding(db, match.id))
    # P1-888 : 25 m pour les hommes aussi depuis la saison 2025-2026.
    return Pool.for_category(category, pool_length(db, match.id) or rules_for(match.match_date).pool_length(category))


def _save_pool_length(db: Session, match: Match, owner_id: int, payload: dict) -> None:
    """Enregistre ``longueur_terrain`` (mètres, 20–30) si présente ; vide = retour au défaut ; ValueError si invalide."""
    if "longueur_terrain" not in payload:
        return
    from analytics.pool import parse_pool_length
    length = parse_pool_length(payload.get("longueur_terrain"))
    row = db.scalar(select(MatchPoolSettings).where(MatchPoolSettings.match_id == match.id))
    if length is None:
        if row:
            db.delete(row)
        return
    if not row:
        row = MatchPoolSettings(match_id=match.id, owner_id=owner_id)
        db.add(row)
    row.length_m = length
    row.updated_at = datetime.now(timezone.utc)


def _youtube_row(db: Session, match_id: int) -> MatchYoutubeParts | None:
    return db.scalar(select(MatchYoutubeParts).where(MatchYoutubeParts.match_id == match_id))


def _youtube_parts(db: Session, match_id: int) -> list[dict]:
    row = _youtube_row(db, match_id)
    return youtube_parts.loads(row.parts_json) if row else []


def _coding_youtube_id(match: Match, db: Session | None = None) -> str:
    """Match enregistré par lien YouTube sans fichier importé : codage directement sur le lecteur YouTube."""
    if match.video_path:
        return ""
    parts = _youtube_parts(db, match.id) if db is not None else []
    if parts:
        return parts[0]["video_id"]
    from services.video import youtube_video_id
    return youtube_video_id(getattr(match, "video_url", "") or "")


def youtube_timebase_keys(db: Session, match: Match, coding=None) -> set[str]:
    """P1-318 : actions codées sur le lien YouTube avant l'import du fichier vidéo (instants à vérifier)."""
    try:
        from services.coding_timebase import flagged_keys
        coding = coding if coding is not None else _coding(db, match.id)
        if not coding or not coding.event_count:
            return set()
        return flagged_keys(db, match, coding.csv_text, _video_duration(match, db))
    except Exception:  # signalement facultatif : jamais bloquant
        return set()


def _timebase_notice(db: Session, match: Match, coding=None) -> str:
    from services.coding_timebase import notice_text
    return notice_text(len(youtube_timebase_keys(db, match, coding)))


def _assembled_video_parts(db: Session, match: Match) -> list[dict]:
    """P2-247 / P2-248 : parties (index, décalage, durée, « fichier » ou « partie » YouTube) d'un match en plusieurs
    vidéos ; [] sinon (jamais bloquant)."""
    try:
        from analysis_result_clean_v2 import _timeline_parts
        return _timeline_parts(db, match)
    except Exception:  # noqa: BLE001
        return []


def video_link_prefix(db: Session, match: Match) -> str:
    """Préfixe des liens « revoir à t » (t = instant dans la chronologie du match, secondes).

    Plusieurs liens YouTube : la page du match ne lit que le premier, on passe par ``/video/at`` qui
    ouvre la bonne partie au bon instant. Sinon : lecteur de la page du match (``#t=``)."""
    if not match.video_path and len(_youtube_parts(db, match.id)) > 1:
        return f"/matches/{match.id}/video/at?t="
    return f"/matches/{match.id}#t=" if (match.video_path or match.video_url) else ""


@router.get("/matches/{match_id}/video/at")
def video_at(match_id: int, request: Request, t: float = 0.0, db: Session = Depends(get_db)):
    """Instant de la chronologie du match → partie YouTube et instant dans cette partie (redirection)."""
    _, match = _owned_match(match_id, request, db)
    t = max(0.0, float(t)) if math.isfinite(t) else 0.0  # « inf » / NaN = début (avant : 500 sur inf)
    parts = [] if match.video_path else _youtube_parts(db, match.id)
    if len(parts) > 1:
        found = youtube_parts.locate(parts, t)
        if found is None:
            raise HTTPException(404, detail="Instant hors des parties YouTube calées (ouvrir les parties dans la page de codage).")
        from services.video import timestamped_video_url
        index, local = found
        url = parts[index]["url"]
        if not url.lower().startswith(("http://", "https://")):
            url = f"https://www.youtube.com/watch?v={parts[index]['video_id']}"
        return RedirectResponse(timestamped_video_url(url, local), status_code=303)
    return RedirectResponse(f"/matches/{match.id}#t={t:.1f}", status_code=303)


def _remap_coded_instants(db: Session, match: Match, old_parts: list[dict], new_parts: list[dict],
                          drop_lost: bool) -> str:
    """P1-122 : recale codage (``video_s``) et événements manuels (``Event.second`` > 0) sur la nouvelle liste.

    Renvoie un message de refus (rien n'est modifié) si des instants tomberaient hors de la nouvelle liste et
    que ``drop_lost`` n'est pas demandé ; sinon "" après avoir appliqué les changements (sans commit)."""
    from models import Event
    coding = _coding(db, match.id)
    csv_text = coding.csv_text if coding else ""
    new_csv, moved, lost = youtube_parts.remap_video_seconds(csv_text, old_parts, new_parts, drop_lost=drop_lost)
    events = db.scalars(select(Event).where(Event.match_id == match.id, Event.second > 0)).all()
    plans, lost_events = [], 0
    for event in events:
        value, ok = youtube_parts.remap(old_parts, new_parts, float(event.second))
        if not ok:
            lost_events += 1
            plans.append((event, 0.0))  # force : l'événement reste, sans instant vidéo (0 = non placé)
        elif abs(value - float(event.second)) > 1e-6:
            plans.append((event, value))
    # Analyse Tracking 3D rattachée par un décalage saisi (début du clip dans la chronologie du match) : même règle.
    link = _tactics_link_row(db, match.id)
    link_plan = None
    if link is not None and isinstance(link.offset_s, (int, float)):
        value, ok = youtube_parts.remap(old_parts, new_parts, float(link.offset_s))
        if not ok:
            lost_events += 1
            link_plan = None, True  # force : décalage retiré (plus d'alignement plutôt qu'un faux)
        elif abs(value - float(link.offset_s)) > 1e-6:
            link_plan = value, True
    if (lost or lost_events) and not drop_lost:
        n_lost = lost + lost_events
        return (f"{n_lost} {'instant déjà codé est' if n_lost < 2 else 'instants déjà codés sont'} dans une vidéo retirée de la liste ou dont la "
                "place ne peut pas encore être calée (durée d'une vidéo précédente jamais relevée). Rien n'a été "
                "modifié : ajoutez plutôt la nouvelle vidéo en fin de liste, ou renvoyez avec « force=1 » pour "
                "vider ces instants vidéo du codage (les événements restent, sans instant).")
    if coding and new_csv != csv_text:
        coding.csv_text = new_csv
        coding.revision = (coding.revision or 0) + 1  # un onglet de codage resté ouvert ne réécrit pas les anciens instants
    for event, value in plans:
        event.second = value
    if link_plan is not None:
        link.offset_s = link_plan[0]
    _remap_capture_parts(db, match.id, old_parts, new_parts)
    return ""


def _remap_capture_parts(db: Session, match_id: int, old_parts: list[dict], new_parts: list[dict]) -> None:
    """P1-125 : captures d'onglet par partie recalées sur la nouvelle liste (numéro + décalage de leur vidéo).

    Vidéo retirée = capture détachée (partie 0, analyses conservées mais hors du rapport du match) ; début
    pas encore calé = décalage -1 (recalculé dès que les durées précédentes sont relevées). Ne bloque jamais
    l'enregistrement : ce sont des analyses automatiques, pas du codage."""
    try:
        from match_stats_models import MatchCapturePart
        rows = db.scalars(select(MatchCapturePart).where(MatchCapturePart.match_id == match_id)).all()
    except Exception:
        return
    for row in rows:
        if int(row.part or 0) <= 0:
            continue
        number, offset = youtube_parts.remap_capture(old_parts, new_parts, int(row.part))
        row.part = number
        row.offset_s = -1.0 if offset is None else offset


def _tactics_link_row(db: Session, match_id: int):
    """Rattachement Tracking 3D du match (None si la fonction n'est pas chargée)."""
    try:
        from tracking_routes import _tactics_link
    except Exception:  # module Tracking absent : rien à recaler
        return None
    return _tactics_link(db, match_id)


_DELETE_LOCK = threading.Lock()


@router.post("/matches/{match_id}/supprimer")
def match_delete(match_id: int, request: Request, confirmation: str = Form(""), db: Session = Depends(get_db)):
    """P2-339 : suppression d'un match par son propriétaire (lignes + fichiers propres au match).

    ``confirmation=supprimer`` exigé (le bouton de la liste le joint après une boîte de confirmation) : un envoi sans
    lui ne supprime rien. Refusée (409) pendant une analyse vidéo du match, qui écrirait dans un match disparu."""
    _user, match = _owned_match(match_id, request, db)
    if (confirmation or "").strip().lower() != "supprimer":
        raise HTTPException(status_code=400, detail="Confirmation manquante : le match n'a pas été supprimé.")
    from services.match_deletion import delete_match
    from video_action_routes import workflow_active
    with _DELETE_LOCK:
        if workflow_active(db, match.id):
            raise HTTPException(status_code=409, detail="Une analyse vidéo est en cours pour ce match : "
                                                        "attendez sa fin avant de le supprimer.")
        from tracking_routes import tracking_active
        if tracking_active(db, match.id):
            raise HTTPException(status_code=409, detail="Un suivi vidéo (distances, cartes) est en cours pour ce "
                                                        "match : attendez sa fin avant de le supprimer.")
        from services.match_activity import deleting
        with deleting(match.id) as free:  # P2-345 : fin de capture navigateur et ses tâches de fond
            if not free:
                raise HTTPException(status_code=409, detail="La capture vidéo de ce match est en cours de "
                                                            "finalisation (rapport, vérification) : attendez sa fin "
                                                            "avant de le supprimer.")
            delete_match(db, match)
    return RedirectResponse("/matches?supprime=1", status_code=303)


def _iso_or_empty(value: str) -> str:
    try:
        return datetime.strptime((value or "").strip(), "%Y-%m-%d").date().isoformat()
    except ValueError:
        return ""


def _valid_date(value: str) -> str:
    """Date du formulaire (AAAA-MM-JJ du champ date) ; vide accepté ; toute autre forme refusée."""
    raw = (value or "").strip()
    if not raw:
        return ""
    try:
        return datetime.strptime(raw, "%Y-%m-%d").date().isoformat()
    except ValueError:
        raise HTTPException(status_code=400, detail="Date invalide : utiliser le sélecteur de date (AAAA-MM-JJ).")


@router.get("/matches/{match_id}/modifier", response_class=HTMLResponse)
def match_edit_page(match_id: int, request: Request, db: Session = Depends(get_db)):
    """P2-340 : corriger l'adversaire, la compétition ou la date d'un match après sa création."""
    user, match = _owned_match(match_id, request, db)
    from main import render
    old = (match.match_date or "").strip()
    iso = _iso_or_empty(old)
    # P2-2484 : date lue dans un fichier importé, proposée depuis l'avis d'import (« ?date=2024-10-12 ») : pré-remplie
    # seulement si le match n'a pas de date ; rien n'est enregistré tant que la coach ne valide pas.
    proposed = "" if old else _iso_or_empty(request.query_params.get("date", ""))
    back = "statistiques" if request.query_params.get("retour") == "statistiques" else ""
    return render(request, "match_edit.html", user=user, match=match, iso_date=iso or proposed,
                  legacy_date="" if iso or not old else old, proposed_date=proposed, back=back)


@router.post("/matches/{match_id}/modifier")
def match_edit_save(match_id: int, request: Request, opponent: str = Form(""), competition: str = Form(""),
                    match_date: str = Form(""), retour: str = Form(""), db: Session = Depends(get_db)):
    _user, match = _owned_match(match_id, request, db)
    name = (opponent or "").strip()[:160]
    if not name:
        raise HTTPException(status_code=400, detail="Indiquer l’adversaire.")
    match.opponent = name
    match.competition = (competition or "").strip()[:160]
    new_date = _valid_date(match_date)
    old = (match.match_date or "").strip()
    legacy = bool(old) and not _iso_or_empty(old)  # date d'un autre format (import) : gardée si le champ reste vide
    match.match_date = new_date or (old if legacy else "")
    db.commit()
    if retour == "statistiques":  # P2-2484 : venu de l'avis d'import : retour au rapport (règles recalculées)
        return RedirectResponse(f"/matches/{match.id}/statistiques", status_code=303)
    return RedirectResponse("/matches?modifie=1", status_code=303)


@router.post("/matches/{match_id}/youtube/parts")
def youtube_parts_save(match_id: int, request: Request, links: str = Form(""), force: str = Form(""),
                       db: Session = Depends(get_db)):
    from services.match_write_lock import match_write_lock
    with match_write_lock("youtube_parts", match_id, db):   # P1-355 : double envoi = plus d'erreur 500
        return _youtube_parts_save(match_id, request, links, force, db)


def _youtube_parts_save(match_id: int, request: Request, links: str, force: str, db: Session):
    """Enregistre plusieurs liens YouTube (une vidéo par période/partie) pour un même match, dans l'ordre.

    Aucune vidéo n'est téléchargée. Une liste invalide (lien non YouTube, doublon) n'est pas enregistrée.
    Liste modifiée après codage (P1-122) : chaque instant déjà codé reste sur la même action (même vidéo,
    même instant local) avec le décalage de sa partie dans la nouvelle liste. Instant d'une vidéo retirée
    (ou dont le nouveau décalage est inconnu) : refus 409, sauf ``force=1`` qui vide ces instants du codage.
    """
    user, match = _owned_match(match_id, request, db)
    if len(links) > 20_000:
        raise HTTPException(413, detail="Liste de liens trop longue.")
    parts, errors = youtube_parts.parse_links(links)
    if errors:
        raise HTTPException(400, detail="Liens refusés : " + " ; ".join(errors))
    row = _youtube_row(db, match.id)
    old_parts = youtube_parts.loads(row.parts_json or "[]") if row else []
    if not old_parts and not match.video_path:
        # Un seul lien jusqu'ici : la chronologie codée est celle de la vidéo du match (partie 1, décalage 0).
        from services.video import youtube_video_id
        single = youtube_video_id(getattr(match, "video_url", "") or "")
        old_parts = [{"url": match.video_url, "video_id": single, "duration_s": None}] if single else []
    new_parts = youtube_parts.keep_known_durations(parts, old_parts)
    if not match.video_path and old_parts:
        message = _remap_coded_instants(db, match, old_parts, new_parts, drop_lost=str(force) == "1")
        if message:
            raise HTTPException(409, detail=message)
    if not row:
        row = MatchYoutubeParts(match_id=match.id, owner_id=user.id)
        db.add(row)
    row.parts_json = youtube_parts.dumps(new_parts)
    row.updated_at = datetime.now(timezone.utc)
    if [p.get("video_id") for p in old_parts] != [p.get("video_id") for p in new_parts]:
        # P2-1400 : instants en attente rattachés à un N° de partie de l'ANCIENNE liste : plus sûrs, oubliés.
        from services import pending_part_instants
        pending_part_instants.store(db, match, user.id, [], replace=True)
    if not match.video_path:
        match.video_url = parts[0]["url"]
        if getattr(match, "video_source", None) in (None, "", "none", "url", "youtube"):
            match.video_source = "youtube"
    db.commit()
    return RedirectResponse(f"/matches/{match.id}/codage", status_code=303)


@router.post("/api/matches/{match_id}/youtube/parts/{number}/duration")
async def youtube_part_duration(match_id: int, number: int, request: Request, db: Session = Depends(get_db)):
    """Durée d'une partie relevée par le lecteur YouTube (cale les décalages des parties suivantes)."""
    user, match = _owned_match(match_id, request, db)
    if match.video_path:
        # Fichier vidéo importé : la chronologie est celle du fichier, plus celle des liens (P1-318).
        raise HTTPException(409, detail="Le match a une vidéo importée : la durée des liens YouTube n'est plus relevée.")
    row = _youtube_row(db, match.id)
    parts = youtube_parts.loads(row.parts_json) if row else []
    if not parts and number == 1:
        # P2-221 : lien YouTube unique — sa durée est notée comme une liste d'une seule partie (comportement
        # « lien unique » inchangé partout : les parties ne comptent qu'à partir de 2 liens).
        from services.video import youtube_video_id
        single = youtube_video_id(getattr(match, "video_url", "") or "")
        if single:
            parts = [{"url": match.video_url, "video_id": single, "duration_s": None}]
    if not 1 <= number <= len(parts):
        raise HTTPException(404, detail="Partie inconnue.")
    try:
        payload = load_json((await request.body())[:1000] or b"{}")
    except ValueError:
        raise HTTPException(400, detail="JSON invalide.")
    duration = youtube_parts.valid_duration(payload.get("duration_s") if isinstance(payload, dict) else None)
    if duration is None:
        raise HTTPException(400, detail="Durée invalide (1 s à 6 h).")
    parts[number - 1]["duration_s"] = duration
    if row is None:
        row = MatchYoutubeParts(match_id=match.id, owner_id=user.id)
        db.add(row)
    row.parts_json = youtube_parts.dumps(parts)
    row.updated_at = datetime.now(timezone.utc)
    db.commit()
    answer = {"offsets": youtube_parts.offsets(parts), "parties": len(parts)}
    answer.update(_recalibrate_pending(db, match, parts, payload.get("revision") if isinstance(payload, dict) else None))
    return answer


def _recalibrate_pending(db: Session, match: Match, parts: list, revision=None) -> dict:
    """P2-1400 : instants « partie N » retirés faute de calage (P1-317) posés dès que leur partie est calée.

    ``revision`` : révision du codage tenu par la page (envoyée seulement sans modification en attente). Différente de
    celle enregistrée = la page a des actions non enregistrées : rien n'est changé ici (sinon son prochain envoi serait
    refusé « modifié ailleurs »), les instants restent en attente et sont posés à la prochaine ouverture de la page."""
    from services import pending_part_instants
    if not pending_part_instants.load(db, match.id):
        return {}
    coding = _coding(db, match.id)
    if revision is not None and (not isinstance(revision, int) or coding is None or revision != coding.revision):
        return {"instants_a_recaler": len(pending_part_instants.load(db, match.id))}
    done = pending_part_instants.recalibrate(db, match, parts)
    db.commit()
    out = {"instants_recales": done["recales"], "instants_en_attente": done["en_attente"],
           "instants_a_verifier": done["a_verifier"][:6]}
    if coding is not None:
        out["revision"] = coding.revision
    return out


@router.get("/api/matches/{match_id}/codage")
def coding_get(match_id: int, request: Request, db: Session = Depends(get_db)):
    _, match = _owned_match(match_id, request, db)
    coding = _coding(db, match.id)
    a, b = _names(match, coding)
    period_s, overtime_s = _period_settings(db, match.id)
    return {"events": _rows(coding.csv_text) if coding else [], "equipes": [a, b],
            "revision": coding.revision if coding else 0, "categorie": _default_category(match, coding),
            # P3-490 : prolongation non réglée = "" (« = période » de la page) ; avant, la durée de la période était
            # renvoyée et un aller-retour GET → POST inventait un réglage « prolongations de 8:00 » dans le rapport.
            "duree_periode": period_s / 60, "duree_prolongation": overtime_s / 60 if overtime_s else "",
            "longueur_terrain": pool_length(db, match.id)}


@router.get("/api/matches/{match_id}/codage/tableau")
def coding_board_at(match_id: int, request: Request, s: float, db: Session = Depends(get_db)):
    """P2-1463 : relit le tableau sur la vidéo téléversée autour de l'instant ``s`` (2 images, s − 3 et s + 3) pour la page
    « Coder le match », quand les lectures de l'analyse n'encadrent pas cet instant. Lectures RÉELLES seulement
    ([seconde, période, chrono]) ; la page en déduit période et chrono avec ses règles habituelles (rien d'extrapolé).
    ``lectures`` vide : pas de vidéo téléversée analysée, ou bandeau illisible à cet instant."""
    _, match = _owned_match(match_id, request, db)
    import math
    if not math.isfinite(s) or s < 0:
        raise HTTPException(400, detail="Instant vidéo invalide.")
    reader = _board_reader(db, match)
    if reader is None:
        return {"lectures": [], "disponible": False}
    try:
        got = reader(s, _board_readings(db, match))
    finally:
        reader.close()
    return {"lectures": [[round(sec, 2), per, clock] for sec, per, clock in got], "disponible": True}


@router.post("/api/matches/{match_id}/codage")
async def coding_save(match_id: int, request: Request, db: Session = Depends(get_db)):
    _owned_match(match_id, request, db)
    raw = await request.body()
    if len(raw) > MAX_BODY:
        raise HTTPException(413, detail="Codage trop volumineux.")
    return await run_in_threadpool(_coding_locked, _coding_save, match_id, request, db, raw=raw)


def _coding_save(match_id: int, request: Request, db: Session, *, raw: bytes):
    user, match = _owned_match(match_id, request, db)
    try:
        payload = load_json(raw or b"{}")
        text, parsed, errors, names = validate_payload(payload, *_period_settings(db, match.id))
        _save_period_settings(db, match, user.id, payload)
        _save_pool_length(db, match, user.id, payload)
    except ValueError as exc:
        db.rollback()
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


def _named_by_box(db: Session, match: Match, text: str) -> str:
    """P2-1081 : noms de la feuille par joueuse enregistrée (et de l'effectif importé avec elle) donnés aux joueuses du codage désignées par leur
    seul bonnet, à la lecture (le codage enregistré n'est pas modifié : une feuille seule ne touche pas au codage, P3-524). Avant, effectif +
    feuille ajoutés après les actions, ou importés avant elles : statistiques sans aucun nom, alors qu'importés ensemble chaque joueuse est nommée.
    Un nom écrit dans le codage prime toujours."""
    box = _box_score(db, match.id)
    if not (text and box and box.csv_text):
        return text
    try:
        return roster_sheet.name_coding_csv(text, roster_sheet.names_of_box_rows(box_score.from_csv(box.csv_text)))
    except (ValueError, csv.Error):
        return text


def _stats_source(db: Session, match: Match):
    """(texte CSV des événements, catégorie, bandeau ou None, (nom A, nom B)) : codage s'il existe, sinon
    événements vérifiés de l'appli convertis (chronologie approximée, dite dans le bandeau)."""
    coding = _coding(db, match.id)
    a, b = _names(match, coding)
    banner = None
    if coding and coding.event_count:
        text, category = _named_by_box(db, match, coding.csv_text), coding.category
    else:
        from services.event_evidence import verified_events
        from analytics.app_bridge import complete_period_bounds, even_period_bounds
        verified = verified_events(match.events)
        detected = _detected_period_bounds(db, match)
        bounds, added = complete_period_bounds(detected, verified)
        period_s = _period_settings(db, match.id)[0]
        even = [] if bounds else even_period_bounds(verified, period_s)
        rows = app_events_to_rows(verified, period_bounds=bounds or even, period_s=period_s,
                                  readings=_board_readings(db, match))
        text, category = rows_to_csv(rows), _default_category(match, None)
        timing = (f"périodes reprises des {len(detected)} fenêtres détectées au tableau (candidates), chrono approximé"
                  + (f" ; {added} {'période suivante non détectée, approximée' if added < 2 else 'périodes suivantes non détectées, approximées'} en partageant à parts égales "
                     "la vidéo restante jusqu'au dernier événement" if added else "")
                  if bounds else
                  "périodes approximées en découpant la vidéo, du début au dernier événement, en 4 parts égales"
                  if even else "chronologie approximée par tranches de vidéo de la durée d'une période")
        read = sum(1 for r in rows if r.get("_horloge") == "tableau")
        if rows and read == len(rows):
            timing = "période et chrono lus au tableau à l'instant de chaque événement"
        elif read:
            timing = f"période et chrono lus au tableau pour {read} {'événement' if read < 2 else 'événements'} sur {len(rows)} ; pour les autres, {timing}"
        banner = ("Aucun codage statistique pour ce match : rapport construit à partir des événements vérifiés "
                  f"de l'appli ({timing}, sans position des tirs). "
                  "Ouvrez « Coder le match » pour un rapport complet.") if rows else (
            # P2-216 : ni codage ni événement vérifié — avant, « rapport construit à partir des événements vérifiés
            # (chronologie approximée…) » pour un rapport vide.
            _box_only_banner(db, match, (a, b)) or _team_sheet_banner(db, match, (a, b)) or
            "Aucun codage statistique ni événement vérifié pour ce match : toutes les statistiques ci-dessous sont non "
            "mesurées (« – »). Ouvrez « Coder le match » (codage pendant la lecture de la vidéo) ou importez un fichier "
            "de stats depuis la page du match pour obtenir le rapport.")
    period_s, overtime_s = _period_settings(db, match.id)
    if period_s != 480 or overtime_s:
        rule = (f"Périodes de {period_s // 60}:{period_s % 60:02d}"
                + (f", prolongations de {overtime_s // 60}:{overtime_s % 60:02d}" if overtime_s else "")
                + " (paramètre du codage) : chronologie et temps de jeu calculés sur cette durée.")
        longer = _video_diag(db, match, "period_length_contradicted")
        if longer and longer.get("clock") is not None:  # P2-2575 : durée réglée contredite par le tableau lu (P1-2573)
            from analytics.events import period_label as ev_period_label
            clock = int(longer["clock"])
            rule += (f" À vérifier : le tableau lu par la vidéo affiche {ev_period_label(longer.get('period') or 1)} "
                     f"{clock // 60}:{clock % 60:02d}, plus que cette durée — les périodes durent sans doute plus longtemps "
                     "(durée modifiable dans « Coder le match »).")
        banner = f"{banner} {rule}" if banner else rule
    return text, category, banner, (a, b)


_COMPUTED_CACHE: "OrderedDict" = OrderedDict()
_COMPUTED_CACHE_SIZE = 128
_COMPUTED_LOCK = threading.Lock()


def computed_stats(db: Session, match: Match) -> dict:
    """Statistiques calculées (``analytics.events.compute``) depuis la même source que le rapport statistique.

    P2-294 : la fiche équipe (cumul de saison + effectif codé, jusqu'à 30 matchs) et les fiches joueuses recalculaient
    chaque match à chaque affichage (1,3 s pour 30 matchs ordinaires, 3 à 5 s pour des codages détaillés). Résultat mis
    en cache par contenu : empreinte du texte source + catégorie, bassin, durées, noms ; toute modification du codage
    ou d'un réglage change la clé. Copie profonde rendue.
    """
    from analytics import events as ev
    from analytics.rules import rules_for
    rules = rules_for(match.match_date)
    text, category, _banner, (a, b) = _stats_source(db, match)
    period_s, overtime_s = _period_settings(db, match.id)
    length = pool_length(db, match.id)
    try:  # P1-2600 : durée réglée contredite par le tableau lu : minutes des joueuses non mesurées (tableurs, fiches)
        longer = _video_diag(db, match, "period_length_contradicted")
    except Exception:  # noqa: BLE001 - jamais bloquant pour les statistiques
        longer = None
    key = (hashlib.sha256((text or "").encode("utf-8", "surrogatepass")).hexdigest(), category, repr(length),
           repr(period_s), repr(overtime_s), repr(rules), a, b,
           repr((longer or {}).get("clock")) if isinstance(longer, dict) else "")
    with _COMPUTED_LOCK:
        hit = _COMPUTED_CACHE.get(key)
        if hit is not None:
            _COMPUTED_CACHE.move_to_end(key)
            return copy.deepcopy(hit)
    rows, _errors = ev.load_events(text or "", period_s=period_s, overtime_s=overtime_s)
    stats = ev.compute(rows, match_pool(db, match, category), {"A": a, "B": b}, rules=rules)
    ev.drop_minutes_if_length_contradicted(stats, longer, period_s)  # P1-2600
    with _COMPUTED_LOCK:
        _COMPUTED_CACHE[key] = copy.deepcopy(stats)
        while len(_COMPUTED_CACHE) > _COMPUTED_CACHE_SIZE:
            _COMPUTED_CACHE.popitem(last=False)
    return stats


def _tracking_state_note(db: Session, match: Match) -> str:
    """P2-304 : suivi vidéo lancé mais absent du rapport (en cours, en échec, interrompu, résultat illisible) : dit en
    tête du rapport statistique au lieu de taire les sections de suivi ; rien si aucun suivi n'a été lancé."""
    try:
        from analysis_result_clean_v2 import _tracking_state
        state = _tracking_state(db, match)
    except Exception:  # noqa: BLE001 - jamais bloquant pour le rapport
        return ""
    if not state:
        return ""
    status, message = state.get("status"), (state.get("message") or "").strip().rstrip(".")
    if status in ("queued", "running"):
        return (f"Suivi vidéo en cours ({int(state.get('progress') or 0)} %) : distances, cartes et 3D apparaîtront "
                "ici une fois le suivi terminé.")
    if status == "failed":
        return (f"Suivi vidéo en échec{f' : {message}' if message else ''}. Distances, cartes et 3D absentes de ce "
                "rapport ; relancer depuis « Suivi vidéo ».")
    if status == "done":
        return ("Suivi vidéo terminé mais résultat illisible (fichier absent ou endommagé) : distances, cartes et 3D "
                "absentes de ce rapport ; relancer le suivi.")
    return ""


def build_stats_report(db: Session, match: Match) -> str:
    """Rapport statistique complet (HTML autonome) : codage s'il existe, sinon événements vérifiés ; + feuille de totaux."""
    from analytics.rules import rules_for, rules_note
    coding = _coding(db, match.id)
    text, category, banner, (a, b) = _stats_source(db, match)
    period_s, overtime_s = _period_settings(db, match.id)
    from tracking_routes import load_tracking
    from services.coding_timebase import notice_text, strip_flagged
    flagged = youtube_timebase_keys(db, match, coding)
    tracking = load_tracking(db, match, strip_flagged(coding.csv_text, flagged) if coding and coding.event_count else "",
                             period_bounds=_detected_period_bounds(db, match))
    if flagged:
        banner = f"{banner} {notice_text(len(flagged))}" if banner else notice_text(len(flagged))
    length = pool_length(db, match.id)
    pool = match_pool(db, match, category)
    terrain = (f"Terrain de {pool.length:g} × {pool.width:g} m "
               + ("(longueur réglée pour ce match)." if length else
                  "(défaut de la catégorie ; réglable dans « Coder le match » si le bassin est différent).")
               + " Zones de tir, distances et cartes calculées sur ce terrain.")
    banner = f"{banner} {terrain}" if banner else terrain
    if not overtime_s and text:
        # P2-292 : prolongation codée (période 5+) sans durée réglée : comptée comme une période réglementaire (8 min)
        # — temps en tête, disettes et totaux de temps en dépendent ; avant, rien ne le disait hors « Définitions ».
        from analytics import events as ev
        ot_rows, _ = ev.load_events(text, period_s=period_s)
        extra = [e for e in ot_rows if int(e["periode"]) >= 5 and e.get("situation") != ev.SHOOTOUT]
        if extra:
            from analytics.report import _duree_min
            # P2-820 : temps de jeu et +/- des joueuses comptés sur cette durée aussi (entrées / sorties codées) ; durée
            # probable proposée quand aucune action de prolongation n'est codée plus tôt (jamais appliquée d'office).
            lineup = ", temps de jeu des joueuses" if any(e["type"] == "entree" for e in ot_rows) else ""
            top = max((e["chrono"] for e in extra if e.get("chrono") is not None), default=None)
            guess = int(-(-top // 60)) if top else 0
            hint = (f" Aucune action de prolongation n'est codée au-delà de {int(top // 60)}:{int(top % 60):02d} restant : "
                    f"prolongations de {guess} min ?" if len(extra) >= 5 and guess and guess * 60 < period_s else "")
            banner += (f" Prolongations comptées comme des périodes de {_duree_min(period_s)} : leur durée n'est pas "
                       f"réglée pour ce match (temps en tête{lineup} et périodes sans marquer en dépendent) ; la régler "
                       f"dans « Coder le match ».{hint}")
    if tracking and tracking.get("longueur_m") and abs(float(tracking["longueur_m"]) - pool.length) > 0.01:
        banner += (f" Attention : le suivi vidéo a été calculé sur un terrain de {float(tracking['longueur_m']):g} m ; "
                   "relancez le suivi pour l'aligner sur la longueur actuelle.")
    elif tracking and (tracking.get("quality") or {}).get("longueur_bassin"):
        banner += " " + str(tracking["quality"]["longueur_bassin"])   # P1-635 : longueur réglée suspecte
    if not tracking:
        state_note = _tracking_state_note(db, match)
        if state_note:
            banner = f"{banner} {state_note}" if banner else state_note
    if tracking:
        note = ("Suivi vidéo calibré inclus (occupation, bloc d'équipe, distances par piste anonyme, 3D des tirs codés "
                "avec instant vidéo) : mesures automatiques à vérifier, qualité détaillée en fin de rapport.")
        banner = f"{banner} {note}" if banner else note
        from services.tracking_setup import team_split_note
        split = team_split_note(tracking.get("quality"))
        if split:
            banner = f"{banner} {split}"
    html, errors = generate_report(text, team_names=(a, b), categorie=category, period_s=period_s, overtime_s=overtime_s,
                                   tracking=tracking, pool_length=length, rules=rules_for(match.match_date),
                                   meta={"competition": match.competition or "", "date": match.match_date or "",
                                         "regles_note": rules_note(match.match_date),
                                         "video_link": video_link_prefix(db, match),
                                         "video_parts": _assembled_video_parts(db, match),
                                         "score_feuille": _box_only_score(db, match, text, period_s, overtime_s)
                                         or _team_sheet_only_score(db, match, text, period_s, overtime_s),
                                         "buts_feuille": (_one_sided_sheet_goals(_box_rows(db, match), (a, b))
                                                          or _partial_box_goals_note(db, match, (a, b))),  # P3-2142
                                         "score_feuille_source": _box_only_score_source(db, match),
                                         "score_feuille_doute": _box_score_conceded_doubt(db, match, (a, b)),  # P1-2421
                                         "score_final_importe": _imported_final_score(db, match),
                                         "score_final_importe_detail": _imported_final_uncoded_detail(db, match),  # P2-2710
                                         "tirs_non_marques_rejetes": _rejected_unscored_shots(match, coding),
                                         "bonnets_tirs_rejetes": _rejected_unscored_caps(match, coding),
                                         "buts_rejetes": _rejected_goals(match, coding),  # P3-1620
                                         "buts_periodes_fichiers": _file_period_goals(db, match),  # P2-2726
                                         "fin_video": _video_diag(db, match, "video_end_unfilmed"),  # P2-1468
                                         "debut_video": _video_diag(db, match, "video_start_in_period"),  # P2-1469
                                         "debut_video_suppose": _video_diag(db, match, "assumed_video_start"),  # P2-1880
                                         "trous_video": _video_diag(db, match, "unfilmed_gaps"),  # P2-1474
                                         "parties_capture_courte": _video_diag(db, match, "short_captured_parts"),  # P2-2091
                                         "fichiers_recouvrement": (_video_diag(db, match, "uploaded_overlaps")  # P1-1534
                                                                    or _video_diag(db, match, "youtube_overlaps")),  # P1-1544
                                         "captures_youtube_hors_fichier": _video_diag(  # P2-1547
                                             db, match, "youtube_captures_not_in_file"),
                                         "lectures_tableau": _goal_list_readings(db, match),  # P2-1480
                                         "observations_tableau": _score_observations(db, match),  # P2-1509
                                         "duree_periode_reglee": _period_length_set(db, match.id, _score_observations(db, match)),  # P2-1522, P2-2190
                                         "duree_contredite": _video_diag(db, match, "period_length_contradicted"),  # P1-2590
                                         "cote_equipe_a": _coded_a_side(db, match, (a, b))},  # P2-1512
                                   banner=banner, title=f"{a} – {b} · statistiques", box_rows=_box_rows(db, match),
                                   team_sheet=_team_sheet(db, match))
    from tracking_routes import linked_tactics
    tactics = linked_tactics(db, match)
    if tactics:
        from services.tactics_link import actions_html, section_html
        if tactics["summary"] is not None:
            section = section_html(tactics["summary"], job_title=tactics["title"], job_url=tactics["job_url"],
                                   report_url=tactics["report_url"])
            html = html.replace("</main>", section + "</main>", 1).replace(
                '<a href="#qualite">', '<a href="#tactique">Tactique</a><a href="#qualite">', 1)
        if tactics["actions"]:
            html = html.replace("</main>", actions_html(tactics["actions"], job_url=tactics["job_url"], teams=tactics.get("teams")) + "</main>", 1).replace(
                '<a href="#qualite">', '<a href="#actionsAuto">Actions auto</a><a href="#qualite">', 1)
    check_html = (_coding_rows_not_counted_html(text, errors, (a, b), period_s,  # P1-2163
                                                board_longer=_video_diag(db, match, "period_length_contradicted"))  # P1-2573
                  + _scoreboard_check_html(db, match, coding, (a, b)) + _clock_check_html(db, match, coding, (a, b)))
    if check_html:
        html = html.replace("</header>", check_html + "</header>", 1)
    cmp_box = _box_only_comparison(db, match, text, (a, b), period_s, overtime_s)
    if cmp_box:
        start = html.find('<section id="comparatif">')
        end = html.find('</span></div>', start) + len('</span></div>') if start >= 0 else -1
        if start >= 0 and end > start:  # après la légende des couleurs d'équipe
            html = html[:end] + cmp_box + html[end:]
        points = (box_score.key_points(_box_rows(db, match), {"A": a, "B": b}, masculine=category == "hommes",
                                       goals=_box_own_goals(db, match))
                  if _box_rows(db, match) else team_sheet_mod.key_points(_team_sheet(db, match), {"A": a, "B": b}))
        sheet_only = None if _box_rows(db, match) else _team_sheet(db, match)
        partial_pts = _box_partial_scope(db, match) if points and not sheet_only else ""
        if partial_pts:  # P2-2370 : meilleure buteuse / réussite d'une feuille de période données comme celles du match
            points = list(points)
            points[-1] = points[-1].replace(
                " (Feuille de totaux importée, sans chronologie.)",
                escape(f" (Feuille de totaux importée, sans chronologie ; {partial_pts} : ces points ne valent que pour "
                       "cette partie, pas pour le match entier.)"))
        if points and not sheet_only:  # P1-1214 : points clés (feuille) contredits en silence par le tableau d'équipes
            gaps = ([] if _box_partial_scope(db, match)  # P3-1891 : feuille d'une partie du match, pas comparable
                    else team_sheet_mod.box_gaps(_team_sheet(db, match), _box_rows(db, match), {"A": a, "B": b}))
            if gaps:
                points = list(points) + [escape("Feuille par joueuse et tableau d'équipes importés ne concordent pas (à vérifier, rien "
                                                "n'est corrigé ; points ci-dessus d'après la feuille) — " + " ; ".join(gaps) + ".")]
                html = html.replace('<h3 id="coherence">Contrôles de cohérence</h3>',
                                    '<h3 id="coherence">Contrôles de cohérence</h3><p class="warn" id="coherenceImports">'
                                    + escape("Feuille par joueuse et tableau d'équipes importés : " + " ; ".join(gaps)
                                             + " (à vérifier, rien n'est corrigé). Contrôles ci-dessous : actions codées seulement.")
                                    + ' <a href="#tableauEquipes">Voir le tableau</a></p>', 1)
        per_text = team_sheet_mod.periods_text(sheet_only, {"A": a, "B": b}) if sheet_only else ""
        if per_text:  # P2-1200 : « Dynamique par période » disait seulement « Aucune action codée » alors que le tableau donne le score par période
            html = html.replace('<section id="periodes"><h2>Dynamique par période</h2>',
                                '<section id="periodes"><h2>Dynamique par période</h2><p class="sub" id="periodesTableau">'
                                + escape(per_text) + " (tableau d'équipes importé, tel qu'importé).</p>", 1)
        # P2-1205 : même rappel pour une feuille de totaux par joueuse seule (sommes par équipe des lignes lues).
        totals, source = ((sheet_only, "Tableau d'équipes importé (tel qu'importé, sans chronologie ni joueuses") if sheet_only else
                          (box_score.team_totals(_box_rows(db, match)), "Feuille de totaux importée (somme des lignes de joueuses, "
                                                                        "telle qu'importée, sans chronologie"))
        if not sheet_only:
            html = html.replace('<section id="joueuses"><h2>Statistiques individuelles</h2>',
                                '<section id="joueuses"><h2>Statistiques individuelles</h2><p class="sub" id="joueusesFeuille">Totaux par '
                                'joueuse de la feuille importée (sans chronologie) : voir « Feuille de match importée » en fin de rapport.</p>', 1)
        # P2-1213 : feuille par joueuse + tableau d'équipes : les indicateurs du seul tableau (ex. exclusions) n'étaient rappelés nulle part.
        also = None if sheet_only else _team_sheet(db, match)
        for sid, title, stats in _SHEET_SECTION_STATS:
            note = _team_sheet_section_note(totals, {"A": a, "B": b}, stats, source)
            extra = ""
            if also:
                only = [s_ for s_ in stats if s_ not in totals["A"] and s_ not in totals["B"]]
                extra = _team_sheet_section_note(also, {"A": a, "B": b}, only, "Tableau d'équipes importé aussi, indicateurs absents "
                                                 "de la feuille par joueuse (tel qu'importé, sans chronologie ni joueuses")
            head = f'<section id="{sid}"><h2>{title}</h2>'
            if note and extra:  # phrase finale dite une seule fois (dans la 2e note)
                note = note.replace(" Le contenu ci-dessous ne compte que les actions codées.", "")
            if note:  # P2-1204 : sections tout en « – » / « aucun tir codé » alors que le tableau importé donne tirs, arrêts…
                html = html.replace(head, head + f'<p class="sub" id="{sid}Tableau">' + escape(note) + "</p>", 1)
                head = head + f'<p class="sub" id="{sid}Tableau">' + escape(note) + "</p>"
            if extra:
                html = html.replace(head, head + f'<p class="sub" id="{sid}TableauEquipes">' + escape(extra) + "</p>", 1)
        if points:  # P2-323 : points clés tirés de la feuille seule (avant : « Pas assez de données codées »)
            html = html.replace("<li>Pas assez de données codées.</li>",
                                "".join(f'<li class="box-point">{p}</li>' for p in points), 1)
    sheet = _team_sheet(db, match)
    if sheet:  # P2-507 : tableau de totaux par équipe importé, tel qu'importé, à part des sections du codage
        from analytics.events import load_events, split_shootout
        events, _ = split_shootout(load_events(text or "", period_s=period_s, overtime_s=overtime_s)[0])
        has_shots = any(e["type"] == "tir" for e in events)
        events, scope = _team_sheet_scope(db, match, events)  # P1-1104 : tableau d'une partie du match -> actions de sa période
        coded = ({T: sum(1 for e in events if e["equipe"] == T and e["type"] == "tir" and e.get("issue") == "but")
                  for T in ("A", "B")} if has_shots else None)
        per, halves = sheet.get("periodes") or {}, False
        if not per and sheet.get("mi_temps"):
            per, halves = sheet["mi_temps"], True
        board_notes = _period_sheets_board_checks(db, match, per, {"A": a, "B": b}, halves, source="tableau",  # P2-1566
                                                  other=_box_period_goals_other(db, match, halves),  # P2-2691
                                                  coded=_coded_period_goals(events) if has_shots else None)  # P3-2780
        html = html.replace("</main>", _team_sheet_section(sheet, (a, b), coded, events, scope if has_shots else "",
                                                                  _box_rows(db, match), board_notes,
                                                                  _refilmed_merges(match, coding),
                                                                  # P3-1690 : période du tableau non codée car non filmée / pas encore capturée
                                                                  _end_with_side(db, match, _video_diag(db, match, "video_end_unfilmed")
                                                                                 or _video_end_pending(db, match),
                                                                                 {"A": a, "B": b}) if (per and has_shots) else None,  # P3-2000
                                                                  _unfilmed_pieces(db, match) if (per and has_shots) else None,  # P3-1840
                                                                  _box_partial_with_pending(db, match, sheet, (a, b)),  # P3-1891, P2-2853
                                                                  _box_period_goals_other(db, match, halves) if (per and has_shots) else None,  # P3-1950
                                                                  (_score_observations(db, match), _board_side(db, match, {"A": a, "B": b}))
                                                                  if (per and has_shots) else None,  # P3-2301
                                                                  _rejected_goal_rows(match, coding) if (per and has_shots)
                                                                  else None,  # P2-2670
                                                                  # P2-2681 : but rejeté à l'import qui fait tout l'écart du score
                                                                  (_rejected_goals_whole_gap(match, coding, {
                                                                      T: int(sheet[T]["buts"]) - coded[T] for T in ("A", "B")})
                                                                   or _rejected_goals_partial_gap(match, coding, {  # P3-2711
                                                                      T: int(sheet[T]["buts"]) - coded[T] for T in ("A", "B")}))
                                                                  if coded and all(isinstance(sheet.get(T, {}).get("buts"), int)
                                                                                   for T in ("A", "B")) else "")
                   + "</main>", 1).replace(
            '<a href="#qualite">', '<a href="#tableauEquipes">Tableau d\'équipes</a><a href="#qualite">', 1)
    box_html = _box_score_html(db, match, (a, b), coding.csv_text if coding and coding.event_count else "")
    if box_html:
        html = html.replace("</main>", box_html + "</main>", 1).replace(
            '<a href="#qualite">', '<a href="#feuilleTotaux">Feuille importée</a><a href="#qualite">', 1)
    return html


def _goal_list_readings(db: Session, match: Match) -> list:
    """P2-1480 : lectures fiables du tableau (analyse + relectures gardées, ``_board_readings``) pour situer dans la
    « Liste des buts » un but codé sans instant vidéo ; jamais celles d'une ancienne vidéo (``stale_source``) ; [] sans
    analyse (jamais bloquant)."""
    try:
        from services import analysis_product
        if ((analysis_product.cached_snapshot(db, match) or {}).get("automatic") or {}).get("stale_source"):
            return []
        return _board_readings(db, match)
    except Exception:  # noqa: BLE001 — un lien facultatif ne casse jamais la page
        return []


def _score_observations(db: Session, match: Match) -> list:
    """P2-1509 : lectures du tableau (score + chrono) de l'analyse de la vidéo ACTUELLE (jamais ``stale_source``), pour
    borner le déroulé du score codé au premier but lu absent du codage ; [] sans analyse (jamais bloquant)."""
    try:
        from services import analysis_product
        if ((analysis_product.cached_snapshot(db, match) or {}).get("automatic") or {}).get("stale_source"):
            return []
        return _scoreboard_readings(db, match)
    except Exception:  # noqa: BLE001 — un avis facultatif ne casse jamais la page
        return []


def _coded_a_side(db: Session, match: Match, names: tuple[str, str]) -> str | None:
    """P2-1512 : côté du bandeau (« left » / « right ») de l'équipe A du codage, prouvé par les noms lus sur le bandeau
    (``coded_team_side``, comme P2-1387) ; None sinon (jamais deviné, jamais bloquant)."""
    try:
        from services import analysis_product
        from services.analysis_diagnostics import coded_team_side
        ocr = ((analysis_product.cached_snapshot(db, match) or {}).get("diagnostics") or {}).get("latest_repeated_score")
        return coded_team_side({"A": names[0], "B": names[1]}, ocr)
    except Exception:  # noqa: BLE001
        return None


def _unfilmed_pieces(db: Session, match: Match) -> list:
    """P3-1840 : morceaux absents de la vidéo où le score lu change (``unfilmed_goal_pieces`` du diagnostic) ; [] sinon."""
    try:
        from analytics.app_bridge import unfilmed_goal_pieces
        from services import analysis_product
        return unfilmed_goal_pieces((analysis_product.cached_snapshot(db, match) or {}).get("diagnostics") or {})
    except Exception:  # noqa: BLE001 — un avis facultatif ne casse jamais la page
        return []


def _video_diag(db: Session, match: Match, key: str) -> dict | None:
    """P2-1468 / P2-1469 : vidéo arrêtée (``video_end_unfilmed``) ou commencée (``video_start_in_period``) en cours de
    période, d'après le diagnostic de l'analyse ; None sans analyse ou si la vidéo couvre la période."""
    try:
        from services import analysis_product
        diag = (analysis_product.cached_snapshot(db, match) or {}).get("diagnostics") or {}
        if key == "video_start_in_period" and diag.get("video_start_score"):
            return None  # score déjà marqué avant la vidéo (P2-1461) : le déroulé codé ne part pas de 0–0, rien à borner
        if key in ("video_start_in_period", "assumed_video_start") and (diag.get(key) or {}).get("capture_start"):
            # P2-1920 : capture du lien commencée à son curseur : le début est dans le lien (codable sur son lecteur), pas
            # « non filmé » : rien n'est borné sur cette page… sauf (lacune 650 (2), suite de P3-2100) la part SÛREMENT hors
            # du lien d'un curseur court (0:30 de vidéo avant le curseur, 6:30 de jeu manquant) : non filmée, bornée comme
            # un début de vidéo au chrono le plus haut que le lien peut montrer (``bound_clock``, jamais plus tard).
            from services.analysis_diagnostics import capture_start_outside_link
            out = capture_start_outside_link(diag.get(key))
            if not out:
                return None
            if key == "video_start_in_period":
                return {**out, "clock": out["bound_clock"]}
            return {**out, "clock": out["first_clock"]}
        if key == "video_end_unfilmed" and ((diag.get(key) or {}).get("uncaptured_parts")
                                            or (diag.get(key) or {}).get("capture_short")):  # P3-1733
            # P2-1612 : captures des liens YouTube arrêtées avant les dernières parties : la suite du match est dans ces
            # liens (codable sur leur lecteur), pas « non filmée » : rien n'est borné ni dit non filmé sur cette page.
            return None
        return diag.get(key)
    except Exception:  # noqa: BLE001 — un avis facultatif ne casse jamais la page
        return None


def _end_with_side(db: Session, match: Match, end: dict | None, label: dict) -> dict | None:
    """P3-2000 : ``video_end_unfilmed`` complété par ``a_side`` (côté du bandeau de l'équipe A, seulement quand les noms lus le
    prouvent, ``coded_team_side``) pour comparer le dernier score lu équipe par équipe. Inchangé sinon."""
    if not end or not end.get("score"):
        return end
    try:
        from services import analysis_product
        from services.analysis_diagnostics import coded_team_side
        ocr = ((analysis_product.cached_snapshot(db, match) or {}).get("diagnostics") or {}).get("latest_repeated_score")
        side = coded_team_side(label, ocr)
    except Exception:  # noqa: BLE001 — un avis facultatif ne casse jamais la page
        side = None
    return {**end, "a_side": side} if side else end


def _board_side(db: Session, match: Match, label: dict) -> str | None:
    """P3-2301 : côté du bandeau de l'équipe A (« left » / « right »), seulement quand les noms lus le prouvent ; None sinon."""
    try:
        from services import analysis_product
        from services.analysis_diagnostics import coded_team_side
        ocr = ((analysis_product.cached_snapshot(db, match) or {}).get("diagnostics") or {}).get("latest_repeated_score")
        return coded_team_side(label, ocr)
    except Exception:  # noqa: BLE001 — un avis facultatif ne casse jamais la page
        return None


def _video_end_pending(db: Session, match: Match) -> dict | None:
    """P3-1660 : fin des captures des liens YouTube arrêtées avant les dernières parties (``uncaptured_parts``, écartée
    par ``_video_diag``, P2-1612) : seulement pour dire « pas encore mesurées » dans l'avis des périodes non codées."""
    try:
        from services import analysis_product
        end = ((analysis_product.cached_snapshot(db, match) or {}).get("diagnostics") or {}).get("video_end_unfilmed")
        return end if ((end or {}).get("uncaptured_parts") or (end or {}).get("capture_short")) else None  # P3-1733
    except Exception:  # noqa: BLE001 — un avis facultatif ne casse jamais la page
        return None


def _scoreboard_check_html(db: Session, match: Match, coding: MatchStatCoding | None, names: tuple[str, str]) -> str:
    """P2-63 : score codé (sinon buts de la feuille de totaux) comparé au dernier score relu au tableau par la vidéo.

    Même contrôle que la page résultat (``app_bridge.score_check``) : signal « à vérifier », jamais une correction.
    Rien n'est affiché si le tableau n'a pas été relu de façon répétée ou s'il n'y a ni codage ni feuille.
    """
    from analytics.app_bridge import coding_summary, score_check, unfilmed_goal_pieces
    from analytics.rules import rules_for
    from services.analysis_diagnostics import coded_team_side
    try:
        from services import analysis_product
        snapshot = analysis_product.cached_snapshot(db, match)
    except Exception:
        return ""
    ocr = ((snapshot or {}).get("diagnostics") or {}).get("latest_repeated_score")
    if not ocr:
        return ""
    check = None
    dup_goals = []  # P3-2064 : « 2 buts codés au même instant — doublon probable » (contrôles de cohérence)
    if coding and coding.event_count:
        period_s, overtime_s = _period_settings(db, match.id)
        summary = coding_summary(coding.csv_text, names={"A": names[0], "B": names[1]},
                                 period_s=period_s, overtime_s=overtime_s, pool=match_pool(db, match),
                                 rules=rules_for(match.match_date))
        if summary:
            dup_goals = [str(c) for c in (summary.get("coherence") or []) if "buts codés au même instant" in str(c)]
            diag = (snapshot or {}).get("diagnostics") or {}
            end_score = None
            if diag.get("video_end_unfilmed"):  # P2-1484 : score codé à la fin de la vidéo arrêtée avant la fin du match
                from analytics import events as ev
                from analytics.app_bridge import coded_score_at_video_end
                rows, _errors = ev.load_events(coding.csv_text or "", period_s=period_s, overtime_s=overtime_s)
                end_score = coded_score_at_video_end(rows, diag["video_end_unfilmed"], period_s, overtime_s)
                from analytics.app_bridge import coding_bounded_by_video_end  # P2-1507
                bounded = coding_bounded_by_video_end(rows, diag["video_end_unfilmed"], period_s, overtime_s)
            else:
                bounded = None
            start_coded = None
            if diag.get("video_start_clock"):  # P2-1487
                from analytics import events as ev
                from analytics.app_bridge import coded_score_at_video_start
                rows, _errors = ev.load_events(coding.csv_text or "", period_s=period_s, overtime_s=overtime_s)
                start_coded = coded_score_at_video_start(rows, diag["video_start_clock"], period_s, overtime_s)
            reading_coded = None
            if ocr.get("second") is not None:  # P2-1490 : score codé (instants vidéo) à la dernière lecture du tableau
                from analytics import events as ev
                from analytics.app_bridge import coded_score_at_reading
                rows, _errors = ev.load_events(coding.csv_text or "", period_s=period_s, overtime_s=overtime_s)
                reading_coded = coded_score_at_reading(rows, ocr.get("second"),
                                                       same_seconds=diag.get("latest_same_seconds"))  # P2-1493
            check = score_check(summary["score"], ocr, summary.get("shootout"), summary.get("missing_periods"),
                                a_side=coded_team_side({"A": names[0], "B": names[1]}, ocr),  # P2-577
                                start_score=diag.get("video_start_score"),  # P2-1461
                                later_uncertain=diag.get("later_uncertain_scores"),  # P2-1478
                                end_score=end_score, start_coded=start_coded, reading_coded=reading_coded,
                                video_end_bounded=bounded,
                                unfilmed_pieces=unfilmed_goal_pieces(diag),  # P1-1526
                                capture_short=(diag.get("video_end_unfilmed") or {}).get("capture_short"))  # P3-2191
            try:  # P2-2290 : buts rejetés au dernier import, cause dite (précision facultative : jamais bloquante)
                from analytics.app_bridge import rejected_goals_note
                check = rejected_goals_note(check, summary["score"], ocr,
                                            coded_team_side({"A": names[0], "B": names[1]}, ocr),
                                            _rejected_goals(match, coding), {"A": names[0], "B": names[1]},
                                            board_longer=_rejected_goals_board_longer(db, match, coding))  # P2-2610
            except Exception:  # noqa: BLE001
                pass
    else:
        box = _box_score(db, match.id)
        rows = box_score.from_csv(box.csv_text) if box and box.csv_text else []
        team = _team_sheet(db, match)
        if rows or team:
            # P2-1618 : buts de la feuille par joueuse complétés par le tableau d'équipes (comme le rapport, P0-926) ; tableau
            # d'équipes importé seul : ses buts sont comparés au tableau de score (avant : aucun contrôle, score lu jamais dit).
            goals = _box_goals(db, match)
            # P3-1800 (sonde 620) : feuille par joueuse complétée par le tableau d'équipes, score entièrement celui du tableau :
            # contrôle fait avec les buts par période DU TABLEAU et nommé « tableau d'équipes », comme la page résultat (P3-1773).
            # Avant : « total de la feuille importée (2–1) » puis « Buts de la feuille de P1 : 1–1 », deux fichiers mélangés.
            team_total = bool(rows) and _team_gives_whole_score(rows, goals, team)
            partial = _box_partial_scope(db, match) if rows else ""
            if partial and not team_total and goals == {T: box_score.team_totals(rows)[T].get("buts") for T in ("A", "B")}:
                # P3-2142 : totaux de « Q1.csv » seule comparés au dernier score lu en P2 : « des buts manquent … dans la feuille » — faux
                check = {"status": "partiel",
                         "message": (f"feuille de totaux non contrôlée : {partial} ; ses buts ne sont pas ceux du match entier "
                                     "(rien n'est additionné tant qu'une période manque).")}
            elif goals["A"] is not None and goals["B"] is not None:  # buts absents ≠ zéro : pas de contrôle
                check = score_check(goals, ocr, source="feuille",
                                    a_side=coded_team_side({"A": names[0], "B": names[1]}, ocr),  # P2-577
                                    video_end=((snapshot or {}).get("diagnostics") or {}).get("video_end_unfilmed"),  # P2-1615
                                    sheet_period_goals=_with_coded_goals(_with_other_goals(  # P3-2782
                                        _sheet_period_goals_arg(db, match, box.csv_text) if rows and not team_total
                                        else _team_period_goals_arg(team),  # P3-1617, P3-1720, P3-1800
                                        _team_period_goals_arg(team) if rows and not team_total and not partial
                                        # P2-2852 : feuilles par joueuse de période reçues, en attente (tableau d'équipes contrôlé)
                                        else _pending_period_goals(db, match) if partial and team_total
                                        else None), db, match),  # P2-2674
                                    later_uncertain=((snapshot or {}).get("diagnostics") or {}).get("later_uncertain_scores"),  # P2-1478
                                    team_names={"A": names[0], "B": names[1]})  # P2-2860
                if check and (not rows or team_total):  # P2-1618 : tableau d'équipes seul (ou qui donne le score) : nommé comme tel
                    check = dict(check, message=_team_sheet_wording(str(check.get("message", ""))))
    if not check:
        if (coding and coding.event_count) or _box_score(db, match.id) or _team_sheet(db, match):
            return ""  # codage ou feuille importée sans contrôle possible : rien de plus ici (inchangé)
        return _scoreboard_only_html(ocr, names, (snapshot or {}).get("diagnostics") or {})
    status = escape(str(check.get("status", "")))
    # P3-2064 (sonde 646, deux fichiers qui se recouvrent, même but codé dans les deux avec une joueuse différente) :
    # « le codage donnait déjà 2–1 … but en trop … à vérifier » en haut de la page, le doublon probable seulement dans
    # « Qualité des données » en bas (la page résultat les dit l'un après l'autre). Dit ici aussi quand il y a écart.
    dup_html = (f' <span id="scoreBoardCheckDuplicates">Contrôle de cohérence : {escape(" ".join(dup_goals))}</span>'
                if dup_goals and status == "ecart" else '')
    return (f'<p class="sub{" warn" if status != "concordant" else ""}" id="scoreBoardCheck" data-status="{status}" '
            f'style="margin:8px 0 0">Contrôle avec le tableau de score relu par la vidéo : '
            f'{escape(_p_periods(str(check.get("message", ""))))}{dup_html}</p>')


def _p_periods(text: str) -> str:
    """P3-2613 (sonde 701 `sonde_deux_fichiers.py --trois --duree 8:00`) : le contrôle avec le tableau de la page
    Statistiques disait « morceau absent de la vidéo (Q2 4:30 → fin de Q2 …) », « vidéo arrêtée à Q2 6:18 » (libellés du
    diagnostic vidéo) au milieu d'une page qui dit partout « P2 » : mêmes mots que la page (le texte entre « », lecture
    brute du bandeau ou nom de fichier, n'est pas touché)."""
    import re
    return ''.join(part if part.startswith('«') else re.sub(r'\bQ([1-9])\b', r'P\1', part)
                   for part in re.split(r'(«[^»]*»)', text))


def _scoreboard_only_html(ocr: dict, names: tuple[str, str], diag: dict) -> str:
    """P2-1558 : ni codage ni buts importés, mais tableau de score relu de façon répétée par l'analyse vidéo : la page
    Statistiques disait seulement « buts et score non mesurés », sans le score lu (montré sur la page résultat).
    Observation « à vérifier », jamais un score mesuré : les statistiques restent « – »."""
    from services.analysis_diagnostics import coded_team_side
    try:
        left, right, second = int(ocr["left"]), int(ocr["right"]), float(ocr["second"])
    except (KeyError, TypeError, ValueError):
        return ""
    side = coded_team_side({"A": names[0], "B": names[1]}, ocr)
    if side:
        a, b = (left, right) if side == "left" else (right, left)
        score = f"{names[0]} {a}–{b} {names[1]} (équipes d’après les noms lus sur le bandeau)"
    else:
        score = f"{left}–{right} (gauche–droite du bandeau, équipes à confirmer)"
    when = f"{second:.1f}".replace(".", ",")
    end = diag.get("video_end_unfilmed") or {}
    waiting = end.get("uncaptured_parts") or []
    tail = ((f" Les captures s’arrêtent avant la fin du match (partie{'s' if len(waiting) > 1 else ''} "
             f"{', '.join(str(n) for n in waiting)} du lien pas encore capturée{'s' if len(waiting) > 1 else ''})."
             if waiting else
             f" Les captures s’arrêtent avant la fin du match ({end['capture_short']['txt']})."
             if (end.get("capture_short") or {}).get("txt") else  # P3-1733
             " La vidéo s’arrête avant la fin du match.") if end else "")  # P2-1612
    if diag.get("later_uncertain_scores"):
        tail += " D’autres scores, lus plus tard avec moins de confiance, sont à vérifier sur la page du match."
    return (f'<p class="sub" id="scoreBoardOnly" style="margin:8px 0 0">Score lu au tableau par l’analyse vidéo '
            f'(à vérifier) : dernier score relu {escape(score)} à {escape(diag.get("latest_score_place") or when + " s de la vidéo")} — pas nécessairement le score '
            f'final.{escape(tail)} Ce n’est pas un codage : buts, tireuses et déroulé du score restent non mesurés '
            f'ci-dessous tant que le match n’est pas codé ou qu’une feuille de stats n’est pas importée.</p>')


def _clock_check_html(db: Session, match: Match, coding: MatchStatCoding | None, names: tuple[str, str]) -> str:
    """P1-64 : période/chrono codés comparés au tableau lu par la vidéo à l'instant vidéo de chaque événement codé."""
    if not coding or not coding.event_count:
        return ""
    readings = _scoreboard_readings(db, match)
    if not readings:
        return ""
    from analytics import events as ev
    from analytics.scoreboard_clock import coding_vs_board, usable_readings
    period_s, overtime_s = _period_settings(db, match.id)
    rows, _errors = ev.load_events(coding.csv_text or "", period_s=period_s, overtime_s=overtime_s)
    messages = coding_vs_board(rows, usable_readings(readings), {"A": names[0], "B": names[1]},
                               observations=readings)  # P2-1520
    out = ""
    if messages:
        items = "".join(f"<li>{escape(m)}</li>" for m in messages)
        out = (f'<div class="sub warn" id="clockBoardCheck" style="margin:8px 0 0">Contrôle du chrono codé avec le tableau '
               f'lu par la vidéo :<ul style="margin:4px 0 0">{items}</ul></div>')
    # P2-1385 : chaque but codé comparé au score lu au tableau autour de son instant vidéo.
    from analytics.scoreboard_clock import board_goals_messages, coded_goals_off_capture, coded_goals_vs_board
    from services.analysis_product import _explicit_period_s
    explicit_period_s = _explicit_period_s(db, match, readings)
    goals = (coded_goals_vs_board(rows, readings, {"A": names[0], "B": names[1]}, placed_goals=True,  # P2-1506
                                  period_s=explicit_period_s)  # P3-2131
             + board_goals_messages(rows, readings, {"A": names[0], "B": names[1]}, placed_goals=True,  # P2-1386
                                    period_s=explicit_period_s,  # P2-1528
                                    rejected=_rejected_goal_rows(match, coding))  # P2-2604
             + coded_goals_off_capture(rows, readings, {"A": names[0], "B": names[1]},  # P2-1712
                                       period_s=period_s, overtime_s=overtime_s))
    try:  # P2-1387 : côté du bandeau de l'équipe A prouvé par les noms lus → équipe du but codé contrôlée
        from analytics.scoreboard_clock import coded_goal_team_mismatch
        from services import analysis_product
        from services.analysis_diagnostics import coded_team_side
        ocr = ((analysis_product.cached_snapshot(db, match) or {}).get("diagnostics") or {}).get("latest_repeated_score")
        a_side = coded_team_side({"A": names[0], "B": names[1]}, ocr)
        goals += coded_goal_team_mismatch(rows, readings, a_side, {"A": names[0], "B": names[1]})
    except Exception:
        pass
    if goals:
        items = "".join(f"<li>{escape(m)}</li>" for m in goals)
        out += (f'<div class="sub warn" id="goalBoardCheck" style="margin:8px 0 0">Contrôle des buts codés avec le score '
                f'lu au tableau par la vidéo :<ul style="margin:4px 0 0">{items}</ul></div>')
    return out


# P2-686 : les lignes rejetées d'un import n'étaient montrées qu'UNE fois (résumé retiré de la session à l'affichage) :
# après un rechargement ou un retour plus tard, le rapport ne disait plus que des lignes du fichier manquaient → rapport
# incomplet sans le savoir. Résumé du dernier import gardé à côté des fichiers du match (retiré avec le match).
def _import_log_path(match: Match) -> Path:
    from analysis_product_routes import UPLOAD_DIR
    return Path(UPLOAD_DIR) / ".stats_import" / f"match_{int(match.id)}.json"


_PREVIOUS_IMPORT = "import précédent"


def _score_order_named(text: str, names: tuple[str, str]) -> str:
    """P3-2524 (lacune 690) : « buts codés 2-0 (équipe A en premier) » : l'ordre des équipes du contrôle de la colonne score
    dit avec leurs noms (« Rouen en premier », « équipe B non codée » → « Nice non codée »)."""
    try:
        a, b = (str(n).strip() for n in names)
    except (TypeError, ValueError):
        return text
    if not a or not b or a == b:
        return text
    return (str(text).replace("(équipe A en premier", f"({a} en premier").replace("(équipe B en premier", f"({b} en premier")
            .replace(", équipe A non codée)", f", {a} non codée)").replace(", équipe B non codée)", f", {b} non codée)"))


def _unique_checks(items: list) -> list:
    """P3-2663 (sonde 706 `sonde_un_fichier_pause.py --reimport-after-parts …` : même XML importé puis réimporté, puis
    feuilles et tableaux ajoutés) : « Match.xml : instant vidéo = DÉBUT de chaque clip … » écrit deux fois, mot pour mot,
    dans les points à vérifier. Un même avis (préfixe « import précédent (date) : » mis à part) n'est gardé qu'une fois,
    le premier venu (le plus récent)."""
    import re
    seen, out = set(), []
    for item in items:
        key = re.sub(r"^" + _PREVIOUS_IMPORT + r" \([^)]*\) : ", "", str(item)).strip()
        if key in seen:
            continue
        seen.add(key)
        out.append(item)
    return out


def _carry_previous_checks(summary: dict, prev: dict, at) -> dict:
    """P2-2523 (lacune 690) : « Ajouter » un fichier (ou une feuille de totaux seule) écrasait le journal du dernier import :
    les points à vérifier des fichiers précédents (bonnet nommé « Alice » puis « Zoe », recouvrements entre fichiers),
    leurs instants vidéo retirés et leurs colonnes non lues — lignes toujours dans le codage — n'étaient plus rappelés
    (page Statistiques, rapport exporté, README). Repris, préfixés « import précédent (date) : ». Les écarts de la colonne
    score ne sont repris que si cet import n'ajoute aucune action (sinon les buts codés ont changé : écart périmé)."""
    label = f"{_PREVIOUS_IMPORT} ({at or 'date inconnue'}) : "

    def tag(items):
        return [str(c) if str(c).startswith(_PREVIOUS_IMPORT) else _clip(label + str(c), 900)
                for c in items or [] if str(c).strip()]
    out = dict(summary)
    old_conflicts = tag(prev.get("conflicts"))
    if old_conflicts:
        out["conflicts"] = (list(summary.get("conflicts") or []) + old_conflicts)[:20]
        out["conflict_count"] = int(summary.get("conflict_count") or 0) + len(old_conflicts)
        out["overlap_count"] = int(summary.get("overlap_count") or 0) + sum(OVERLAP_MARK in c for c in old_conflicts)
    for key, limit in (("video_checks", 6), ("ignored_columns", 10)):
        old = tag(prev.get(key))
        if old:
            out[key] = _unique_checks(list(summary.get(key) or []) + old)[:limit]
    try:
        kept = int(summary.get("kept") or 0)
    except (TypeError, ValueError):
        kept = 1
    if not kept and prev.get("score_checks"):
        out["score_checks"] = (list(summary.get("score_checks") or []) + tag(prev.get("score_checks")))[:6]
    return out


def _carry_previous_rejections(match: Match, summary: dict, revision) -> dict:
    """P2-734 : un import qui ne remplace pas le codage (« Ajouter au codage », feuille de totaux seule) écrasait le
    résumé du dernier import : les lignes rejetées de l'import PRÉCÉDENT (jamais comptées) disparaissaient du rappel du
    rapport, et l'avertissement « réussite au tir surestimée » (P1-716) avec elles, alors qu'elles manquent toujours.
    Reprises seulement si le codage n'a pas changé depuis cet import (même révision : rien n'a pu être recodé)."""
    import json
    if revision is None:
        return summary
    try:
        data = json.loads(_import_log_path(match).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return summary
    if not isinstance(data, dict) or data.get("owner_id") != int(match.owner_id) \
            or data.get("team_id") != int(match.team_id or 0) or data.get("revision") != int(revision or 0):
        return summary
    prev = data.get("summary") if isinstance(data.get("summary"), dict) else {}
    summary = _carry_previous_checks(summary, prev, data.get("at"))  # P2-2523
    try:
        prev_count = int(prev.get("error_count") or 0)
    except (TypeError, ValueError):
        return summary
    if prev_count <= 0:
        return summary
    label = f"{_PREVIOUS_IMPORT} ({data.get('at') or 'date inconnue'}) : "
    prev_errors = [str(e) if str(e).startswith(_PREVIOUS_IMPORT) else (label + str(e))[:300]
                   for e in (prev.get("errors") or [])]
    out = dict(summary)
    out["error_count"] = int(summary.get("error_count") or 0) + prev_count
    out["errors"] = (list(summary.get("errors") or []) + prev_errors)[:20]
    out["carried_error_count"] = prev_count
    recode = [r for r in (summary.get("recode") or []) if isinstance(r, dict)]
    out["recode"] = (recode + [r for r in (prev.get("recode") or []) if isinstance(r, dict)])[:20]
    shots = {k: dict(v) for k, v in (summary.get("rejected_shots") or {}).items() if isinstance(v, dict)}
    for team, d in (prev.get("rejected_shots") or {}).items():
        if not isinstance(d, dict):
            continue
        cur = shots.setdefault(team, {"tirs": 0, "non_marques": 0})
        try:
            cur["tirs"] = int(cur.get("tirs") or 0) + int(d.get("tirs") or 0)
            cur["non_marques"] = int(cur.get("non_marques") or 0) + int(d.get("non_marques") or 0)
            if cur.get("buts") or d.get("buts"):  # P3-2171
                cur["buts"] = int(cur.get("buts") or 0) + int(d.get("buts") or 0)
        except (TypeError, ValueError):
            continue
        caps = list(cur.get("bonnets_non_marques") or []) + list(d.get("bonnets_non_marques") or [])
        if caps:
            cur["bonnets_non_marques"] = caps[:14]
    if shots:
        out["rejected_shots"] = shots
    return out


def _previous_recode(match: Match, revision) -> list:
    """P2-2702 : lignes à recoder gardées par le dernier import, reprises par un import « Ajouter » (même règle que
    ``_carry_previous_rejections`` : codage inchangé depuis, même révision) ; [] sinon."""
    import json
    if revision is None:
        return []
    try:
        data = json.loads(_import_log_path(match).read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.get("owner_id") != int(match.owner_id) \
                or data.get("team_id") != int(match.team_id or 0) or data.get("revision") != int(revision or 0):
            return []
        return [r for r in ((data.get("summary") or {}).get("recode") or []) if isinstance(r, dict)]
    except (OSError, ValueError, TypeError, AttributeError):
        return []


_TEAM_SHEET_GAP = re.compile(r"feuille de totaux par équipe \(pas ajoutée aux actions.*?buts de la feuille A (\d+) – (\d+) B, "
                             r"buts codés A (\d+) – (\d+) B : écart pour l'équipe ")


def _team_sheet_conflicts_rejected(conflicts: list, current: list, previous: list) -> list:
    """P2-2702 (reste de P2-2681) : avis d'import « equipes.xlsx : feuille de totaux par équipe … buts de la feuille A 3 – 1 B,
    buts codés A 2 – 1 B : écart pour l'équipe A (but manquant, en trop ou mal attribué ?) » alors que le but manquant a été
    rejeté (chrono invalide…) dans cet import ou à l'import précédent repris par « Ajouter » : dit seulement quand les buts
    rejetés (hors penalty / tirs au but, même action comptée une fois) égalent EXACTEMENT l'écart de chaque équipe (tableau au-
    dessus du codage) ; équipe d'un but rejeté inconnue : rien. Rien n'est corrigé."""
    def goals(rows, tag):
        return [(tag, r) for r in rows or [] if isinstance(r, dict) and r.get("type") == "tir" and r.get("issue") == "but"
                and str(r.get("situation") or "") not in ("penalty", "tir_au_but", "tirs_au_but")]
    seen, count, tags = set(), {"A": 0, "B": 0}, set()
    for tag, r in goals(current, "cur") + goals(previous, "prev"):
        key = (str(r.get("periode")), str(r.get("chrono")), str(r.get("equipe")), str(r.get("joueur")))
        if key in seen:
            continue
        seen.add(key)
        if r.get("equipe") not in ("A", "B"):
            return conflicts
        count[r["equipe"]] += 1
        tags.add(tag)
    if not any(count.values()):
        return conflicts
    out = []
    for c in conflicts or []:
        m = _TEAM_SHEET_GAP.search(c) if isinstance(c, str) else None
        if m and c.endswith(" — à vérifier"):
            sa, sb, ca, cb = (int(x) for x in m.groups())
            gap = {"A": sa - ca, "B": sb - cb}
            if all(gap[T] == count[T] for T in "AB"):
                total = sum(gap.values())
                where = ("dans cet import" if tags == {"cur"} else "à l'import précédent" if tags == {"prev"}
                         else "à l'import (celui-ci et le précédent)")
                who = " et ".join(f"{nb(gap[T], 'but', 'buts')} de l'équipe {T}" for T in "AB" if gap[T])
                c = (c[:-len(" — à vérifier")] + f" — {who} {'rejeté' if total == 1 else 'rejetés'} {where}, "
                     f"{'non compté' if total == 1 else 'non comptés'} (à recoder) : "
                     f"{'il explique' if total == 1 else 'ils expliquent'} cet écart — à vérifier")
            elif all(not count[T] or gap[T] == count[T] for T in "AB"):
                # P3-2741 (lacune 713) : les buts rejetés font exactement l'écart d'UNE équipe, l'autre garde un écart sans
                # but rejeté (sonde `sonde_un_fichier_pause.py --pause 30 --q3-codage … --xlsx classeur-equipes`) : avant, rien
                # n'était dit (règle « tout l'écart »). L'écart de l'autre équipe reste « à vérifier ».
                T = next(T for T in "AB" if count[T])
                where = ("dans cet import" if tags == {"cur"} else "à l'import précédent" if tags == {"prev"}
                         else "à l'import (celui-ci et le précédent)")
                one = count[T] == 1
                c = (c[:-len(" — à vérifier")] + f" — {nb(count[T], 'but', 'buts')} de l'équipe {T} "
                     f"{'rejeté' if one else 'rejetés'} {where}, {'non compté' if one else 'non comptés'} (à recoder) : "
                     f"{'il explique' if one else 'ils expliquent'} l'écart de cette équipe (seulement) — à vérifier")
        out.append(c)
    return out


_TEAM_SHEET_PERIOD_GAP = re.compile(r"(MT(\d) \(P\d–P\d\)|P(\d)) : feuille A (\d+) – (\d+) B, codé A (\d+) – (\d+) B(?: \(P\d sans action codée\))?")


def _team_sheet_conflicts_unfilmed_end(db: Session, match: Match, conflicts: list) -> list:
    """P3-2740 (lacune 713, sonde `sonde_un_fichier_pause.py --pause 30 --q3-codage --feuilles mt-ecart --tableaux mt-ecart --xlsx
    classeur-equipes --duree 7`) : avis d'import « … ; par période — MT1 (P1–P2) : feuille A 3 – 1 B, codé A 2 – 0 B — à vérifier »
    sans rappeler que la fin de MT1 n'est pas filmée (vidéo arrêtée en P2 6:30), alors que les sections Tableau d'équipes / Feuille
    le disent. Même clause que ces sections (``_coded_period_end_unfilmed`` : seulement si le tableau compte plus de buts que le
    codage dans cette période et que le dernier score lu ne l'exclut pas). Rien n'est corrigé."""
    if not any(isinstance(c, str) and "par période — " in c for c in conflicts or []):
        return conflicts
    try:
        from analytics.box_score import _coded_period_end_unfilmed
        video_end = _video_diag(db, match, "video_end_unfilmed") or _video_end_pending(db, match)
        if not video_end:
            return conflicts
        try:
            video_end = _end_with_side(db, match, video_end, dict(zip(("A", "B"), _names(match, _coding(db, match.id)))))
        except Exception:  # noqa: BLE001 — côtés inconnus : règle du total seule
            pass
    except Exception:  # noqa: BLE001 — sans diagnostic vidéo : avis inchangé
        return conflicts

    def add(m):
        halves = bool(m.group(2))
        p = int(m.group(2) or m.group(3))
        sa, sb, ca, cb = (int(m.group(i)) for i in (4, 5, 6, 7))
        lacking = {T for T, s, c in (("A", sa, ca), ("B", sb, cb)) if s > c}
        if not lacking:
            return m.group(0)
        upto = {"A": sa, "B": sb} if p == 1 else None  # cumul du tableau jusqu'à cette période connu seulement pour la 1re
        return m.group(0) + _coded_period_end_unfilmed(video_end, p, halves, f"MT{p}" if halves else f"P{p}", upto, lacking)

    out = []
    for c in conflicts:
        if isinstance(c, str) and "feuille de totaux par équipe" in c and "par période — " in c:
            head, tail = c.split("par période — ", 1)
            c = head + "par période — " + _TEAM_SHEET_PERIOD_GAP.sub(add, tail)
        out.append(c)
    return out


def _remember_import(match: Match, coding, summary: dict, carry_from_revision=None) -> dict:
    import json
    summary = _carry_previous_rejections(match, summary, carry_from_revision)
    try:  # P1-2503 : empreinte de la feuille de totaux enregistrée, pour ne rappeler ses écarts « ligne Total » que tant qu'elle reste celle-ci
        from sqlalchemy.orm import object_session
        _box = _box_score(object_session(match), match.id) if (summary.get("box_checks") or summary.get("box_warnings") or summary.get("ignored_columns")) \
            and object_session(match) else None  # P1-2505 : aussi pour les notes de lecture / points à vérifier de la feuille
        if _box is not None and _box.csv_text:
            summary = {**summary, "box_sha": _text_sha(_box.csv_text)}
    except Exception:  # noqa: BLE001 — sans empreinte, le rappel ultérieur manque seulement
        pass
    try:
        path = _import_log_path(match)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"owner_id": int(match.owner_id), "team_id": int(match.team_id or 0),
                                    "revision": int(getattr(coding, "revision", 0) or 0) if coding else 0,
                                    "at": datetime.now(timezone.utc).strftime("%d/%m/%Y %H:%M UTC"),
                                    "summary": summary}, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass  # le bandeau immédiat (session) reste affiché ; seul le rappel ultérieur manquera
    return summary


def _last_import_rejections(match: Match):
    """(données du dernier import, nombre de lignes rejetées, raisons ≤ 20) ou None s'il n'y a rien à rappeler."""
    import json
    try:
        data = json.loads(_import_log_path(match).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("owner_id") != int(match.owner_id) \
            or data.get("team_id") != int(match.team_id or 0):
        return None
    summary = data.get("summary") if isinstance(data.get("summary"), dict) else {}
    try:
        count = int(summary.get("error_count") or 0)
    except (TypeError, ValueError):
        return None
    if count <= 0:
        return None
    return data, count, [str(e) for e in (summary.get("errors") or [])][:20]


def _recode_query(row: dict) -> str:
    """P2-689 : paramètres de pré-remplissage de la page de codage, seulement pour des valeurs sûres (rien n'est
    deviné : période 1–6 (P2-1182 : 6 = Prol. 2), chrono m:ss, équipe A/B, bonnet 1–14 ; le reste est laissé à saisir)."""
    import re
    from urllib.parse import urlencode
    q = {}
    per = str(row.get("periode") or "").strip()
    if re.fullmatch(r"[1-6]", per) or per == "9":  # P2-1186 : 9 = séance de tirs au but (option « TAB » de la page)
        q["periode"] = per
    chrono = str(row.get("chrono") or "").strip()
    if re.fullmatch(r"\d{1,2}:[0-5]\d", chrono):
        q["chrono"] = chrono
    team = str(row.get("equipe") or "").strip().upper()
    if team in ("A", "B"):
        q["equipe"] = team
    cap = str(row.get("joueur") or "").strip()
    if re.fullmatch(r"\d{1,2}", cap) and 1 <= int(cap) <= 14:
        q["bonnet"] = str(int(cap))
    q["ligne"] = str(row.get("error") or "")[:260]
    return urlencode(q)


def _refilmed_counts(conflicts) -> list:
    """P3-1631 : actions fusionnées à l'import parce que codées dans deux parties vidéo qui se recouvrent (note P1-1541
    « … : même action que … (P1 01:45, exclusion B #9), codée dans deux parties vidéo différentes … »), comptées par type
    et équipe : [{"type", "equipe", "n"}]."""
    import re
    from collections import Counter
    from analytics.app_bridge import REFILMED_MARK
    found = Counter()
    for c in conflicts or []:
        c = str(c)
        if REFILMED_MARK not in c or "codée dans deux parties vidéo" not in c:
            continue
        m = re.search(r"\(P\d+ \d+:\d\d, (\S+) ([AB])(?: #[^)]*)?\)", c.split(REFILMED_MARK, 1)[1])
        if m:
            found[("tir" if m.group(1) == "but" else m.group(1), m.group(2))] += 1
    return [{"type": t, "equipe": e, "n": n} for (t, e), n in sorted(found.items())]


def _refilmed_merges(match: Match, coding) -> dict:
    """P3-1631 : {(type, équipe): n} fusions « passage filmé deux fois » du dernier import, tant que le codage n'a pas
    changé depuis (même révision) ; {} sinon."""
    import json
    if not coding:
        return {}
    try:
        data = json.loads(_import_log_path(match).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict) or data.get("owner_id") != int(match.owner_id) \
            or data.get("team_id") != int(match.team_id or 0) \
            or data.get("revision") != int(getattr(coding, "revision", 0) or 0):
        return {}
    out = {}
    for r in ((data.get("summary") or {}).get("refilmed") or []):
        try:
            if r.get("equipe") in ("A", "B") and int(r.get("n") or 0) > 0:
                out[(str(r.get("type")), r["equipe"])] = int(r["n"])
        except (AttributeError, TypeError, ValueError):
            continue
    return out


def _overlap_team_names(conflicts: list[str], names: tuple[str, str]) -> list[str]:
    """P3-1170 : recouvrement entre fichiers « (P2 01:45, tir A) » : nom de l'équipe au lieu de son code interne."""
    import re
    from analytics.app_bridge import OVERLAP_MARK, REFILMED_MARK
    label = {"A": names[0], "B": names[1]}
    return [re.sub(r"(\(P\d+ \d+:\d\d, \S+ )([AB])((?: #[^)]*)?)\)",
                   lambda m: f"{m.group(1)}{label[m.group(2)]}{m.group(3)})", c)
            if OVERLAP_MARK in c or REFILMED_MARK in c else _sheet_score_names(c, label)
            for c in conflicts]  # P1-1541 : même action filmée deux fois


def _sheet_score_names(note: str, label: dict) -> str:
    """P3-1561 : contrôle d'un tableau / d'une feuille de totaux par équipe contre les buts codés (« buts du tableau
    A 2 – 0 B … écart pour l'équipe A ») : noms des équipes au lieu de leur code interne."""
    import re
    if "de totaux par équipe" not in note:
        return note
    note = re.sub(r"\bA (\d+) – (\d+) B\b", lambda m: f"{label['A']} {m.group(1)} – {m.group(2)} {label['B']}", note)
    note = re.sub(r"\b(\d+ buts?) de l'équipe ([AB])\b", lambda m: f"{m.group(1)} de {label[m.group(2)]}", note)  # P2-2702
    note = re.sub(r"; équipe ([AB]) : ", lambda m: f"; {label[m.group(1)]} : ", note)  # P3-2735
    return re.sub(r"écart pour l'équipe ([AB](?: et [AB])?)\b",
                  lambda m: "écart pour " + " et ".join(label[t] for t in m.group(1).split(" et ")), note)


def _recode_player(value) -> str:
    """P3-1268 : « #MARTIN Léa » — le « # » ne précède qu'un numéro de bonnet ; un nom de joueuse est écrit tel quel."""
    text = str(value or "").strip()
    return f"#{text}" if text.isdecimal() else text


# P2-2462 : lignes rejetées qui ne sont pas des actions (ligne « Total », bloc sous un en-tête répété) : jamais proposées
# « Coder à la main » (avant : lien « Coder à la main : PTotal »).
NOT_AN_ACTION_MARKERS = ("ligne de totaux : non lue", "en-tête répété ligne")


def _recode_links_html(match: Match, recode, names: tuple[str, str] | None = None) -> str:
    """P3-1170 : le libellé montrait le code interne de l'équipe (« P1 2:19 A #10 tir rate ») au lieu de son nom ;
    le lien garde A/B (pré-remplissage de la page de codage)."""
    if not isinstance(recode, list):
        return ""
    from analytics.events import period_label as ev_period_label
    team_label = {"A": names[0], "B": names[1]} if names else {}
    items = []
    for row in recode[:20]:
        if not isinstance(row, dict) or not row.get("error"):
            continue
        per = str(row.get("periode") or "").strip()
        # P2-1186 : période 9 = séance de tirs au but (pas « Prol. 5 ») ; illisible : écrite telle quelle.
        shown = "Tirs au but" if per in ("9", "TAB") else (ev_period_label(per) if per.isdecimal() else f'P{per}')
        label = " ".join(x for x in (shown if per else "", row.get("chrono") or "",
                                     team_label.get(str(row.get("equipe") or "").strip().upper(), row.get("equipe") or ""),
                                     _recode_player(row.get("joueur")),
                                     str(row.get("type") or "").replace("_", " "),
                                     str(row.get("issue") or "").replace("_", " ")) if x)
        items.append(f'<li><a href="/matches/{int(match.id)}/codage?{escape(_recode_query(row))}">'
                     f'Coder à la main : {escape(label[:120] or str(row["error"])[:80])}</a></li>')
    if not items:
        return ""
    return ('<p class="noprint" style="margin:6px 0 0"><b>Coder ces actions à la main</b> (page de codage '
            'pré-remplie : période, chrono, équipe, bonnet ; l\'action reste à choisir) :</p>'
            f'<ul class="noprint">{"".join(items)}</ul>')


def _rejected_shots_html(match: Match, coding, shots) -> str:
    """P1-716 : tirs rejetés au dernier import, dits par équipe. Le rapport annonçait « N lignes rejetées » sans dire que
    des TIRS manquaient : le nombre de tirs, la réussite et le cadrage étaient calculés sans eux, et quand les tirs
    rejetés sont des tirs non marqués (« raté » : arrêté ou hors cadre ?), la réussite au tir affichée était surestimée
    (exemple mesuré : 7 buts sur 12 tirs affichés 70 % au lieu de 58 %)."""
    if not isinstance(shots, dict):
        return ""
    names = dict(zip(("A", "B"), _names(match, coding)))
    total = missed = goals = 0
    parts = []
    for team in ("A", "B", "?"):
        d = shots.get(team)
        if not isinstance(d, dict):
            continue
        try:
            n, m = int(d.get("tirs") or 0), int(d.get("non_marques") or 0)
            g = int(d.get("buts") or 0)  # P3-2171 (absent des résumés plus anciens : 0)
        except (TypeError, ValueError):
            continue
        if n <= 0:
            continue
        total += n
        missed += min(m, n)
        goals += max(0, min(g, n - min(m, n)))
        parts.append(f'{names.get(team, "équipe non reconnue")} {n}')
    if not total:
        return ""
    teams = "cette équipe" if len(parts) == 1 else "ces équipes"
    if goals and goals == total:  # P3-2171 : tous des buts (issue connue) : le score codé est calculé sans eux
        text = (f'Dont {nb(total, "but", "buts")} ({", ".join(parts)}) : score, buts, nombre de tirs et réussite au tir '
                f'de {teams} calculés SANS {"lui" if total == 1 else "eux"} — à recoder (période, chrono).')
        return f'<span id="rejectedShots" style="display:block;margin:6px 0 0"><b>{escape(text)}</b></span>'
    text = (f'Dont {nb(total, "tir", "tirs")} ({", ".join(parts)}) : nombre de tirs, réussite au tir et cadrage de '
            f'{teams} calculés SANS {"lui" if total == 1 else "eux"}')
    if goals:  # P3-2171
        text += f' (dont {nb(goals, "but", "buts")} : score codé calculé sans {"lui" if goals == 1 else "eux"})'
    if missed == total:
        text += (" — ce sont des tirs non marqués : la réussite au tir affichée est SURESTIMÉE tant qu'ils ne sont "
                 "pas recodés avec leur issue (arret, hors_cadre, contre, poteau).")
    elif missed:
        text += (f" — dont {nb(missed, 'tir non marqué', 'tirs non marqués')} : la réussite au tir affichée peut être "
                 "surestimée tant qu'ils ne sont pas recodés avec leur issue.")
    else:
        text += " — à recoder avec leur issue."
    return f'<span id="rejectedShots" style="display:block;margin:6px 0 0"><b>{escape(text)}</b></span>'


def _last_import_text(match: Match) -> str:
    """P2-688 : même rappel en une ligne de texte (README de l'export)."""
    found = _last_import_rejections(match)
    if not found:
        return ""
    data, count, _ = found
    return (f"Dernier import de stats ({data.get('at') or 'date inconnue'}) : "
            f"{_rejected_count_text(data, count)} dans ce rapport (raisons dans rapport_statistique.html)."
            + _rejected_shots_text(data.get("summary", {}).get("rejected_shots")))


def _rejected_unscored_caps(match: Match, coding) -> dict:
    """P1-716 (c) : bonnets des tireuses dont un tir NON marqué a été rejeté au dernier import ({'A': ['6', ...]}),
    mêmes conditions que ``_rejected_unscored_shots`` (codage inchangé depuis l'import)."""
    if not _rejected_unscored_shots(match, coding):
        return {}
    shots = (_last_import_rejections(match)[0].get("summary") or {}).get("rejected_shots") or {}
    out = {}
    for team in ("A", "B"):
        caps = (shots.get(team) or {}).get("bonnets_non_marques") if isinstance(shots.get(team), dict) else None
        if isinstance(caps, list):
            caps = [str(c)[:12] for c in caps if str(c).strip()][:14]
            if caps:
                out[team] = caps
    return out


def _rejected_unscored_shots(match: Match, coding) -> dict:
    """P1-716 (b) : tirs NON marqués rejetés au dernier import, par équipe ({'A': n, 'B': n}), seulement tant que le
    codage n'a pas changé depuis cet import (sinon ils ont pu être recodés : ne pas corriger deux fois la réussite)."""
    found = _last_import_rejections(match)
    if not found or not coding:
        return {}
    data = found[0]
    if data.get("revision") != int(getattr(coding, "revision", 0) or 0):
        return {}
    shots = (data.get("summary") or {}).get("rejected_shots")
    out = {}
    for team in ("A", "B"):
        d = shots.get(team) if isinstance(shots, dict) else None
        try:
            n = min(int(d.get("non_marques") or 0), int(d.get("tirs") or 0)) if isinstance(d, dict) else 0
        except (TypeError, ValueError):
            n = 0
        if n > 0:
            out[team] = n
    return out


def _rejected_goals(match: Match, coding) -> dict:
    """P3-1620 : buts (hors penalty) parmi les lignes rejetées au dernier import, par équipe ({'A': n, 'B': n, '?': n}),
    tant que le codage n'a pas changé depuis cet import (sinon ils ont pu être recodés). Lu dans les lignes à recoder
    gardées avec le résumé (20 au plus : c'est un plancher)."""
    found = _last_import_rejections(match)
    if not found or not coding:
        return {}
    data = found[0]
    if data.get("revision") != int(getattr(coding, "revision", 0) or 0):
        return {}
    out = {}
    for r in (data.get("summary") or {}).get("recode") or []:
        if not isinstance(r, dict) or r.get("type") != "tir" or r.get("issue") != "but" \
                or str(r.get("situation") or "") in ("penalty", "tir_au_but", "tirs_au_but"):
            continue
        team = r.get("equipe") if r.get("equipe") in ("A", "B") else "?"
        out[team] = out.get(team, 0) + 1
    return out


def _rejected_goal_rows(match: Match, coding) -> list:
    """P2-2604 : champs bruts (période, chrono, équipe) des buts (hors penalty / tirs au but) rejetés au dernier import,
    tant que le codage n'a pas changé depuis ; [] sinon. Mêmes règles que ``_rejected_goals``."""
    try:
        found = _last_import_rejections(match)
        if not found or not coding or found[0].get("revision") != int(getattr(coding, "revision", 0) or 0):
            return []
        return [r for r in (found[0].get("summary") or {}).get("recode") or []
                if isinstance(r, dict) and r.get("type") == "tir" and r.get("issue") == "but"
                and str(r.get("situation") or "") not in ("penalty", "tir_au_but", "tirs_au_but")]
    except Exception:  # noqa: BLE001
        return []


def _rejected_goals_board_longer(db, match: Match, coding) -> str:
    """P2-2610 (lacune 700) : « P2 7:44 » quand TOUS les buts rejetés au dernier import le sont pour « chrono invalide
    (période de …) » et que le tableau lu par la vidéo affiche un chrono plus long que la durée réglée (P1-2573) ; "" sinon."""
    try:
        rows = _rejected_goal_rows(match, coding)
        if not rows or not all("chrono invalide (période de" in str(r.get("error") or "") for r in rows):
            return ""
        found = _video_diag(db, match, "period_length_contradicted")
        if not found or found.get("clock") is None:
            return ""
        from analytics.events import period_label as ev_period_label
        clock = int(found["clock"])
        return f'{ev_period_label(found.get("period") or 1)} {clock // 60}:{clock % 60:02d}'
    except Exception:  # noqa: BLE001
        return ""


def _rejected_shots_text(shots) -> str:
    """P1-716 : même avertissement en texte (README de l'export)."""
    try:
        total = sum(int(d.get("tirs") or 0) for d in shots.values() if isinstance(d, dict))
    except (AttributeError, TypeError, ValueError):
        return ""
    if total <= 0:
        return ""
    try:  # P3-2171 : buts rejetés (issue connue) : score codé calculé sans eux
        goals = sum(int(d.get("buts") or 0) for d in shots.values() if isinstance(d, dict))
    except (TypeError, ValueError):
        goals = 0
    if goals and goals >= total:
        return (f" Dont {nb(total, 'but', 'buts')} : score, buts, nombre de tirs et réussite au tir calculés sans "
                f"{'lui' if total == 1 else 'eux'} (à recoder).")
    return (f" Dont {nb(total, 'tir', 'tirs')} : nombre de tirs, réussite au tir et cadrage calculés sans "
            f"{'lui' if total == 1 else 'eux'}"
            + (f" (dont {nb(goals, 'but', 'buts')} : score codé calculé sans {'lui' if goals == 1 else 'eux'})" if goals else '')
            + " (réussite surestimée si ce sont des tirs non marqués).")


def _carried_rejections(data: dict, count: int) -> int:
    """P3-2130 : lignes du rappel reprises d'un import PRÉCÉDENT (P2-734), 0..count ; 0 si inconnu."""
    try:
        carried = int(((data or {}).get("summary") or {}).get("carried_error_count") or 0)
    except (AttributeError, TypeError, ValueError):
        return 0
    return carried if 0 < carried <= count else 0


def _rejected_count_text(data: dict, count: int) -> str:
    """P3-2130 : « 1 ligne ou fichier rejeté, non compté » disait le DERNIER import fautif alors que la ligne avait été
    rejetée à l'import précédent (dernier import sans rejet, ex. « Dater les actions » ou feuille ajoutée) :
    « 1 ligne ou fichier rejeté à l'import précédent, toujours non compté » ; mélange : « (dont 1 à l'import précédent) »."""
    carried = _carried_rejections(data, count)
    base = f'{count} {pl(count, "ligne ou fichier rejeté", "lignes ou fichiers rejetés")}'
    if carried and carried == count:
        return f'{base} à l\'import précédent, toujours {pl(count, "non compté", "non comptés")}'
    tail = f' (dont {carried} à l\'import précédent)' if carried else ''
    return (f'{base}, {pl(count, "non compté", "non comptés")}{tail}'
            + _rejected_twice_text((data or {}).get("summary") if isinstance(data, dict) else None, count))  # P3-2704


def _board_longer_rejection_html(db, match: Match, errors) -> str:
    """P1-2573 (sonde 697) : ligne rejetée « chrono invalide (période de 7:00) » alors que le tableau lu par la vidéo
    affiche « Q2 7:48 » : la ligne n'est sans doute pas fausse, c'est la durée réglée du match qui l'est (« Coder à la
    main : P2 7:20 » serait refusé de même). Dit, rien n'est changé."""
    if not any("chrono invalide (période de" in str(e) for e in errors or []):
        return ""
    found = _video_diag(db, match, "period_length_contradicted")
    if not found or found.get("clock") is None:
        return ""
    from analytics.events import period_label as ev_period_label
    clock = int(found["clock"])
    return (f'<li id="boardLongerHint">Le tableau lu par la vidéo affiche {escape(ev_period_label(found.get("period") or 1))} '
            f'{clock // 60}:{clock % 60:02d} : les périodes de ce match durent sans doute plus que la durée réglée — vérifier '
            f'la durée du match (Modifier) avant de corriger ou recoder ces chronos.</li>')


def _last_import_html(match: Match, coding, db=None) -> str:
    """Rappel persistant des lignes rejetées au dernier import (rien si aucune ligne rejetée).
    P2-688 : plus « noprint » : un rapport imprimé ou exporté doit aussi dire que des lignes manquent (replié, seul le
    résumé s'imprime)."""
    found = _last_import_rejections(match)
    if not found:
        return ""
    data, count, errors = found
    recode_html = _recode_links_html(match, data.get("summary", {}).get("recode"), _names(match, coding))
    lines = "".join(f"<li>{escape(e)}</li>" for e in errors)
    if db is not None:
        lines += _board_longer_rejection_html(db, match, errors)  # P1-2573
    more = count - len(errors)
    revision = int(getattr(coding, "revision", 0) or 0) if coding else 0
    changed = (' Le codage a été modifié depuis : vérifier si ces lignes ont été recodées.'
               if data.get("revision") != revision else '')
    return (f'<details id="lastImportRejections" style="font:14px system-ui;margin:10px 28px;'
            f'padding:8px 14px;border-radius:10px;border:1px solid #f59e0b;background:rgba(245,158,11,.08)">'
            f'<summary style="cursor:pointer"><b>Dernier import ({escape(str(data.get("at") or ""))}) :</b> '
            f'{escape(_rejected_count_text(data, count))} dans ce rapport.'
            f'{_rejected_shots_html(match, coding, data.get("summary", {}).get("rejected_shots"))}</summary>'
            f'<p style="margin:6px 0 0">Corriger ces lignes dans le fichier puis le réimporter, ou les coder à la '
            f'main.{changed}</p>'
            f'{"<ul>" + lines + "</ul>" if lines else ""}'
            + (f'<p>… et {nb(more, "autre", "autres")}.</p>' if more > 0 else '') + recode_html + '</details>')


def _last_import_score_checks(match: Match, coding) -> tuple[str, list[str]]:
    """P1-2502 (sonde 690) : écarts entre la colonne « score » d'un fichier importé et les buts codés (P1-53 : « colonne score :
    P2 06:30 « 3-0 » dans le fichier, buts codés 2-0 … à vérifier ») : dits UNE fois, sur la page d'import, puis perdus — la page
    Statistiques rouverte, rapport_statistique.html et le README du dossier n'en disaient plus rien. Rappelés tant que le
    codage est celui de cet import (révision inchangée) : (date de l'import, écarts) ; ('', []) sinon."""
    import json
    try:
        data = json.loads(_import_log_path(match).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "", []
    if not isinstance(data, dict) or data.get("owner_id") != int(match.owner_id) \
            or data.get("team_id") != int(match.team_id or 0) or not coding \
            or data.get("revision") != int(getattr(coding, "revision", 0) or 0):
        return "", []
    summary = data.get("summary") if isinstance(data.get("summary"), dict) else {}
    checks = [str(c).strip() for c in (summary.get("score_checks") or []) if str(c).strip()][:6]
    return str(data.get("at") or ""), checks


def _last_import_file_checks(match: Match, coding) -> tuple[list[str], list[str]]:
    """P1-2504 (sonde 690) : « Points à vérifier dans les fichiers » (bonnet nommé « Alice » puis « Zoe », instant vidéo = début
    de clip…) et recouvrements entre fichiers (deux lignes gardées, même instant) du dernier import : perdus après la page
    d'import, comme P1-2502. Mêmes conditions (codage de cet import) : (points, recouvrements)."""
    import json
    try:
        data = json.loads(_import_log_path(match).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return [], []
    if not isinstance(data, dict) or data.get("owner_id") != int(match.owner_id) \
            or data.get("team_id") != int(match.team_id or 0) or not coding \
            or data.get("revision") != int(getattr(coding, "revision", 0) or 0):
        return [], []
    summary = data.get("summary") if isinstance(data.get("summary"), dict) else {}
    conflicts = [str(c).strip() for c in (summary.get("conflicts") or []) if str(c).strip()]
    # P2-2507 : « Instants vidéo retirés » (lien vidéo retiré, événement gardé et compté) rappelés avec les points à vérifier
    video = [str(c).strip() for c in (summary.get("video_checks") or []) if str(c).strip()][:6]
    return (_unique_checks([c for c in conflicts if OVERLAP_MARK not in c])[:8] + _unique_checks(video),  # P3-2663
            _unique_checks([c for c in conflicts if OVERLAP_MARK in c])[:8])


def _text_sha(text: str) -> str:
    import hashlib
    return hashlib.sha256(str(text or "").encode("utf-8")).hexdigest()[:20]


def _last_import_box_checks(db: Session, match: Match) -> tuple[str, list[str]]:
    """P1-2503 (sonde 690) : écarts entre la ligne « Total » d'une feuille de totaux importée et la somme de ses lignes de joueuses
    (« Rouen : buts 5 sur la ligne Total, 3 dans les lignes lues … à vérifier ») : dits une fois sur la page d'import, puis perdus
    (page Statistiques rouverte, rapport exporté, README : « 3 buts » sans réserve). Rappelés tant que la feuille enregistrée
    est celle de cet import (empreinte ``box_sha``) : (date, écarts) ; ('', []) sinon."""
    import json
    try:
        data = json.loads(_import_log_path(match).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "", []
    if not isinstance(data, dict) or data.get("owner_id") != int(match.owner_id) \
            or data.get("team_id") != int(match.team_id or 0):
        return "", []
    summary = data.get("summary") if isinstance(data.get("summary"), dict) else {}
    box = _box_score(db, match.id)
    if not summary.get("box_sha") or not box or not box.csv_text or _text_sha(box.csv_text) != summary.get("box_sha"):
        return "", []
    return str(data.get("at") or ""), [str(c).strip() for c in (summary.get("box_checks") or []) if str(c).strip()][:6]


def _last_import_box_warnings(db: Session, match: Match) -> list[str]:
    """P1-2505 (sonde 690) : « Feuille de totaux : notes de lecture et points à vérifier » du dernier import (« Rouen : 2 joueuses
    désignées par leur nom seul (f1.csv) et 2 par leur bonnet seul (f2.csv) — si ce sont les mêmes joueuses, elles sont comptées
    deux fois ») : perdus après la page d'import comme P1-2503 ; mêmes conditions (feuille enregistrée inchangée). Les dates de
    fichier (P1-2485) sont déjà dites dans les points à vérifier du rapport : pas répétées."""
    import json
    try:
        data = json.loads(_import_log_path(match).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(data, dict) or data.get("owner_id") != int(match.owner_id) \
            or data.get("team_id") != int(match.team_id or 0):
        return []
    summary = data.get("summary") if isinstance(data.get("summary"), dict) else {}
    box = _box_score(db, match.id)
    if not summary.get("box_sha") or not box or not box.csv_text or _text_sha(box.csv_text) != summary.get("box_sha"):
        return []
    return [str(c).strip() for c in (summary.get("box_warnings") or [])
            if str(c).strip() and not str(c).strip().lower().startswith("date écrite dans")][:6]


def _last_import_ignored_columns(db: Session, match: Match, coding) -> list[str]:
    """P2-2506 (sonde 690) : « Colonnes non lues » du dernier import (« a.csv : « vitesse_max » » : aucune statistique n'en est
    tirée) : dites seulement sur la page d'import. Rappelées tant que le codage OU la feuille de totaux est celui / celle de
    cet import (révision du codage ou empreinte ``box_sha``)."""
    import json
    try:
        data = json.loads(_import_log_path(match).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if not isinstance(data, dict) or data.get("owner_id") != int(match.owner_id) \
            or data.get("team_id") != int(match.team_id or 0):
        return []
    summary = data.get("summary") if isinstance(data.get("summary"), dict) else {}
    cols = [str(c).strip() for c in (summary.get("ignored_columns") or []) if str(c).strip()][:10]
    if not cols:
        return []
    same_coding = bool(coding) and int(coding.event_count or 0) > 0 \
        and data.get("revision") == int(getattr(coding, "revision", 0) or 0)
    box = _box_score(db, match.id)
    same_box = bool(summary.get("box_sha")) and bool(box and box.csv_text) and _text_sha(box.csv_text) == summary.get("box_sha")
    return cols if same_coding or same_box else []


def _ignored_columns_recall_html(db: Session, match: Match, coding) -> str:
    cols = _last_import_ignored_columns(db, match, coding)
    if not cols:
        return ""
    return (f'<div id="ignoredColumnsRecall" role="note" style="font:14px system-ui;margin:10px 28px;padding:8px 14px;'
            f'border-radius:10px;border:1px solid #8884">'
            f'<b>Colonnes non lues au dernier import</b> (aucune statistique n\'en est tirée ; les renommer et réimporter si elles '
            f'contiennent une information du codage) :<ul>{"".join(f"<li>{escape(c)}</li>" for c in cols)}</ul></div>')


def _box_total_recall_html(db: Session, match: Match) -> str:
    """P1-2503 : rappel persistant (page Statistiques, rapport exporté) des écarts avec la ligne Total de la feuille importée."""
    at, checks = _last_import_box_checks(db, match)
    warnings = _last_import_box_warnings(db, match)  # P1-2505
    extra = (f'<div id="boxWarningsRecall" role="note" style="font:14px system-ui;margin:10px 28px;padding:8px 14px;'
             f'border-radius:10px;border:1px solid #f59e0b;background:rgba(245,158,11,.08)">'
             f'<b>Feuille de totaux importée : notes de lecture et points à vérifier</b> (dernier import'
             f'{", " + escape(at or "") if at else ""} ; lignes conservées telles quelles, rien n\'est corrigé) :'
             f'<ul>{"".join(f"<li>{escape(c)}</li>" for c in warnings)}</ul></div>') if warnings else ""
    if not checks:
        return extra
    return extra + (f'<div id="boxTotalRecall" role="note" style="font:14px system-ui;margin:10px 28px;padding:8px 14px;'
            f'border-radius:10px;border:1px solid #f59e0b;background:rgba(245,158,11,.08)">'
            f'<b>Écart avec la ligne Total de la feuille de totaux importée</b> (dernier import{", " + escape(at) if at else ""} ; '
            f'les totaux du rapport sont recalculés depuis les lignes de joueuses lues — à vérifier, rien n\'est corrigé) :'
            f'<ul>{"".join(f"<li>{escape(c)}</li>" for c in checks)}</ul></div>')


def _box_total_readme_note(db: Session, match: Match) -> str:
    """P1-2503 : même rappel en une ligne (README de 07_statistiques)."""
    _at, checks = _last_import_box_checks(db, match)
    warnings = _last_import_box_warnings(db, match)  # P1-2505
    extra = ("feuille_totaux.csv — notes de lecture et points à vérifier de l'import (dit dans rapport_statistique.html ; "
             "lignes conservées telles quelles, rien n'est corrigé) : "
             + _clip(" ; ".join(c.rstrip(".") for c in warnings), 900) + ".") if warnings else ""
    if not checks:
        return extra
    return extra + ("\n" if extra else "") + ("feuille_totaux.csv — ligne Total du fichier importé différente de la somme des lignes lues, à vérifier (dit dans "
            "rapport_statistique.html ; les totaux viennent des lignes de joueuses, rien n'est corrigé) : "
            + _clip(" ; ".join(c.rstrip(".") for c in checks), 900) + ".")


def _score_column_recall_html(match: Match, coding, db: Session | None = None) -> str:
    """P1-2502 : rappel persistant (page Statistiques, rapport exporté) des écarts avec la colonne score du fichier importé."""
    at, checks = _last_import_score_checks(match, coding)
    points, overlaps = _last_import_file_checks(match, coding)  # P1-2504
    if db is not None:
        points = _team_sheet_checks_with_board(db, match, points, coding)  # P3-2840
    extra = ((f'<div id="importChecksRecall" role="note" style="font:14px system-ui;margin:10px 28px;padding:8px 14px;'
              f'border-radius:10px;border:1px solid #f59e0b;background:rgba(245,158,11,.08)">'
              + (f'<b>Points à vérifier dans les fichiers importés</b> (dernier import{", " + escape(at) if at else ""} ; lignes '
                 f'conservées telles quelles, rien n\'est corrigé) :<ul>{"".join(f"<li>{escape(c)}</li>" for c in points)}</ul>'
                 if points else '')
              + (f'<b>{nb(len(overlaps), "recouvrement", "recouvrements")} entre fichiers à vérifier</b> (même instant et même '
                 f'action, détails différents ; les deux lignes sont conservées et comptées) :'
                 f'<ul>{"".join(f"<li>{escape(c)}</li>" for c in overlaps)}</ul>' if overlaps else '')
              + '</div>') if points or overlaps else '')
    if not checks:
        return extra
    return extra + (f'<div id="scoreColumnRecall" role="note" style="font:14px system-ui;margin:10px 28px;padding:8px 14px;'
            f'border-radius:10px;border:1px solid #f59e0b;background:rgba(245,158,11,.08)">'
            f'<b>Écart avec la colonne score du fichier importé</b> (dernier import{", " + escape(at) if at else ""} ; le score '
            f'du rapport vient uniquement des buts codés, la colonne score sert de contrôle — à vérifier, rien n\'est corrigé) :'
            f'<ul>{"".join(f"<li>{escape(c)}</li>" for c in checks)}</ul></div>')


def _score_column_readme_note(match: Match, coding) -> str:
    """P1-2502 : même rappel en une ligne (README de 07_statistiques)."""
    _at, checks = _last_import_score_checks(match, coding)
    points, overlaps = _last_import_file_checks(match, coding)  # P1-2504
    lines = [f"evenements_codes.csv — {label} (dit dans rapport_statistique.html ; lignes conservées telles quelles, rien "
             f"n'est corrigé) : " + _clip(" ; ".join(c.rstrip(".") for c in items), 900) + "."
             for label, items in (("points à vérifier dans les fichiers importés", points),
                                  (f"{nb(len(overlaps), 'recouvrement', 'recouvrements')} entre fichiers (les deux lignes "
                                   "comptées)", overlaps)) if items]
    if checks:
        lines.insert(0, "evenements_codes.csv : colonne score du fichier importé différente des buts codés, à vérifier (dit "
                        "dans rapport_statistique.html ; le score vient des buts codés, rien n'est corrigé) : "
                        + _clip(" ; ".join(c.rstrip(".") for c in checks), 900) + ".")
    return "\n".join(lines)


def _rejected_twice_text(summary, errors: int) -> str:
    """P3-2704 (lacune 707) : « 3 lignes rejetées … Dont 2 buts » après P2-2673 (même action rejetée dans deux sources, comptée
    une fois dans les buts / tirs rejetés et les liens « Coder à la main ») sans dire pourquoi les nombres diffèrent."""
    try:
        twice = int((summary or {}).get("rejected_twice") or 0)
    except (AttributeError, TypeError, ValueError):
        return ""
    if twice <= 0 or twice >= errors:
        return ""
    return (f" — dont {nb(twice, 'ligne qui répète', 'lignes qui répètent')} une action déjà rejetée dans une autre source "
            "(codage existant ou autre fichier) : même action, comptée une fois dans les actions à recoder")


def _import_counts(summary):
    """Compteurs du bandeau d'import. P3-77 : « 0 événement retenu » (feuille de totaux seule, sans action datée) et
    « 0 doublon entre fichiers ignoré » (un seul fichier) n'apprenaient rien et se lisaient comme un import raté."""
    files, kept = int(summary.get("files", 0)), int(summary.get("kept", 0))
    errors, dups = int(summary.get("error_count", 0)), int(summary.get("duplicates", 0))
    parts = [nb(files, "fichier", "fichiers")]
    try:
        existing, carried = int(summary.get("existing") or 0), int(summary.get("carried_error_count") or 0)
    except (TypeError, ValueError):
        existing = carried = 0
    if existing > 0 and kept:
        # P2-735 : « Ajouter au codage » : « 8 événements retenus » pour un fichier de 2 lignes comptait le codage déjà
        # présent ; le nombre ajouté et le total du codage sont dits séparément.
        added = max(0, kept - existing)
        parts.append(f'{nb(added, "événement ajouté", "événements ajoutés")} au codage ({kept} au total)')
    elif kept or not (summary.get("box_players") or summary.get("team_sheet")):
        parts.append(nb(kept, "événement retenu", "événements retenus"))
    rejected = f'{errors} {pl(errors, "ligne ou fichier rejeté", "lignes ou fichiers rejetés")}'
    if 0 < carried <= errors:
        rejected += f" (dont {carried} à l'import précédent, toujours non {pl(carried, 'comptée', 'comptées')})"
    rejected += _rejected_twice_text(summary, errors)
    parts.append(rejected)
    if dups or files > 1:
        parts.append(nb(dups, "doublon entre fichiers ignoré", "doublons entre fichiers ignorés"))
    return ", ".join(parts) + "."


@router.get("/matches/{match_id}/statistiques", response_class=HTMLResponse)
def stats_report(match_id: int, request: Request, db: Session = Depends(get_db)):
    _, match = _owned_match(match_id, request, db)
    html = build_stats_report(db, match)
    summary = request.session.pop("stats_import", None) if "import" in request.query_params else None
    if isinstance(summary, dict):
        lines = "".join(f"<li>{escape(str(e))}</li>" for e in (summary.get("errors") or [])[:20])
        lines += _board_longer_rejection_html(db, match, summary.get("errors"))  # P1-2573
        more = summary.get("error_count", 0) - min(20, len(summary.get("errors") or []))
        # P2-257 : seuls les messages « même instant que … » sont des recouvrements entre fichiers ; les autres
        # (instant vidéo = début de clip, nom de bonnet contradictoire, passe rattachée…) étaient comptés et titrés
        # « recouvrement entre fichiers » même avec UN seul fichier, et coupés à 200 caractères au milieu d'un mot.
        all_conf = [str(c) for c in (summary.get("conflicts") or [])]
        overlaps = [c for c in all_conf if OVERLAP_MARK in c]
        checks = [c for c in all_conf if OVERLAP_MARK not in c]
        n_conf = int(summary.get("overlap_count", len(overlaps)))
        more_txt = nb(more, "autre", "autres")
        conflict_lines = "".join(f"<li>{escape(c)}</li>" for c in overlaps)
        conflict_html = (f'<p><b>{n_conf} {"recouvrement" if n_conf < 2 else "recouvrements"} entre fichiers à vérifier</b> '
                         f'(même instant et même action, détails différents ; les deux lignes sont conservées) :</p>'
                         f'<ul>{conflict_lines}</ul>') if conflict_lines else ''
        checks = _team_sheet_checks_with_board(db, match, checks)  # P3-2840
        check_lines = "".join(f"<li>{escape(c)}</li>" for c in checks)
        if check_lines:
            conflict_html += (f'<p id="importChecks"><b>Points à vérifier dans les fichiers</b> (lignes conservées '
                              f'telles quelles) :</p><ul>{check_lines}</ul>')
        score_lines = "".join(f"<li>{escape(str(c))}</li>" for c in (summary.get("score_checks") or [])[:6])
        if score_lines:
            conflict_html += (f'<p id="scoreColumnChecks"><b>Écart avec la colonne score du fichier</b> (le score du '
                              f'rapport vient uniquement des buts codés ; la colonne score sert de contrôle) :</p>'
                              f'<ul>{score_lines}</ul>')
        video_lines = "".join(f"<li>{escape(str(c))}</li>" for c in (summary.get("video_checks") or [])[:6])
        if video_lines:
            # P1-317 : aussi les lignes d'une partie YouTube non calée, pas seulement au-delà de la fin de la vidéo.
            conflict_html += (f'<p id="videoBeyondEnd"><b>Instants vidéo retirés, à vérifier</b> (lien vidéo '
                              f'retiré, événement gardé et compté) :</p><ul>{video_lines}</ul>')
        box_check_lines = "".join(f"<li>{escape(str(c))}</li>" for c in (summary.get("box_checks") or [])[:6])
        if box_check_lines:
            conflict_html += (f'<p id="boxTotalChecks"><b>Écart avec la ligne Total de la feuille de totaux</b> (les '
                              f'totaux du rapport sont recalculés depuis les lignes de joueuses lues) :</p>'
                              f'<ul>{box_check_lines}</ul>')
        box_warn_lines = "".join(f"<li>{escape(str(c))}</li>" for c in (summary.get("box_warnings") or [])[:6])
        if box_warn_lines:
            # P2-465 : noms sans bonnet dans un fichier, bonnets sans nom dans un autre (double compte possible)
            # P3-2416 (sonde 681) : la liste reçoit aussi des notes de lecture (« totaux du match = somme des feuilles des deux
            # mi-temps », P2-805) qui ne sont pas des points à vérifier : en-tête neutre.
            conflict_html += (f'<p id="boxNameCapChecks"><b>Feuille de totaux : notes de lecture et points à vérifier</b> (lignes '
                              f'conservées telles quelles) :</p><ul>{box_warn_lines}</ul>')
        team_lines = "".join(f"<li>{escape(str(c))}</li>" for c in (summary.get("team_sheet_checks") or [])[:12])
        if team_lines:  # P2-507 : incohérences internes du tableau d'équipes importé, rien n'est corrigé
            conflict_html += (f'<p id="teamSheetChecks"><b>Tableau de totaux par équipe : à vérifier</b> (valeurs '
                              f'conservées telles quelles) :</p><ul>{team_lines}</ul>')
        conflict_html += _file_date_link_html(match, all_conf + [str(c) for c in (summary.get("box_warnings") or [])]
                                              + [str(c) for c in (summary.get("team_sheet_checks") or [])])
        archive_lines = "".join(f"<li>{escape(str(c))}</li>" for c in (summary.get("archive_notes") or [])[:6])
        if archive_lines:  # P2-807
            conflict_html += f'<p id="archiveNotes"><b>Archive .zip</b> :</p><ul>{archive_lines}</ul>'
        ignored_lines = "".join(f"<li>{escape(str(c))}</li>" for c in (summary.get("ignored_columns") or [])[:10])
        if ignored_lines:
            conflict_html += (f'<p id="ignoredColumns"><b>Colonnes non lues</b> (aucune statistique n\'en est tirée ; '
                              f'les renommer si elles contiennent une information du codage) :</p><ul>{ignored_lines}</ul>')
        import_html = (f'<div role="status" style="font:14px system-ui;margin:10px 28px;padding:10px 14px;border-radius:10px;'
                       f'border:1px solid #f59e0b;background:rgba(245,158,11,.08)"><b>Import :</b> '
                       f'{_import_counts(summary)}'
                       + ((lambda n: f' Feuille de totaux : {n} {"joueuse enregistrée" if n < 2 else "joueuses enregistrées"}.')(int(summary.get("box_players", 0))) if summary.get("box_players") else '') +
                       (f' {escape(str(summary["team_sheet"]))}.' if summary.get("team_sheet") else '') +
                       _kept_acronyms_html(summary.get("kept_acronyms")) +
                       f'{_rejected_shots_html(match, _coding(db, match.id), summary.get("rejected_shots"))}'
                       f'{"<ul>" + lines + "</ul>" if lines else ""}{f"<p>… et {more_txt}.</p>" if more > 0 else ""}'
                       f'{conflict_html}{_recode_links_html(match, summary.get("recode"), _names(match, _coding(db, match.id)))}</div>')
    else:
        import_html = _last_import_html(match, _coding(db, match.id), db)
        import_html += _score_column_recall_html(match, _coding(db, match.id), db)  # P1-2502
        import_html += _box_total_recall_html(db, match)  # P1-2503
        import_html += _ignored_columns_recall_html(db, match, _coding(db, match.id))  # P2-2506
    menu = ("position:absolute;z-index:20;margin-top:6px;display:grid;gap:2px;padding:6px;border:1px solid #8884;"
            "border-radius:10px;background:var(--surface,Canvas);min-width:220px;max-width:calc(100vw - 32px);right:0")
    nav = (f'<div class="noprint" style="position:relative;font:14px system-ui;padding:10px 28px;display:flex;gap:18px;'
           f'flex-wrap:wrap;align-items:center">'
           f'<a href="/matches/{match.id}/analysis/result">← Retour au match</a>'
           f'<a href="/matches/{match.id}/codage">Coder le match</a>'
           f'<a href="/matches/{match.id}/suivi">Suivi vidéo (distances, cartes, 3D)</a>'
           # P2-625 : à 360 px le menu calé à droite (right:0) sortait par la gauche de l'écran (liens illisibles).
           # P2-679 : calé à gauche du bouton, il sortait par la DROITE à 390 px (bouton en bout de ligne, x = 272 →
           # menu jusqu'à 492 px, page défilante, liens coupés) → sur petit écran, menu calé sur la barre de liens.
           f'<style>@media(max-width:700px){{.stats-export-details{{position:static!important}}'
           f'.stats-export-menu{{left:28px!important;right:auto!important;max-width:calc(100vw - 56px)!important}}}}</style>'
           f'<details class="stats-export-details" style="position:relative"><summary style="cursor:pointer">Exporter ▾</summary>'
           f'<div class="stats-export-menu" style="{menu}">'
           f'<a href="/matches/{match.id}/statistiques/rapport.html">Rapport statistique (HTML)</a>'  # P2-2460
           f'<a href="/matches/{match.id}/statistiques.csv">Exporter le CSV</a>'
           f'<a href="/matches/{match.id}/statistiques_equipes.csv">Tableur équipes</a>'
           f'<a href="/matches/{match.id}/statistiques_joueuses.csv">Tableur joueuses</a>'
           f'<a href="/matches/{match.id}/statistiques_equipes.csv?excel=1">Tableur équipes (Excel FR)</a>'
           f'<a href="/matches/{match.id}/statistiques_joueuses.csv?excel=1">Tableur joueuses (Excel FR)</a>'
           # P2-1179 : tableur par période (existant, dans l'export .zip et sur la page vidéo) absent de ce menu.
           f'<a href="/matches/{match.id}/statistiques_periodes.csv">Tableur par période</a>'
           f'<a href="/matches/{match.id}/statistiques_periodes.csv?excel=1">Tableur par période (Excel FR)</a>'
           + (f'<a href="/matches/{match.id}/feuille_equipes.csv">Tableur équipes (feuille de totaux)</a>'
              f'<a href="/matches/{match.id}/feuille_equipes.csv?excel=1">Tableur équipes (feuille de totaux, Excel FR)</a>'
              if _box_rows(db, match) else '')
           + (f'<a href="/matches/{match.id}/tableau_equipes.csv">Tableau d\'équipes importé</a>'
              if _team_sheet(db, match) else '') + '</div></details></div>')
    notice = unsaved_coding_notice(db, match).replace('margin:10px 0;', 'margin:10px 28px;', 1)  # P2-525
    return HTMLResponse(html.replace("<body>", "<body>" + nav + notice + _video_running_notice(db, match)
                                     + _link_not_analysed_notice(db, match) + _video_journal_notice(db, match) + import_html, 1))


@router.get("/matches/{match_id}/statistiques.csv")
def stats_csv(match_id: int, request: Request, db: Session = Depends(get_db)):
    _, match = _owned_match(match_id, request, db)
    coding = _coding(db, match.id)
    text = coding.csv_text if coding else rows_to_csv([])
    # P1-617 : noms / notes importés (« =HYPERLINK(…) ») jamais exécutés comme formules ; la réimport du fichier retire
    # l'apostrophe ajoutée (aller-retour identique).
    return Response("﻿" + safe_csv_text(text or ",".join(COLS) + "\n"), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="match_{match.id}_evenements.csv"'})


def _csv_download(text: str, filename: str, excel: int = 0) -> Response:
    """CSV calculé (« , », point décimal) ; ``excel=1`` (P3-624) : variante Excel français (« ; » + virgule décimale,
    BOM), sinon Excel FR range toute la ligne en colonne A et lit « 6.4 » comme une date. Le CSV standard reste le
    format par défaut (LibreOffice, Sheets, réimport)."""
    from analytics.csv_safe import excel_fr_csv_text
    if excel:
        return Response(excel_fr_csv_text(text, ",", ";"), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{filename[:-4]}_excel.csv"'})
    return Response("\ufeff" + text, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.get("/matches/{match_id}/statistiques_joueuses.csv")
def stats_players_csv(match_id: int, request: Request, db: Session = Depends(get_db), excel: int = 0):
    """Statistiques individuelles calculées (tableur) ; cellule vide = non mesuré."""
    from analytics.stats_export import players_csv
    _, match = _owned_match(match_id, request, db)
    return _csv_download(players_csv(computed_stats(db, match)), f"match_{match.id}_joueuses.csv", excel)


@router.get("/matches/{match_id}/statistiques_equipes.csv")
def stats_teams_csv(match_id: int, request: Request, db: Session = Depends(get_db), excel: int = 0):
    """Indicateurs d'équipe calculés (tableur) ; cellule vide = non mesuré."""
    from analytics.stats_export import teams_csv
    _, match = _owned_match(match_id, request, db)
    return _csv_download(teams_csv(computed_stats(db, match)), f"match_{match.id}_equipes.csv", excel)


@router.get("/matches/{match_id}/tableau_equipes.csv")
def team_sheet_csv(match_id: int, request: Request, db: Session = Depends(get_db)):
    """P2-509 : tableau de totaux par équipe importé, tel qu'importé (réimportable) ; 404 s'il n'y en a pas."""
    _, match = _owned_match(match_id, request, db)
    sheet = _team_sheet(db, match)
    if not sheet:
        raise HTTPException(404, detail="Aucun tableau de totaux par équipe importé pour ce match.")
    a, b = _names(match, _coding(db, match.id))
    return Response("\ufeff" + team_sheet_mod.teams_csv(sheet, {"A": a, "B": b}), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="match_{match.id}_tableau_equipes.csv"'})


@router.get("/matches/{match_id}/feuille_equipes.csv")
def box_teams_csv(match_id: int, request: Request, db: Session = Depends(get_db), excel: int = 0):
    """P2-325 : comparatif des équipes d'après la feuille de totaux importée (tableur) ; vide = colonne absente."""
    _, match = _owned_match(match_id, request, db)
    a, b = _names(match, _coding(db, match.id))
    return _csv_download(_box_teams_csv(db, match, {"A": a, "B": b}),
                         f"match_{match.id}_feuille_equipes.csv", excel)


@router.get("/matches/{match_id}/statistiques_periodes.csv")
def stats_periods_csv(match_id: int, request: Request, db: Session = Depends(get_db), excel: int = 0):
    """Dynamique par période et par équipe (tableur) ; cellule vide = non mesuré."""
    from analytics.stats_export import periods_csv
    _, match = _owned_match(match_id, request, db)
    return _csv_download(periods_csv(computed_stats(db, match)), f"match_{match.id}_periodes.csv", excel)


def build_stats_report_export(db: Session, match: Match, coding=None) -> str:
    """Rapport statistique complet tel qu'exporté (ZIP et téléchargement seul) : page Statistiques + lignes rejetées."""
    report = build_stats_report(db, match)
    coding = coding if coding is not None else _coding(db, match.id)
    rejected = _last_import_html(match, coding, db)  # P2-688
    rejected += _score_column_recall_html(match, coding, db)  # P1-2502
    rejected += _box_total_recall_html(db, match)  # P1-2503
    rejected += _ignored_columns_recall_html(db, match, coding)  # P2-2506
    if rejected:
        report = report.replace("<body>", "<body>" + rejected, 1)
    return report


@router.get("/matches/{match_id}/statistiques/rapport.html", response_class=HTMLResponse)
def stats_report_download(match_id: int, request: Request, db: Session = Depends(get_db)):
    """P2-2460 : le rapport statistique complet (score par période, buts, joueuses, fautes…) en un fichier HTML.

    « Télécharger le rapport (HTML) » de la page résultat est un rapport de preuves qui ne reprend que le résumé du
    codage : un match analysé depuis un fichier de stats n'avait aucun tableau par joueuse ni par période à
    télécharger hors du ZIP complet.
    """
    _, match = _owned_match(match_id, request, db)
    return HTMLResponse(build_stats_report_export(db, match), headers={
        "Content-Disposition": f'attachment; filename="rapport-statistique-match-{match.id}.html"',
        "Cache-Control": "private, no-store"})


def _report_board_gap(report: str) -> str:
    """P2-2482 : codage dont les buts diffèrent du tableau de score relu par la vidéo : la page et rapport_statistique.html
    le disent en tête (« Contrôle avec le tableau de score relu par la vidéo : écart … »), le README du dossier ne disait
    rien — statistiques_equipes.csv « Buts 1,1 » s'y lisait comme sûr. Seulement en cas d'écart (concordant : rien)."""
    import html as _html
    m = re.search(r'id="scoreBoardCheck" data-status="([a-z_]+)"[^>]*>Contrôle avec le tableau de score relu par la vidéo : '
                  r'(.*?)(?:<span id="scoreBoardCheckDuplicates">(.*?)</span>)?</p>', report or "", flags=re.S)
    if not m or m.group(1) == "concordant":
        return ""
    msg = re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", m.group(2)))).strip()
    dup = re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", m.group(3) or ""))).strip()
    return ("Buts codés comparés au tableau de score relu par l’analyse vidéo (observation à vérifier) : "
            + _clip(msg, 600) + (f" {_clip(dup, 300)}" if dup else "")
            + " — statistiques_*.csv comptent les buts codés tels quels (rien n’est corrigé).")


def _report_board_checks_notes(report: str) -> list[str]:
    """P2-2492 (sonde 689) : contrôles du chrono codé et des buts codés avec le tableau lu par la vidéo (en tête de
    rapport_statistique.html, P1-64 / P2-1385) repris dans le README du dossier (muet avant)."""
    import html as _html
    out = []
    for div_id, label in (("clockBoardCheck", "Chrono codé comparé au tableau lu par l’analyse vidéo"),
                          ("goalBoardCheck", "Buts codés comparés au score lu au tableau par l’analyse vidéo")):
        m = re.search(rf'<div[^>]*id="{div_id}"[^>]*>.*?<ul[^>]*>(.*?)</ul>', report or "", flags=re.S)
        if not m:
            continue
        items = [re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", li))).strip().rstrip(".")
                 for li in re.findall(r"<li>(.*?)</li>", m.group(1), flags=re.S)]
        items = [i for i in items if i]
        if items:
            out.append(f"{label} : {nb(len(items), 'point à vérifier', 'points à vérifier')} (dits en tête de "
                       "rapport_statistique.html, rien n’est corrigé) : "
                       + _clip(" ; ".join(items[:5]), 700) + (f" ; et {len(items) - 5} autre(s)" if len(items) > 5 else ""))
            out[-1] += "" if out[-1].endswith("…") else "."
    return out


def _report_box_checks_note(report: str, skip: tuple[str, ...] = ()) -> str:
    """P2-2500 (sonde 690) : contrôles de la feuille de totaux importée dits sous « Feuille de match importée » de
    rapport_statistique.html (minutes au-delà du match, fautes personnelles > 3, arrêts + buts > tirs adverses, gardiennes,
    situations, feuilles de période / tableau de score lu P2-1565…) repris dans le README du dossier (muet avant). Les points
    déjà dits dans la ligne feuille_totaux.csv (``skip`` : fragments de texte) ne sont pas répétés. '' sans point."""
    import html as _html
    m = re.search(r'<ul[^>]*id="boxMinutesCheck"[^>]*>(.*?)</ul>', report or "", flags=re.S)
    if not m:
        return ""
    items = [re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", li))).strip().rstrip(".")
             for li in re.findall(r"<li>(.*?)</li>", m.group(1), flags=re.S)]
    items = [i for i in items if i and not any(k and k in i for k in skip)]
    if not items:
        return ""
    out = (f"feuille_totaux.csv — contrôles de la feuille : {nb(len(items), 'point à vérifier', 'points à vérifier')} (dits "
           "dans rapport_statistique.html, rien n’est corrigé) : " + _clip(" ; ".join(items[:6]), 900)
           + (f" ; et {len(items) - 6} autre(s)" if len(items) > 6 else ""))
    return out if out.endswith("…") else out + "."


def _report_team_sheet_checks(report: str) -> str:
    """P2-2501 (sonde 690) : « À vérifier » de la section « Tableau de totaux par équipe importé » de rapport_statistique.html
    (score du tableau ≠ buts codés, score par période ≠ buts codés de la période P2-1567, tableau de score lu P2-1566, écarts
    avec la feuille par joueuse…), texte décodé ; '' si absent. Le README n'en reprenait que les incohérences internes du
    tableau (P3-1561) : « score du tableau 3 – 1, buts codés 2 – 1 » manquait au dossier."""
    import html as _html
    m = re.search(r'<section id="tableauEquipes">.*?<p class="sub">À vérifier : (.*?)</p>', report or "", flags=re.S)
    if not m:
        return ""
    return re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", m.group(1)))).strip().rstrip(".")


def append_statistics_to_zip(zip_buffer, db: Session, match: Match, root: str):
    """Ajoute au dossier d'export le rapport statistique complet, le codage (CSV) et la feuille de totaux importée.

    Sans ces fichiers, l'export d'un match analysé depuis des fichiers de stats (sans vidéo) ne contenait
    aucune de ses données. Une absence est écrite comme telle (README), jamais remplacée par des zéros.
    """
    import io
    import zipfile
    zip_buffer.seek(0, io.SEEK_END)
    coding = _coding(db, match.id)
    box = _box_score(db, match.id)
    notes = ["07_statistiques — statistiques du match", ""]
    _pool = match_pool(db, match)
    notes.append(f"Terrain pris pour les zones, distances et cartes : {_pool.length:g} × {_pool.width:g} m "
                 + ("(longueur réglée pour ce match)." if pool_length(db, match.id) else "(défaut de la catégorie)."))
    _report = ""
    with zipfile.ZipFile(zip_buffer, "a", zipfile.ZIP_DEFLATED) as archive:
        try:
            _report = build_stats_report_export(db, match, coding)
            archive.writestr(f"{root}/07_statistiques/rapport_statistique.html", _report)
            notes.append("rapport_statistique.html : rapport complet (identique à la page Statistiques).")
            if _last_import_text(match):
                notes.append(_last_import_text(match))
        except Exception as exc:  # le reste de l'export reste utile ; l'échec est écrit, pas masqué
            notes.append(f"rapport_statistique.html : non généré ({type(exc).__name__}: {str(exc)[:200]}).")
        if coding and coding.event_count:
            archive.writestr(f"{root}/07_statistiques/evenements_codes.csv",
                            "\ufeff" + safe_csv_text(coding.csv_text or ""))  # P1-617
            notes.append(f"evenements_codes.csv : {nb(int(coding.event_count), 'événement codé ou importé', 'événements codés ou importés')}, "
                         "réimportable via « Importer des fichiers de stats ».")
            from services.coding_timebase import notice_text
            _tb = notice_text(len(youtube_timebase_keys(db, match, coding)))
            if _tb:
                notes.append(f"evenements_codes.csv : {_tb}")
            try:  # P1-2163 : lignes du codage enregistré non comptées par le rapport (durée de période réglée après…)
                from analytics.events import load_events
                _ps, _os = _period_settings(db, match.id)
                _nc = coding_rows_not_counted(coding.csv_text or "", load_events(coding.csv_text or "", period_s=_ps,
                                                                                 overtime_s=_os)[1], _names(match, coding))
            except Exception:  # noqa: BLE001
                _nc = []
            _board = _report_board_gap(_report)
            if _board:
                notes.append(_board)
            notes.extend(_report_board_checks_notes(_report))
            if _score_column_readme_note(match, coding):  # P1-2502
                notes.append(_score_column_readme_note(match, coding))
            if _nc:
                notes.append(f"evenements_codes.csv : {nb(len(_nc), 'ligne non comptée', 'lignes non comptées')} par le "
                             f"rapport (score, buts et statistiques calculés sans {pl(len(_nc), 'elle', 'elles')}, rien n'est corrigé) : "
                             + " ; ".join(_nc[:5]) + (f" ; et {len(_nc) - 5} autre(s)" if len(_nc) > 5 else "") + ".")
        else:
            # P1-316 : sans événement vérifié non plus (match créé depuis une feuille de totaux), ne pas dire que le
            # rapport « repose sur les événements vérifiés ».
            from services.event_evidence import verified_events
            box_rows = _box_score(db, match.id)
            # P3-721 : sans aucune donnée, « le rapport repose sur aucune donnée » était fautif (négation absente).
            basis = ("repose sur les événements vérifiés" if verified_events(match.events) else
                     ("repose sur la feuille de totaux importée seule (sections chronologiques non mesurées)"
                      if not _box_partial_scope(db, match) else  # P1-2400
                      "repose sur les fichiers de totaux importés (sections chronologiques non mesurées ; "
                      + _box_partial_scope(db, match) + ")")
                     if box_rows and box_rows.csv_text else
                     # P3-1632 : tableau d'équipes importé seul : « ne repose sur aucune donnée » contredisait la section
                     # « Tableau de totaux par équipe importé » du rapport et la ligne tableau_equipes_importe.csv.
                     "repose sur le tableau de totaux par équipe importé seul (sans joueuses ni chronologie : "
                     "statistiques du codage non mesurées)"
                     if _team_sheet(db, match) else
                     "ne repose sur aucune donnée (toutes les statistiques non mesurées)")
            notes.append(f"evenements_codes.csv : absent — aucun codage ; le rapport {basis}.")
            if 'id="scoreBoardOnly"' in (_report or ""):
                # P3-1560 : la page dit le dernier score lu au tableau (P2-1558) : le README ne le tait plus.
                notes.append("Score lu au tableau par l’analyse vidéo : dit en tête de rapport_statistique.html, à "
                             "vérifier (observation, pas un codage : buts et score restent non mesurés dans les CSV).")
            elif 'id="scoreBoardCheck"' in (_report or ""):
                # P3-1632 : buts importés (feuille ou tableau d'équipes) comparés au tableau de score lu par la vidéo.
                notes.append("Buts importés comparés au tableau de score lu par l’analyse vidéo : contrôle dit dans "
                             "rapport_statistique.html, à vérifier (rien n’est corrigé).")
        try:
            from analytics.stats_export import periods_csv, players_csv, teams_csv
            stats = computed_stats(db, match)
            archive.writestr(f"{root}/07_statistiques/statistiques_equipes.csv", "\ufeff" + teams_csv(stats))
            archive.writestr(f"{root}/07_statistiques/statistiques_joueuses.csv", "\ufeff" + players_csv(stats))
            archive.writestr(f"{root}/07_statistiques/statistiques_periodes.csv", "\ufeff" + periods_csv(stats))
            from analytics.csv_safe import excel_fr_csv_text   # P3-624 : copies lisibles par Excel en français
            for name, fn in (("equipes", teams_csv), ("joueuses", players_csv), ("periodes", periods_csv)):
                archive.writestr(f"{root}/07_statistiques/excel_fr/statistiques_{name}.csv",
                                 excel_fr_csv_text(fn(stats), ",", ";"))
            notes.append("statistiques_equipes.csv / statistiques_joueuses.csv / statistiques_periodes.csv : "
                         "indicateurs calculés (tableur) ; "
                         "cellule vide = non mesuré, jamais zéro. Copies pour Excel en français (point-virgule, "
                         "virgule décimale) dans excel_fr/. statistiques_periodes.csv : « periode » = numéro (5, 6 = "
                         "prolongations), « libelle_periode » = P1… Prol. 1 (P2-1181).")
            # P2-2473 : codage partiel (périodes réglementaires sans aucune action) : les tableurs ne comptent que ce qui
            # est codé — « Buts 2,1 » de statistiques_equipes.csv se lisait comme le score du match, sans un mot dans le
            # dossier (la page et le rapport le disent) ; score final des fichiers de totaux importés rappelé.
            _longer = _video_diag(db, match, "period_length_contradicted") if coding and coding.event_count else None
            if (isinstance(_longer, dict) and _longer.get("clock") is not None
                    and int(_longer["clock"]) > int(_period_settings(db, match.id)[0] or 480) + 5):
                # P1-2600 (lacune 699) : durée réglée contredite par le tableau lu : temps écoulés non mesurés, dit aussi
                # dans le dossier (la page et le rapport le disent).
                from analytics.events import period_label as _pl
                _len = int(_period_settings(db, match.id)[0] or 480)
                _clk = int(_longer["clock"])
                notes.append(f"Durée de période réglée ({_len // 60}:{_len % 60:02d}) contredite par le tableau lu par "
                             f"l’analyse vidéo ({_pl(int(_longer.get('period') or 1))} {_clk // 60}:{_clk % 60:02d}) : "
                             "temps passé en tête et plus longue période sans marquer (rapport_statistique.html)"
                             + (", minutes des joueuses (colonne « minutes » de statistiques_joueuses.csv vide)"
                                if stats.get("minutes_duree_contredite") else "")
                             + " non mesurés — vérifier la durée dans « Coder le match » (rien n’est changé seul).")
            _missing = (stats.get("qualite") or {}).get("periodes_non_codees") or []
            if _missing and coding and coding.event_count:
                _eq = stats.get("equipes") or {}
                _coded = (f" (buts codés {stats['noms']['A']} {_eq['A'].get('buts')} – {_eq['B'].get('buts')} "
                          f"{stats['noms']['B']})" if _eq.get("A") and _eq.get("B") and stats.get("noms") else "")
                _final = _imported_final_score(db, match)
                notes.append(f"Codage partiel : {pl(len(_missing), 'période', 'périodes')} "
                             f"{', '.join(str(p) for p in _missing)} sans aucune action codée — statistiques_equipes.csv / "
                             f"statistiques_joueuses.csv / statistiques_periodes.csv ne comptent que les périodes codées{_coded}, "
                             "pas le match entier (rien n'est complété)"
                             + (f" ; score final d'après les fichiers de totaux importés : {_final}" if _final else "") + ".")
            _silent = [T for T in (stats.get("equipes_sans_action") or []) if T in ("A", "B")]
            _rej = _rejected_goals(match, coding) if _silent and coding else {}
            _lost = [T for T in _silent if int((_rej or {}).get(T) or 0) > 0]
            if _silent and _lost == _silent and coding and coding.event_count and stats.get("noms"):
                # P2-2591 : seule action de l'équipe (un but) rejetée à l'import : raison sûre, pas « extrait d'une seule équipe ? »
                notes.append(f"{' et '.join(stats['noms'][T] for T in _silent)} : aucune action comptée dans ce codage ("
                             + ", ".join(f"{_rej[T]} but{'s' if int(_rej[T]) > 1 else ''} rejeté{'s' if int(_rej[T]) > 1 else ''}"
                                         f" de {stats['noms'][T]}" for T in _silent)
                             + " au dernier import, à recoder) — ses 0 (buts, tirs…) dans statistiques_equipes.csv / "
                             "statistiques_periodes.csv ne sont pas des valeurs mesurées.")
            elif _silent and coding and coding.event_count and stats.get("noms"):
                # P2-2474 : codage d'une seule équipe (extrait court, P1-245) : ses 0 restent dans les tableurs, comme dans le
                # rapport, mais le dossier ne disait pas qu'ils ne sont pas mesurés (la page et le rapport le disent, P2-2444).
                notes.append(f"{' et '.join(stats['noms'][T] for T in _silent)} : aucune action codée dans ce codage (extrait "
                             f"d'une seule équipe ?) — {'ses' if len(_silent) < 2 else 'leurs'} 0 (buts, tirs…) dans "
                             "statistiques_equipes.csv / statistiques_periodes.csv ne sont pas des valeurs mesurées ; le score "
                             "ne vaut que pour les actions saisies (les arrêts face aux tirs adverses codés restent mesurés).")
            if stats.get("situations_tirs_codees") is False and any(stats.get("tirs_joueuse_situation") or {}):
                # P2-475 : convention P1-315 (situation vide = jeu placé) dite dans le dossier, comme dans le rapport.
                notes.append("statistiques_joueuses.csv : aucune situation de jeu n'est codée dans ce match — les colonnes "
                             "buts_jeu_place / tirs_jeu_place réunissent tous les tirs hors penalty (situation vide = jeu "
                             "placé par convention), sans vérification du 6 contre 6 ; les autres situations restent vides "
                             "(non mesurées).")
            roster = stats.get("noms_joueuses") or {}
            if roster:
                # P2-233 : effectif lu dans les fichiers importés (07_rosters ne liste que les effectifs saisis dans l'appli).
                from analytics.stats_export import _csv
                archive.writestr(f"{root}/07_statistiques/effectif_lu.csv", "\ufeff" + _csv(
                    [["equipe", "bonnet", "nom", "source"]]
                    + [[stats["noms"][t], cap, name, "fichier de stats importé"]
                       for (t, cap), name in sorted(roster.items(), key=lambda kv: (kv[0][0], int(kv[0][1]) if kv[0][1].isdecimal() else 999, kv[0][1]))]))
                notes.append(f"effectif_lu.csv : {nb(len(roster), 'joueuse nommée', 'joueuses nommées')} dans les fichiers "
                             "importés (bonnet + nom, tels qu'écrits ; non vérifiés contre un effectif officiel).")
        except Exception as exc:  # écrit, pas masqué
            notes.append(f"statistiques_*.csv : non générés ({type(exc).__name__}: {str(exc)[:200]}).")
        try:  # P2-2506 : colonnes des fichiers importés dont aucune statistique n'est tirée, dites aussi dans le dossier
            _cols = _last_import_ignored_columns(db, match, coding)
        except Exception:
            _cols = []
        if _cols:
            notes.append("Colonnes non lues au dernier import (aucune statistique n'en est tirée, dit dans rapport_statistique.html) : "
                         + _clip(" ; ".join(c.rstrip(".") for c in _cols), 700) + ".")
        sheet = _team_sheet(db, match)
        if sheet:  # P2-509 : tableau de totaux par équipe importé, tel qu'importé
            a_, b_ = _names(match, coding)
            archive.writestr(f"{root}/07_statistiques/tableau_equipes_importe.csv",
                             "\ufeff" + team_sheet_mod.teams_csv(sheet, {"A": a_, "B": b_}))
            notes.append("tableau_equipes_importe.csv : tableau de totaux par équipe importé, tel qu'importé (sans "
                         "joueuses ni chronologie ; cellule vide = indicateur absent, jamais zéro)"
                         + ("" if coding and coding.event_count else
                            " — sans codage, statistiques_equipes.csv reste vide : utiliser ce fichier")
                         + (" ; à vérifier (dit dans rapport_statistique.html, rien n'est corrigé) : "  # P2-2501
                            + _clip(_report_team_sheet_checks(_report), 1200) if _report_team_sheet_checks(_report) else
                            " ; à vérifier : " + " ; ".join(team_sheet_mod.named_notes(sheet.get("verifier"),
                                                                                    {"A": a_, "B": b_}))
                            if sheet.get("verifier") else "")  # P3-1561
                         # P2-1198 : lignes / colonnes non lues (non reconnues…) dites aussi dans le dossier, absentes du tableur
                         + (" ; non lu (absent de ce fichier) : " + " ; ".join(sheet.get("non_lus")) if sheet.get("non_lus") else "")
                         + _team_sheet_gaps_note(sheet, coding, db, match, {"A": a_, "B": b_}) + ".")
        if box and box.csv_text:
            # P1-618 : noms importés « =… » jamais exécutés (relecture box_score : apostrophe retirée)
            archive.writestr(f"{root}/07_statistiques/feuille_totaux.csv", "\ufeff" + safe_csv_text(box.csv_text))
            _partial = _box_partial_scope(db, match)  # P1-2400 : feuille d'une partie du match seulement, dite dans le dossier
            try:  # P1-2475 : feuille incohérente (buts encaissés > buts adverses) : score « à vérifier » dit aussi dans le dossier
                _doubt = _box_score_conceded_doubt(db, match, _names(match, coding))
            except Exception:
                _doubt = ""
            try:  # P2-2491 : écarts feuille / codage dits dans le dossier, comme sur la page et dans le rapport
                _gaps = (box_coding_gaps_text(db, match, _names(match, coding), coding.csv_text or "")
                         if coding and coding.event_count else "")
            except Exception:
                _gaps = ""
            try:  # P2-2493 : feuille par joueuse et tableau d'équipes importés qui ne concordent pas (P1-1214), dit aussi ici
                _sheet_gaps = ([] if _partial or not _team_sheet(db, match) else
                               team_sheet_mod.box_gaps(_team_sheet(db, match), _box_rows(db, match),
                                                       dict(zip(("A", "B"), _names(match, coding)))))
            except Exception:
                _sheet_gaps = []
            if _sheet_gaps:
                _gaps = ((_gaps + " ; ") if _gaps else "") + (
                    "ne concorde pas avec tableau_equipes_importe.csv, à vérifier (dit dans rapport_statistique.html) : "
                    + " ; ".join(str(g).strip().rstrip(".") for g in _sheet_gaps[:6])
                    + (f" ; et {len(_sheet_gaps) - 6} autre(s)" if len(_sheet_gaps) > 6 else ""))
            notes.append(f"feuille_totaux.csv : feuille de totaux importée ({nb(int(box.player_count or 0), 'joueuse', 'joueuses')})"
                         + (f" — {_partial} : pas les totaux du match entier" if _partial else "")
                         + (" — à vérifier : " + re.sub(r"^à vérifier\s*:\s*", "", _doubt.strip().rstrip("."), flags=re.I)
                            + " (rien n'est corrigé)" if _doubt.strip() else "")
                         + (f" — {_gaps} (rien n'est corrigé)" if _gaps else "") + ".")
            try:  # P2-2500 : contrôles internes de la feuille (minutes, fautes, arrêts, gardiennes…) dits aussi dans le dossier
                _skip = tuple(x for x in (_box_period_note(db, match).strip()[:60],  # P1-1090 : déjà dit (« partie du match »)
                                          "impossible : chaque but encaissé" if _doubt.strip() else "") if x)
                _checks = _report_box_checks_note(_report, _skip)
            except Exception:
                _checks = ""
            if _checks:
                notes.append(_checks)
            if _box_total_readme_note(db, match):  # P1-2503
                notes.append(_box_total_readme_note(db, match))
            a_, b_ = _names(match, coding)
            archive.writestr(f"{root}/07_statistiques/feuille_totaux_equipes.csv",
                             "\ufeff" + _box_teams_csv(db, match, {"A": a_, "B": b_}))
            notes.append("feuille_totaux_equipes.csv : comparatif des équipes d'après la feuille de totaux (somme des "
                         "lignes de joueuses, telle qu'importée ; cellule vide = colonne absente, jamais zéro)"
                         + (" — même partie du match seulement (dernière ligne « portée »), à ne pas lire comme les "
                            "totaux du match" if _partial else
                            "" if coding and coding.event_count else
                            " — sans codage, statistiques_equipes.csv reste vide : utiliser ce fichier") + ".")
        if (coding and coding.event_count) or (box and box.csv_text):
            # P2-324 : la colonne « equipe » des CSV réimportables vaut A / B (codes internes, réimport inchangé si
            # l'équipe est renommée) ; rien ne disait à qui ils correspondent dans l'export.
            a, b = _names(match, coding)
            notes.append(f"Colonne « equipe » de evenements_codes.csv / feuille_totaux.csv : A = {a}, B = {b}.")
        try:
            from tracking_routes import load_tracking
            from services.coding_timebase import strip_flagged
            tracking = load_tracking(db, match, strip_flagged(coding.csv_text, youtube_timebase_keys(db, match, coding))
                                     if coding and coding.event_count else "",
                                     period_bounds=_detected_period_bounds(db, match))
        except Exception:  # suivi illisible : traité comme absent, et écrit
            tracking = None
        if tracking:
            from analytics.tracking_export import export_files
            for name, content in export_files(tracking, _names(match, coding)).items():
                archive.writestr(f"{root}/08_suivi_video/{name}", content)
            notes.append("08_suivi_video/ : résumé du suivi vidéo calibré (pistes anonymes, mesures automatiques "
                         "à vérifier).")
        else:
            notes.append("Suivi vidéo calibré : absent (non lancé ou non terminé) — aucune distance ni cartographie.")
        try:
            from tracking_routes import linked_tactics
            tactics = linked_tactics(db, match)
        except Exception:  # illisible : traité comme absent, et écrit
            tactics = None
        if tactics:
            if tactics["json_path"]:
                archive.write(tactics["json_path"], f"{root}/09_tactique/tactique.json")
            if tactics["html_path"]:
                archive.write(tactics["html_path"], f"{root}/09_tactique/rapport_tactique.html")
            if tactics["actions"]:
                from services.tactics_link import actions_csv
                archive.writestr(f"{root}/09_tactique/actions_detectees.csv", "\ufeff" + actions_csv(tactics["actions"]))
            notes.append(f"09_tactique/ : analyse Tracking 3D rattachée (« {tactics['title']} ») — "
                         + ("analyse tactique, " if tactics["json_path"] else "pas d'analyse tactique, ")
                         + f"{nb(len(tactics['actions']), 'action détectée', 'actions détectées')} ; mesures automatiques et candidats à vérifier.")
        else:
            notes.append("Analyse tactique Tracking 3D : aucune rattachée à ce match.")
        archive.writestr(f"{root}/07_statistiques/README.txt", "\n".join(notes) + "\n")
    zip_buffer.seek(0)
    return zip_buffer


def _scoreboard_readings(db: Session, match: Match) -> list[dict]:
    """Lectures du tableau (période, chrono) de l'analyse vidéo du match, pour dater les événements importés
    avec le seul temps vidéo (P2-66) ; [] sans analyse ou en cas d'erreur (l'import refuse alors ces lignes)."""
    if not (match.video_path or match.video_url):
        return []
    try:
        from video_action_routes import workflow_active
        if workflow_active(db, match.id):
            return []  # analyse en cours (ex. parties ajoutées) : les lectures connues sont celles de l'ancienne vidéo
        from services.analysis_product import _uploaded_file_parts, cached_snapshot
        rows = list(cached_snapshot(db, match).get("automatic", {}).get("observations") or [])
        return _tag_file_parts(rows, _uploaded_file_parts(match))
    except Exception:
        return []


def _tag_file_parts(rows: list, parts: list) -> list:
    """P2-2552 : vidéo assemblée de plusieurs fichiers importés : chaque lecture porte ``fichier`` (numéro) et
    ``fichier_nom`` d'après le manifeste, pour que les contrôles disent « au passage du fichier 1 au fichier 2 » au lieu
    de « un saut de la vidéo ». Copies : le snapshot n'est pas modifié. Un seul fichier : inchangé."""
    spans = []
    for i, fp in enumerate(parts or []):
        try:
            spans.append((float(fp.get("offset") or 0), int(fp.get("index") or i + 1), str(fp.get("name") or "")))
        except (AttributeError, TypeError, ValueError):
            continue
    if len(spans) < 2:
        return rows
    spans.sort()
    out = []
    for r in rows:
        if not isinstance(r, dict):
            out.append(r)
            continue
        try:
            sec = float(r.get("second"))
        except (TypeError, ValueError):
            out.append(r)
            continue
        hit = [sp for sp in spans if sp[0] <= sec + 0.05]
        if not hit:
            out.append(r)
            continue
        out.append({**r, "fichier": hit[-1][1], "fichier_nom": hit[-1][2]})
    return out


def _board_readings(db: Session, match: Match) -> list[tuple[float, int, int]]:
    """P2-1466 : lectures fiables du tableau de l'analyse + relectures à la demande GARDÉES pour la vidéo actuelle
    (lectures réelles des deux côtés ; [] quand l'analyse n'en donne aucune, ex. analyse en cours)."""
    from analytics.scoreboard_clock import usable_readings
    base = usable_readings(_scoreboard_readings(db, match))
    if not base or not match.video_path:
        return base
    from analysis_product_routes import UPLOAD_DIR
    from services.scoreboard_on_demand import stored_readings
    stored = stored_readings(db, match, UPLOAD_DIR)
    return sorted(set(base) | set(stored)) if stored else base


def read_board_at(db: Session, match: Match, seconds) -> int:
    """P2-1466 : relit le tableau sur la vidéo téléversée aux instants donnés (événements validés) qui n'ont aucune
    lecture proche, et GARDE ces relectures pour le rapport ; nombre d'instants nouvellement lus au tableau. Appelé à la
    validation d'un événement, jamais à l'affichage d'un rapport."""
    from analytics.scoreboard_clock import clock_at
    todo = [float(s) for s in seconds or [] if s is not None]
    if not todo:
        return 0
    readings = _board_readings(db, match)
    todo = [s for s in todo if 'aucune lecture du tableau' in (clock_at(s, readings)[2] or '')] if readings else []
    if not todo:
        return 0
    reader = _board_reader(db, match)
    if reader is None:
        return 0
    done = 0
    try:
        for s in todo:
            added = reader(s, readings) or []
            if added:
                readings = sorted(set(readings) | set(added))
                done += not clock_at(s, readings)[2]
    finally:
        reader.close()
    return done


VIDEO_ONLY_NOTE = "temps vidéo seul"


def _as_list(value) -> list[str]:
    return [str(v) for v in value] if isinstance(value, (list, tuple)) else []


def _keep_video_journal(match: Match, untimed, originals, box_rows, team_label: str, options: dict, *, replace: bool) -> None:
    """P1-1467 : journal à temps vidéo seul importé avant que l'analyse de la vidéo TÉLÉVERSÉE ait lu le tableau (cas
    courant : envoyé avec la vidéo à la création) : fichiers envoyés et réglages gardés pour le dater en un clic plus tard
    (``/matches/{id}/codage/journal-video``). Tout autre import qui remplace efface ce qui était gardé."""
    from analysis_product_routes import UPLOAD_DIR
    from services import pending_video_journal as pvj
    waiting = (untimed and getattr(match, "video_source", "") == "upload"
               and any(VIDEO_ONLY_NOTE in str(n) for n in untimed.get("notes") or []))
    if waiting:
        pvj.store(UPLOAD_DIR, match.id, originals, options,
                  box_hash=pvj.digest(box_score.to_csv(box_rows)) if box_rows else "", team_label=team_label)
    elif replace:
        pvj.clear(UPLOAD_DIR, match.id)


def _video_journal_notice(db: Session, match: Match) -> str:
    """P1-1467 : journal gardé en attente de la lecture du tableau : bouton pour le dater dès que l'analyse a lu le
    tableau ; avant, avis que la datation se fera après l'analyse."""
    try:
        from analysis_product_routes import UPLOAD_DIR
        from services import pending_video_journal as pvj
        pending = pvj.load(UPLOAD_DIR, match.id)
        if not pending:
            return ""
        names = ", ".join(n for n, _ in pending["files"])[:200]
        ready = bool(_scoreboard_readings(db, match))
        last_run = "" if ready else _last_video_workflow_status(db, match)
        replaced = _video_journal_box_replaced(db, match, pending)
    except Exception:  # noqa: BLE001 — un avis facultatif ne doit jamais casser le rapport
        return ""
    style = ('class="noprint" role="status" style="font:14px system-ui;margin:10px 28px;padding:10px 14px;'
             'border-radius:10px;border:1px solid #16a34a;background:rgba(22,163,74,.08)"')
    if not ready and last_run == "complete":
        # P2-1577 : analyse terminée sans aucune lecture du tableau (vidéo filmée sans incrustation du score / chrono) :
        # le bouton n'apparaîtra jamais, ne pas dire « revenez quand elle est terminée ».
        return (f'<div id="videoJournalPending" {style}><b>Journal à temps vidéo gardé</b> ({escape(names)}) : l\'analyse '
                'de la vidéo est terminée sans lire le tableau de score (aucune période ni chrono lisible : vidéo sans '
                'incrustation du tableau ?). ' + (_JOURNAL_REPLACED + ' ; elles' if replaced else 'Ses actions restent comptées sans date :'
                                                     ' elles') + ' ne peuvent pas être datées automatiquement. Pour la chronologie, '
                'les supériorités et les séquences, ajouter au fichier le chrono '
                '(temps restant au tableau) et la période de chaque action puis le réimporter, ou coder le match.</div>')
    if not ready and last_run == "failed":
        return (f'<div id="videoJournalPending" {style}><b>Journal à temps vidéo gardé</b> ({escape(names)}) : '
                + (_JOURNAL_REPLACED[0].lower() + _JOURNAL_REPLACED[1:] if replaced else 'ses actions sont comptées sans date')
                + '. L\'analyse de la vidéo s\'est arrêtée sans lire le tableau : la relancer ; une '
                'fois le tableau lu, un bouton ici datera chaque action (période et chrono lus au tableau), sans réimporter '
                'le fichier.</div>')
    if not ready:
        return (f'<div id="videoJournalPending" {style}><b>Journal à temps vidéo gardé</b> ({escape(names)}) : '
                + (_JOURNAL_REPLACED[0].lower() + _JOURNAL_REPLACED[1:] + '. Elles ne peuvent être datées qu\'une fois le '
                   'tableau lu par l\'analyse de la vidéo' if replaced
                   else 'ses actions sont comptées sans date tant que l\'analyse de la vidéo n\'a pas lu le tableau')
                + '. Revenez ici quand elle est terminée : un bouton datera chaque action (période et chrono lus au tableau), sans réimporter le fichier.</div>')
    return (f'<div id="videoJournalPending" {style}><b>L\'analyse de la vidéo a lu le tableau</b> : le journal à temps '
            f'vidéo importé avant elle ({escape(names)}) peut maintenant être daté (période et chrono lus au tableau à '
            f'chaque action ; une action sans lecture du tableau proche reste refusée, avec sa raison).'
            f'<form method="post" action="/matches/{match.id}/codage/journal-video" style="margin:8px 0 0">'
            f'<button type="submit">Dater les actions du journal au tableau</button></form></div>')


_JOURNAL_REPLACED = ("Ses actions ne sont plus comptées : la feuille par joueuse tirée du journal a été remplacée par la "
                     "feuille importée ensuite, seule comptée")


def _video_journal_box_replaced(db: Session, match: Match, pending: dict) -> bool:
    """P2-2390 : le journal gardé avait donné une feuille par joueuse, remplacée depuis par une feuille importée (autre
    empreinte) : ses actions ne sont plus comptées nulle part — l'avis ne doit plus dire « comptées sans date »."""
    box = _box_score(db, match.id)
    return bool(pending.get("box_hash") and box is not None and box.csv_text
                and _journal_digest(box.csv_text) != pending["box_hash"])


def _journal_digest(text: str) -> str:
    from services import pending_video_journal as pvj
    return pvj.digest(text)


def _is_video_journal_box(db: Session, match: Match) -> bool:
    """P1-1579 : la feuille par joueuse enregistrée est celle tirée du journal à temps vidéo gardé (même empreinte)."""
    try:
        from analysis_product_routes import UPLOAD_DIR
        from services import pending_video_journal as pvj
        pending = pvj.load(UPLOAD_DIR, match.id)
        box = _box_score(db, match.id)
        return bool(pending and pending.get("box_hash") and box is not None and box.csv_text
                    and pvj.digest(box.csv_text) == pending["box_hash"])
    except Exception:  # noqa: BLE001 — en cas de doute : comportement d'avant (réunion avec la feuille enregistrée)
        return False


def _is_video_journal_team_sheet(db: Session, match: Match) -> bool:
    """P1-1579 : le tableau d'équipes enregistré est celui tiré du journal à temps vidéo gardé (même nom de source)."""
    try:
        from analysis_product_routes import UPLOAD_DIR
        from services import pending_video_journal as pvj
        pending = pvj.load(UPLOAD_DIR, match.id)
        row = db.scalar(select(MatchTeamSheet).where(MatchTeamSheet.match_id == match.id))
        return bool(pending and pending.get("team_label") and row is not None
                    and (row.source_name or "") == pending["team_label"][:200])
    except Exception:  # noqa: BLE001 — en cas de doute : comportement d'avant
        return False


def _saved_team_sheet(db: Session, match: Match, mode: str) -> dict | None:
    """Tableau d'équipes enregistré auquel « Ajouter » réunit les nouveaux ; pas celui tiré du journal non daté (P1-1579)."""
    if mode != "ajouter" or _is_video_journal_team_sheet(db, match):
        return None
    return _team_sheet(db, match)


def _last_video_workflow_status(db: Session, match: Match) -> str:
    """P2-1577 : statut de la dernière analyse vidéo du match (« complete », « failed »…), « » si aucune ou en cours."""
    from models import AnalysisJob
    from video_action_routes import workflow_active
    if workflow_active(db, match.id):
        return ""
    job = db.scalar(select(AnalysisJob).where(AnalysisJob.match_id == match.id, AnalysisJob.stage == "video_workflow")
                    .order_by(AnalysisJob.id.desc()))
    return str(job.status or "") if job is not None else ""


@router.post("/matches/{match_id}/codage/journal-video")
async def import_pending_video_journal(match_id: int, request: Request, db: Session = Depends(get_db)):
    """P1-1467 : réimporte le journal gardé (mêmes fichiers, mêmes réglages, mode remplacer) une fois le tableau lu.
    La feuille par joueuse et le tableau d'équipes TIRÉS de ce journal non daté sont retirés d'abord (sinon comptés à côté
    du codage), seulement s'ils n'ont pas changé depuis."""
    import io
    from starlette.datastructures import UploadFile as StarletteUpload
    from analysis_product_routes import UPLOAD_DIR
    from services import pending_video_journal as pvj
    _, match = _owned_match(match_id, request, db)
    pending = pvj.load(UPLOAD_DIR, match.id)
    if not pending:
        raise HTTPException(404, detail="Aucun journal à temps vidéo en attente pour ce match.")
    if not _scoreboard_readings(db, match):
        raise HTTPException(409, detail="L'analyse de la vidéo n'a pas encore lu le tableau : réessayez quand elle est terminée.")
    box = _box_score(db, match.id)
    if box is not None and pending["box_hash"] and pvj.digest(box.csv_text) == pending["box_hash"]:
        db.delete(box)
    sheet = db.scalar(select(MatchTeamSheet).where(MatchTeamSheet.match_id == match.id))
    if sheet is not None and pending["team_label"] and (sheet.source_name or "") == pending["team_label"][:200]:
        db.delete(sheet)
    db.flush()
    opts = pending["options"]
    files = [StarletteUpload(io.BytesIO(raw), filename=name) for name, raw in pending["files"]]
    text_opt = lambda k: str(opts.get(k) or "")[:200]  # noqa: E731
    list_opt = lambda k: [str(v)[:200] for v in (opts.get(k) or [])][:MAX_IMPORT_FILES] if isinstance(opts.get(k), list) else []  # noqa: E731
    # P1-1580 : actions datées ajoutées depuis (« Ajouter ») : le journal daté les complète (« Ajouter »), il ne les efface pas.
    coding = db.scalar(select(MatchStatCoding).where(MatchStatCoding.match_id == match.id))
    mode = "ajouter" if coding is not None and coding.event_count else "remplacer"
    response = await coding_import(match.id, request, files=files, mode=mode, equipe_a=text_opt("equipe_a"),
                               equipe_b=text_opt("equipe_b"), categorie=text_opt("categorie"),
                               notre_equipe=text_opt("notre_equipe"), equipe_fichiers=text_opt("equipe_fichiers"),
                               colonne_temps=text_opt("colonne_temps"), fichiers_inverses=[], periodes_fichiers=[],
                               periodes_absentes_zero="", equipes_fichiers=list_opt("equipes_fichiers"),
                               sigles_fichiers=list_opt("sigles_fichiers"), db=db)
    pvj.clear(UPLOAD_DIR, match.id)  # daté (en « Ajouter », coding_import le garde) : plus rien en attente
    return response


def _board_reader(db: Session, match: Match):
    """P1-1462 : lecteur du tableau à la demande sur la vidéo téléversée (None sans vidéo locale analysée)."""
    if not match.video_path or not _scoreboard_readings(db, match):
        return None
    from analysis_product_routes import UPLOAD_DIR
    from services.scoreboard_on_demand import board_reader_for
    return board_reader_for(db, match, UPLOAD_DIR)


def _detected_period_bounds(db: Session, match: Match) -> list[tuple[float, float]]:
    """Fenêtres vidéo des périodes détectées par l'analyse (lecture du tableau), si complètes ; [] sinon."""
    try:
        from analysis_result_clean_v2 import _period_rows
        from services.analysis_product import cached_snapshot
        from analytics.app_bridge import usable_period_bounds
        return usable_period_bounds(_period_rows(cached_snapshot(db, match)))
    except Exception:  # analyse absente ou incomplète : découpage par défaut, signalé dans le bandeau
        return []


def _box_score(db: Session, match_id: int) -> MatchBoxScore | None:
    return db.scalar(select(MatchBoxScore).where(MatchBoxScore.match_id == match_id))


def _split_box_scores(sources: list, aliases=None) -> tuple[list, list]:
    """Sépare les journaux d'événements des feuilles de totaux par joueuse (détectées à l'en-tête)."""
    from analytics import journal_layout, player_file
    from analytics.app_bridge import _decode
    from analytics.xlsx_import import is_workbook, xlsx_sheets
    events, boxes = [], []
    for name, raw in sources:
        if raw is None:
            events.append((name, raw))  # rejet signalé par la fusion
            continue
        if is_workbook(raw):
            # Toutes les feuilles du classeur (P1-48) : feuilles de totaux à part, le classeur entier va à la
            # fusion d'événements s'il contient au moins une autre feuille non vide (qui y sera lue ou signalée).
            try:
                sheets = [(n, t) for n, t in xlsx_sheets(raw) if t.replace(',', '').strip()]
            except ValueError:
                events.append((name, raw))
                continue
            multi = len(sheets) > 1
            sheets = [(n, player_file.as_box(n if multi else name, t, aliases) or t) for n, t in sheets]  # P1-925
            for sheet_name, text in sheets:
                if box_score.is_box_score(text):
                    boxes.append((f"{name} › {sheet_name}" if multi else name, text))
            if not sheets or any(not box_score.is_box_score(t) for _, t in sheets):
                events.append((name, raw))
            continue
        text = _decode(raw)
        text = player_file.as_box(name, text, aliases) or text  # P1-925 : « 5 Ana.csv »
        grid = journal_layout.marks_to_actions(text)
        if grid:  # P1-931 : grille d'actions cochées, sans temps
            events.append((name, grid.encode("utf-8")))
            continue
        (boxes if box_score.is_box_score(text) else events).append((name, text if box_score.is_box_score(text) else raw))
    return events, boxes


def _save_box_score(db: Session, match: Match, user: User, rows: list[dict]) -> None:
    box = _box_score(db, match.id)
    if not box:
        box = MatchBoxScore(match_id=match.id, owner_id=user.id)
        db.add(box)
    box.csv_text = box_score.to_csv(rows)
    box.player_count = len(rows)
    box.updated_at = datetime.now(timezone.utc)


def _box_hash(text) -> str:
    return hashlib.sha256(str(text or "").encode("utf-8")).hexdigest()


BOX_TEAM_MISSING_MARKER = "colonne equipe absente"


def _team_period_tabs(book: str, items, aliases) -> dict | None:
    """P3-2331 : {'A'|'B': {périodes}} quand TOUS les onglets d'un classeur (``items`` : [(« classeur › onglet », période)]) sont nommés par
    une équipe du match ET une période (« Granville Q1 », « Lille Q2 ») ; None sinon (fichiers séparés, onglet sans équipe, période hors 1–4)."""
    from analytics.app_bridge import team_and_period_in_name
    if not book or not aliases:
        return None
    out: dict[str, set] = {}
    for n, p in items:
        if " › " not in n:
            return None
        try:
            team, period = team_and_period_in_name(n.split(" › ")[-1], aliases)
        except Exception:
            return None
        if team not in ("A", "B") or not period or not str(period).isdecimal() or int(period) != int(p) or not 1 <= int(p) <= 4:
            return None
        out.setdefault(team, set()).add(int(p))
    return out or None


def _lone_period_key(name: str, aliases=None, sheet_ok: bool = False):
    """P1-1090 : ('Q', 1…4) ou ('MT', 1…2) pour un FICHIER par joueuse nommé par sa seule période (« Q2.csv », « 3e quart.xlsx », « MT1.csv »),
    sans équipe dans le nom ; None sinon (onglet de classeur, « Granville Q1 », nom ambigu).
    P1-2330 : ``sheet_ok`` — onglet « classeur.xlsx › Q2 » lu par le nom de l'onglet seul (appelant : tous les fichiers par joueuse sont des
    onglets d'UN même classeur)."""
    from analytics import bundle
    from analytics.app_bridge import period_from_name, team_and_period_in_name
    if " › " in str(name or ""):
        if not sheet_ok:
            return None
        name = str(name).split(" › ")[-1]
    try:
        if team_and_period_in_name(name, aliases)[0]:
            return None
    except Exception:
        return None
    half = bundle.half_of(name)[0]
    p = period_from_name(name)
    if half and not p:
        return ("MT", int(half))
    if p and not half and str(p).isdecimal() and 1 <= int(p) <= 4:
        return ("Q", int(p))
    return None


def _box_period_sheets(db: Session, match: Match, box_text=None) -> dict | None:
    """P1-1090 : feuilles d'une période gardées ({'kind', 'sheets': {période: [nom, texte]}}) ; None si absentes ou écrites pour une autre
    feuille par joueuse que celle enregistrée."""
    try:
        row = db.scalar(select(MatchBoxPeriodSheets).where(MatchBoxPeriodSheets.match_id == match.id))
        if box_text is None:
            box = _box_score(db, match.id)
            box_text = box.csv_text if box else None
        if not (row and box_text and row.box_hash == _box_hash(box_text)):
            return None
        data = json.loads(row.sheets_json or "{}")
        if data.get("summed"):  # P2-1562 : feuilles déjà additionnées (seuls leurs buts par période sont gardés)
            return None
        sheets = {int(k): (str(v[0]), str(v[1])) for k, v in (data.get("sheets") or {}).items()}
        return ({"kind": data.get("kind"), "sheets": sheets, "shown": data.get("shown")}
                if data.get("kind") in ("Q", "MT") and sheets else None)
    except Exception:
        return None


def _team_gives_whole_score(rows, goals: dict, team: dict | None) -> bool:
    """P3-1800 : buts de la feuille par joueuse complétés par le tableau d'équipes (somme des joueuses différente) et égaux,
    pour les deux équipes, aux buts du tableau : le score affiché est entièrement celui du tableau d'équipes."""
    if not team:
        return False
    sums = {T: sum(r.get("buts") or 0 for r in rows if r.get("equipe") == T) for T in ("A", "B")}
    try:
        return (any(goals[T] != sums[T] for T in ("A", "B"))
                and all(goals[T] is not None and goals[T] == (team.get(T) or {}).get("buts") for T in ("A", "B")))
    except (KeyError, TypeError, AttributeError):
        return False


def _team_sheet_wording(message: str) -> str:
    """P2-1618 : contrôle avec le tableau de score des buts d'un tableau de totaux par équipe importé seul : « tableau
    d'équipes », pas « feuille » (les règles du contrôle sont celles d'une feuille de totaux)."""
    for old, new in (("du total de la feuille importée", "du total du tableau d'équipes importé"),
                     ("au total de la feuille importée", "au total du tableau d'équipes importé"),
                     ("Le total de la feuille importée", "Le total du tableau d'équipes importé"),
                     ("le total de la feuille n'est", "le total du tableau d'équipes n'est"),
                     ("dans la feuille de totaux", "dans le tableau d'équipes"),
                     ("d'après la feuille, aucun but", "d'après le tableau d'équipes, aucun but")):
        message = message.replace(old, new)
    # P3-2811 (lacune 720 (3)) : « le total du tableau d'équipes n'est pas vérifié par le tableau » : « le tableau » se lisait
    # comme le tableau d'équipes qui vient d'être cité ; c'est le tableau de score lu par la vidéo qui ne le vérifie pas.
    for old in ("le total du tableau d'équipes n'est pas vérifié par le tableau.",
                "le total du tableau d'équipes n'est donc pas vérifié par le tableau."):
        message = message.replace(old, old[:-1] + " de score.")
    return message


def _sheet_period_goals_arg(db: Session, match: Match, box_text: str) -> dict | None:
    """P3-1617 : buts des feuilles par joueuse de période additionnées, pour ``score_check(sheet_period_goals=)``
    (``{'halves': True, …}`` pour des feuilles de mi-temps) ; None sans feuilles de période."""
    goals, halves = _box_period_goals(db, match, box_text)
    if not goals:
        return None
    return {**goals, "halves": True} if halves else dict(goals)


def _other_period_goals(goals_arg: dict | None, halves: bool) -> dict | None:
    """P3-1950 : buts par période de l'autre fichier importé ({période: {'A', 'B'}}), seulement s'il a le même découpage
    (quarts ou mi-temps) que le fichier contrôlé ; None sinon."""
    if not goals_arg:
        return None
    if halves and not goals_arg.get("halves"):
        # P2-2691 (sonde 709) : autre fichier par QUARTS, fichier contrôlé par mi-temps : MT1 = P1 + P2, MT2 = P3 + P4,
        # seulement quand les deux quarts ont leurs buts (une valeur absente n'est jamais prise pour zéro).
        out = {}
        for h, (q1, q2) in ((1, (1, 2)), (2, (3, 4))):
            a, b = goals_arg.get(q1), goals_arg.get(q2)
            try:
                out[h] = {T: int(a[T]) + int(b[T]) for T in ("A", "B")}
            except (KeyError, TypeError, ValueError):
                continue
        return out or None
    if bool(goals_arg.get("halves")) != bool(halves):
        return None
    return {k: v for k, v in goals_arg.items() if isinstance(k, int)} or None


def _box_period_goals_other(db: Session, match: Match, halves: bool) -> dict | None:
    """P3-1950 : buts par période des feuilles par joueuse additionnées (même découpage que le tableau d'équipes), None si la
    feuille n'est pas une somme de feuilles de période, ne couvre qu'une partie du match, ou a un autre découpage."""
    try:
        box = _box_score(db, match.id)
        if not (box and box.csv_text) or _box_partial_scope(db, match):
            return None
        goals, box_halves = _box_period_goals(db, match, box.csv_text)
    except Exception:
        return None
    return _other_period_goals({**goals, **({"halves": True} if box_halves else {})}, halves) if goals else None


def _with_coded_goals(goals_arg: dict | None, db: Session, match: Match) -> dict | None:
    """P3-2782 : buts codés par quart (``_coded_period_goals``) joints à ``sheet_period_goals`` (clé « coded »), pour que le
    contrôle du score avec le tableau lu dise quand le codage compte comme le tableau lu en retard sur les feuilles."""
    if not goals_arg:
        return goals_arg
    try:
        from analytics import events as ev
        coding = _coding(db, match.id)
        if not coding or not coding.csv_text:
            return goals_arg
        period_s, overtime_s = _period_settings(db, match.id)
        rows, _errors = ev.load_events(coding.csv_text or "", period_s=period_s, overtime_s=overtime_s)
        coded = _coded_period_goals(rows)
    except Exception:
        return goals_arg
    return {**goals_arg, "coded": coded} if coded else goals_arg


def _with_other_goals(goals_arg: dict | None, other: dict | None) -> dict | None:
    """P2-2674 : buts par période de l'autre fichier importé joints à ``sheet_period_goals`` (clé « other »)."""
    if not goals_arg or not other:
        return goals_arg
    return {**goals_arg, "other": {k: v for k, v in other.items() if k != "doc"}}


def _file_period_goals(db: Session, match: Match) -> list:
    """P2-2726 : buts par QUART de chaque fichier importé qui en donne (feuilles par joueuse de période additionnées,
    tableau d'équipes par période), pour les points clés (« meilleure période » / « régularité » du codage comparées aux
    fichiers). [{'doc': …, 'periodes': {p: {'A': n, 'B': n}}}] ; [] sinon (feuille partielle : non comparée). P2-2732 : fichiers par
    mi-temps gardés avec ``'mi_temps': True`` ({1: MT1, 2: MT2})."""
    out = []
    try:
        box = _box_score(db, match.id)
        if box and box.csv_text and not _box_partial_scope(db, match):
            goals, halves = _box_period_goals(db, match, box.csv_text)
            if goals and not halves:
                out.append({"doc": "feuilles par joueuse de période importées", "periodes": goals})
            elif goals:  # P2-2732 : feuilles de mi-temps, comparées aux deux quarts codés de chaque mi-temps
                out.append({"doc": "feuilles par joueuse de mi-temps importées", "periodes": goals, "mi_temps": True})
    except Exception:  # noqa: BLE001
        pass
    try:
        team = _team_period_goals_arg(_team_sheet(db, match))
        if team:
            out.append({"doc": "tableau d'équipes importé",
                        "periodes": {p: v for p, v in team.items() if isinstance(p, int)},
                        **({"mi_temps": True} if team.get("halves") else {})})  # P2-2732
    except Exception:  # noqa: BLE001
        pass
    return out


def _team_period_goals_arg(sheet: dict | None) -> dict | None:
    """P3-1720 : buts par période (ou mi-temps) d'un tableau de totaux par équipe importé seul, pour
    ``score_check(sheet_period_goals=)`` (``{'doc': 'tableau', …}`` : nommé « tableau d'équipes ») ; None sans score par période
    complet (une valeur manquante n'est jamais prise pour zéro)."""
    if not sheet:
        return None
    per, halves = sheet.get("periodes") or {}, False
    if not per and sheet.get("mi_temps"):
        per, halves = sheet["mi_temps"], True
    try:
        goals = {int(p): {T: int(v[T]) for T in ("A", "B")} for p, v in per.items() if int(p) <= (2 if halves else 4)}
    except (KeyError, TypeError, ValueError, AttributeError):
        return None
    if not goals:
        return None
    return {**goals, "doc": "tableau", **({"halves": True} if halves else {})}


def _box_period_goals(db: Session, match: Match, box_text: str) -> tuple[dict, bool]:
    """P2-1562 : buts par équipe de chaque feuille par joueuse de période additionnée dans la feuille enregistrée ({période: {'A', 'B'}}) ;
    {} si la feuille n'est pas une somme de feuilles de période (ou a changé depuis). Second élément : feuilles de mi-temps (P3-1563)."""
    try:
        row = db.scalar(select(MatchBoxPeriodSheets).where(MatchBoxPeriodSheets.match_id == match.id))
        if not (row and box_text and row.box_hash == _box_hash(box_text)):
            return {}, False
        data = json.loads(row.sheets_json or "{}")
        if not data.get("summed"):
            return {}, False
        return ({int(p): {T: (v.get(T) if isinstance(v.get(T), int) else None) for T in ("A", "B")}
                 for p, v in (data.get("goals") or {}).items()}, data.get("kind") == "MT")
    except Exception:
        return {}, False


def _save_box_period_sheets(db: Session, match: Match, user: User, pending: dict | None, box_text: str,
                            summed_goals: dict | None = None, summed_kind: str = "Q") -> None:
    row = db.scalar(select(MatchBoxPeriodSheets).where(MatchBoxPeriodSheets.match_id == match.id))
    if pending is None and summed_goals:  # P2-1562 : feuilles de période additionnées : leurs buts par période gardés
        if not row:
            row = MatchBoxPeriodSheets(match_id=match.id, owner_id=user.id)
            db.add(row)
        row.box_hash = _box_hash(box_text)
        row.sheets_json = json.dumps({"kind": "MT" if summed_kind == "MT" else "Q", "summed": True, "goals": {str(p): g for p, g in summed_goals.items()}})
        return
    if pending is None:
        if row:
            db.delete(row)
        return
    if not row:
        row = MatchBoxPeriodSheets(match_id=match.id, owner_id=user.id)
        db.add(row)
    row.box_hash = _box_hash(box_text)
    row.sheets_json = json.dumps({"kind": pending["kind"], "sheets": {str(k): list(v) for k, v in pending["sheets"].items()},
                                  "shown": pending.get("shown")})


def _int_or_none(value):
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def _shown_period(pending: dict) -> int:
    """P1-1103 : période de la feuille (ou du tableau) ENREGISTRÉE, celle qui est affichée tant qu'une période manque : la 1re importée,
    pas la plus petite (avant : « Q3.csv » importée d'abord puis « Q1.csv » ajoutée = « totaux affichés : ceux de Q1.csv », faux)."""
    shown = pending.get("shown")
    return int(shown) if isinstance(shown, int) and shown in pending["sheets"] else min(pending["sheets"])


def _period_list(kind: str, periods) -> str:
    from analytics.events import period_label  # P2-1183 : période 5 / 6 = « Prol. 1 / 2 »
    return ", ".join((f"MT{p}" if kind == "MT" else period_label(p)) for p in sorted(periods))


def _lone_periods_hint(names, aliases=None, saved_full=False) -> str:
    """P2-1110 : tableaux d'équipes de QUELQUES périodes, chacune lue dans le nom de son fichier (« Q1.csv » + « Q2.csv » + « Q3.csv »), refusés
    « scores différents … déclarer la période de chaque fichier » : la période était pourtant lue, et la déclarer ne suffisait pas (« P4
    manquante »). Phrase ajoutée au refus : périodes lues, périodes manquantes, comment compléter. Vide si les noms ne le permettent pas."""
    keys = {n: _lone_period_key(n, aliases) for n in names}
    if len(keys) < (1 if saved_full else 2) or not all(keys.values()) or len({k[0] for k in keys.values()}) != 1 or len(set(keys.values())) != len(keys):
        return ""
    kind = next(iter(keys.values()))[0]
    got = {k[1] for k in keys.values()}
    missing = [p for p in ((1, 2) if kind == "MT" else (1, 2, 3, 4)) if p not in got]
    if not missing:
        return ""
    full = (" Un tableau du match ENTIER est déjà enregistré : des tableaux de période ne s'additionnent pas à lui (il reste inchangé)."
            if saved_full else "")
    return (f" Périodes lues dans les noms des fichiers : {_period_list(kind, got)} ; manque(nt) : {_period_list(kind, missing)} — "
            f"rien n'est additionné tant qu'il en manque.{full} Pour des tableaux par période : les importer tous ensemble, ou importer un "
            "seul tableau (« Remplacer ») puis ajouter les autres un par un (« Ajouter ») : additionnés quand toutes les périodes sont là.")


def _box_period_note(db: Session, match: Match) -> str:
    """P1-1090 : la feuille par joueuse enregistrée est celle d'une partie du match seulement (périodes ajoutées une par une, incomplètes)."""
    pending = _box_period_sheets(db, match)
    if not pending:
        return ""
    kind, got = pending["kind"], set(pending["sheets"])
    missing = [p for p in ((1, 2) if kind == "MT" else (1, 2, 3, 4)) if p not in got]
    if not missing:
        return ""
    first = pending["sheets"][_shown_period(pending)][0]
    # P2-2380 (sonde 678) : « lus comme ceux du match » contredisait le reste du rapport (score final non mesuré, points clés « une
    # partie du match », P2-2370) ; et les buts des autres feuilles reçues (Q2.csv) n'apparaissaient nulle part.
    return (f" Attention : feuille par joueuse d'une partie du match seulement — reçue(s) : {_period_list(kind, got)} ; "
            f"manque(nt) : {_period_list(kind, missing)}. Les totaux affichés sont ceux de « {first[:40]} » seulement (pas ceux du "
            "match entier), jusqu'à ce que les feuilles manquantes soient ajoutées (« Ajouter ») : elles seront alors additionnées."
            + _pending_sheets_goals_text(db, match, pending))


def _pending_period_goals(db: Session, match: Match) -> dict | None:
    """P2-2852 : buts par QUART des feuilles par joueuse de période reçues, en attente des périodes manquantes (P1-1090), lus et
    vérifiés comme ``_pending_sheets_goals_text`` ; seulement pour des feuilles par quart et des buts tous présents (une case
    vide n'est jamais prise pour zéro). None sinon."""
    try:
        pending = _box_period_sheets(db, match)
        if not pending or pending.get("kind") != "Q":
            return None
        goals = _pending_goals_checked(db, match, pending)
        if not goals or any(not isinstance(g.get(T), int) for g in goals.values() for T in ("A", "B")):
            return None
        return {int(p): {T: int(g[T]) for T in ("A", "B")} for p, g in goals.items()}
    except Exception:
        return None


def _box_partial_with_pending(db: Session, match: Match, sheet: dict | None, names) -> str:
    """P2-2853 (sonde 725 YouTube : feuilles par joueuse Q1, Q2 reçues en attente de Q3, Q4 ; tableau d'équipes par mi-temps) :
    « feuille par joueuse non comparée à ce tableau : … » taisait que les feuilles reçues couvrent déjà des périodes entières du
    tableau (MT1 = P1 + P2) : leurs buts y sont comparés (« ; feuilles reçues comparées au tableau en MT1 : Granville 1 – 1
    Lille, tableau d'équipes de MT1 2 – 1 : écart pour Granville »). Rien n'est additionné ni corrigé ; '' sans feuille partielle."""
    partial = _box_partial_scope(db, match)
    if not partial or not sheet:
        return partial
    try:
        pend = _pending_period_goals(db, match)
        if not pend:
            return partial
        per, halves = sheet.get("periodes") or {}, False
        if not per and sheet.get("mi_temps"):
            per, halves = sheet["mi_temps"], True
        per = {int(k): v for k, v in per.items()}
        pairs = []
        for key, quarters in (((1, (1, 2)), (2, (3, 4))) if halves else tuple((q, (q,)) for q in (1, 2, 3, 4))):
            if key not in per or any(q not in pend for q in quarters):
                continue
            team = per[key]
            if not all(isinstance(team.get(T), int) for T in ("A", "B")):
                continue
            mine = {T: sum(pend[q][T] for q in quarters) for T in ("A", "B")}
            pairs.append((f"MT{key}" if halves else f"P{key}", mine, {T: team[T] for T in ("A", "B")}))
    except Exception:  # noqa: BLE001
        return partial
    if not pairs:
        return partial
    a, b = names
    labs = ", ".join(lab for lab, _m, _t in pairs)
    gaps = [(lab, m, t) for lab, m, t in pairs if m != t]
    if not gaps:
        return partial + f" ; feuilles reçues comparées au tableau en {labs} : mêmes buts"
    parts = []
    for lab, m, t in gaps:
        who = " et ".join(n for T, n in (("A", a), ("B", b)) if m[T] != t[T])
        parts.append(f"en {lab} : feuilles {a} {m['A']} – {m['B']} {b}, tableau d'équipes {t['A']} – {t['B']} (écart pour {who})")
    same = [lab for lab, m, t in pairs if m == t]
    return (partial + " ; feuilles reçues comparées au tableau" + (" " if len(parts) == 1 else " — ") + ", ".join(parts)
            + (f", mêmes buts en {', '.join(same)}" if same else ""))


def _pending_goals_checked(db: Session, match: Match, pending: dict) -> dict | None:
    """Buts de chaque feuille de période reçue ({période: {'A', 'B'}}), None si une feuille ne se lit pas ou si la lecture de la
    feuille affichée ne redonne pas exactement les buts enregistrés (équipes mal reconnues)."""
    kind, sheets = pending["kind"], pending["sheets"]
    if len(sheets) < 2:
        return None
    a, b = _names(match, _coding(db, match.id))
    goals = box_score.period_goal_totals([(nm, p, t) for p, (nm, t) in sorted(sheets.items())], team_aliases(a, b) or None,
                                         names={"A": a, "B": b})
    if not goals or set(goals) != set(sheets):
        return None
    box = _box_score(db, match.id)
    stored = box_score.from_csv(box.csv_text) if box and box.csv_text else []
    shown = goals.get(_shown_period(pending)) or {}
    for T in ("A", "B"):
        mine = [r for r in stored if r.get("equipe") == T]
        if not mine or any("buts" not in r for r in mine) or shown.get(T) != sum(r["buts"] for r in mine):
            return None
    return goals


def _pending_sheets_goals_text(db: Session, match: Match, pending: dict) -> str:
    """P2-2380 : buts de chaque feuille par joueuse de période reçue (en attente des périodes manquantes) et leur somme, lus avec les
    mêmes noms d'équipe que la feuille enregistrée. '' si une feuille ne se lit pas, ou si la lecture de la feuille affichée ne redonne
    pas exactement les buts enregistrés (équipes mal reconnues : rien n'est affiché plutôt qu'un chiffre douteux)."""
    try:
        kind, sheets = pending["kind"], pending["sheets"]
        goals = _pending_goals_checked(db, match, pending)
        if not goals:
            return ""
        a, b = _names(match, _coding(db, match.id))
        def score(g):
            return " – ".join("?" if g.get(T) is None else str(g[T]) for T in ("A", "B"))
        parts = " ; ".join(f"{_period_list(kind, [p])} (« {sheets[p][0][:30]} ») {a} {score(goals[p])} {b}" for p in sorted(goals))
        total = {T: (None if any(goals[p][T] is None for p in goals) else sum(goals[p][T] for p in goals)) for T in ("A", "B")}
        return (f" Buts par feuille reçue : {parts} — total des périodes reçues ({_period_list(kind, goals)}) : {a} {score(total)} {b}"
                " (« ? » : case « buts » vide, jamais comptée zéro ; pas le score du match entier).")
    except Exception:
        return ""


def _box_partial_scope(db: Session, match: Match) -> str:
    """P3-1891 (sonde 629, `sonde_deux_fichiers.py --feuilles q12 --tableaux ecart`) : feuille par joueuse d'une partie du match seulement
    (feuilles de période en attente, P1-1090) comparée au tableau d'équipes du match ENTIER : « Granville 3 dans le tableau, 1 sur la
    feuille par joueuse (2 buts de cette équipe sans joueuse sur la feuille) », « tableau d'équipes importé, qui compte aussi des buts
    sans joueuse » — faux, les buts manquants sont ceux des périodes absentes. Renvoie « la feuille par joueuse ne couvre qu'une partie
    du match (totaux de « Q1.csv » ; manque(nt) : P3, P4) », ou '' (feuille du match entier)."""
    try:
        pending = _box_period_sheets(db, match)
        if not pending:
            return ""
        kind, got = pending["kind"], set(pending["sheets"])
        missing = [p for p in ((1, 2) if kind == "MT" else (1, 2, 3, 4)) if p not in got]
        if not missing:
            return ""
        shown = _shown_period(pending)
        first = pending["sheets"][shown][0]
        # P2-2683 (sonde 708 : feuilles « Q1 » et « Q2 » d'un classeur, P3 / P4 absentes) : « totaux de « stats.xlsx › Q1 » ;
        # manque(nt) : P3, P4 » laissait croire P2 comptée ; seule la feuille affichée l'est, les autres reçues attendent.
        waiting = sorted(p for p in got if p != shown)
        held = (f" ({_period_list(kind, [shown])}) seulement ; {_period_list(kind, waiting)} "
                f"{'reçue' if len(waiting) == 1 else 'reçues'}, pas encore {'additionnée' if len(waiting) == 1 else 'additionnées'}"
                if waiting else "")
        return (f"la feuille par joueuse ne couvre qu'une partie du match (totaux de « {first[:40]} »{held} ; "
                f"manque(nt) : {_period_list(kind, missing)})")
    except Exception:
        return ""


def _read_team_sheet_source(raw, aliases):
    """P2-507 : octets d'un fichier importé -> tableau de totaux par équipe lu (``analytics.team_sheet``), sinon None.
    Classeur : seulement s'il n'a qu'une feuille non vide."""
    if raw is None:
        return None
    from analytics.app_bridge import _decode
    from analytics.xlsx_import import is_workbook, xlsx_sheets
    try:
        if is_workbook(raw):
            sheets = [t for _, t in xlsx_sheets(raw) if t.replace(",", "").strip()]
            if len(sheets) != 1:
                return None
            text = sheets[0]
        else:
            text = _decode(raw)
        return team_sheet_mod.read_team_sheet(text, aliases)
    except Exception:
        return None


def _period_sheets_summing_to_coded(side_sheets, merged, events):
    """P2-798 / P2-803 : tableaux d'équipes non déclarés réunis (même score) dont la SOMME des scores est exactement le
    score codé, différent de leur score commun -> cette somme {'A', 'B'} (tableaux de période probables) ; sinon None.
    Tirs au but exclus du score codé."""
    from analytics.events import SHOOTOUT
    if merged is None or len(side_sheets) < 2:
        return None
    coded = {T: sum(1 for e in events or [] if e.get("type") == "tir" and e.get("issue") == "but"
                    and e.get("equipe") == T and e.get("situation") != SHOOTOUT) for T in ("A", "B")}
    total = {T: sum(s[T]["buts"] for _, s in side_sheets) for T in ("A", "B")}
    return total if total == coded and coded != {T: merged[T]["buts"] for T in ("A", "B")} else None


def _workbook_team_sheets(name, raw, aliases):
    """P2-799 : classeur de PLUSIEURS feuilles (actions + « Équipes » / « Bilan ») : ses feuilles qui sont des tableaux
    de totaux par équipe -> [(« fichier.xlsx › feuille », tableau lu)]. Avant : seule la feuille seule d'un classeur
    était lue comme tableau d'équipes ; à côté des feuilles d'actions, elle ne servait qu'au contrôle du score puis
    disparaissait sans un mot (fichier CSV séparé : enregistré depuis P2-794). Libellé identique à celui de la fusion
    (``workbook_parts``)."""
    from analytics.xlsx_import import is_workbook, xlsx_sheets
    try:
        if raw is None or not is_workbook(raw):
            return []
        sheets = [(n, t) for n, t in xlsx_sheets(raw) if t.replace(",", "").strip()]
        if len(sheets) < 2:
            return []
        out = []
        for sheet_name, text in sheets:
            sheet = team_sheet_mod.read_team_sheet(text, aliases)
            if sheet is not None:
                out.append((f"{name} › {sheet_name}"[:120], sheet))
        return out
    except Exception:
        return []


def _save_team_sheet(db: Session, match: Match, user: User, sheet: dict, label: str) -> None:
    row = db.scalar(select(MatchTeamSheet).where(MatchTeamSheet.match_id == match.id))
    if not row:
        row = MatchTeamSheet(match_id=match.id, owner_id=user.id)
        db.add(row)
    row.sheet_json = team_sheet_mod.to_json(sheet)
    row.source_name = str(label or "")[:200]
    row.updated_at = datetime.now(timezone.utc)


def _team_period_sheets(db: Session, match: Match) -> dict | None:
    """P1-1091 : tableaux d'équipes d'un quart ou d'une mi-temps gardés ({'kind': 'Q'|'MT', 'sheets': {période: (nom, tableau, texte)}}) ;
    None si absents ou écrits pour un autre tableau que celui enregistré."""
    try:
        row = db.scalar(select(MatchTeamPeriodSheets).where(MatchTeamPeriodSheets.match_id == match.id))
        saved = db.scalar(select(MatchTeamSheet).where(MatchTeamSheet.match_id == match.id))
        if not (row and saved and saved.sheet_json and row.sheet_hash == _box_hash(saved.sheet_json)):
            return None
        data = json.loads(row.sheets_json or "{}")
        sheets = {int(k): (str(v[0]), team_sheet_mod.from_json(v[1]), str(v[2])) for k, v in (data.get("sheets") or {}).items()}
        ok = data.get("kind") in ("Q", "MT") and sheets and all(sh is not None for _, sh, _ in sheets.values())
        return {"kind": data["kind"], "sheets": sheets, "shown": data.get("shown")} if ok else None
    except Exception:
        return None


def _save_team_period_sheets(db: Session, match: Match, user: User, pending: dict | None) -> None:
    row = db.scalar(select(MatchTeamPeriodSheets).where(MatchTeamPeriodSheets.match_id == match.id))
    if pending is None:
        if row:
            db.delete(row)
        return
    if not row:
        row = MatchTeamPeriodSheets(match_id=match.id, owner_id=user.id)
        db.add(row)
    saved = db.scalar(select(MatchTeamSheet).where(MatchTeamSheet.match_id == match.id))
    row.sheet_hash = _box_hash(saved.sheet_json if saved else "")
    row.sheets_json = json.dumps({"kind": pending["kind"], "sheets": {str(p): [n, team_sheet_mod.to_json(sh), raw]
                                                                     for p, (n, sh, raw) in pending["sheets"].items()},
                                  "shown": pending.get("shown")})


def _sheet_forms(db: Session, match: Match, revision) -> dict | None:
    """P2-1072 : formes des feuilles d'un quart du codage enregistré ; None si absentes ou écrites pour une autre révision du codage."""
    try:
        row = db.scalar(select(MatchStatSheetForms).where(MatchStatSheetForms.match_id == match.id))
        if not (row and int(row.revision or 0) == int(revision or 0)):
            return None
        data = json.loads(row.forms_json or "{}")
        keys = data.get("keys")
        if not isinstance(keys, dict):
            return None
        return {"keys": {str(k): bool(v) for k, v in keys.items()}, "complete": bool(data.get("complete"))}
    except Exception:
        return None


def _kept_acronyms_html(kept) -> str:
    """P2-1325 : bandeau d'import : sigles lus avec le choix gardé d'un import précédent (P2-1320), pour qu'un choix ancien et faux
    se voie (à changer dans la liste du sigle au prochain import)."""
    if not isinstance(kept, dict) or not kept:
        return ''
    said = ", ".join(f"{escape(str(code))[:8]} = {'notre équipe' if side == 'A' else 'adversaire'}"
                     for code, side in sorted(kept.items()) if side in ("A", "B"))
    return (f' <span id="keptAcronyms">Sigle{"s" if len(kept) > 1 else ""} lu{"s" if len(kept) > 1 else ""} avec le choix gardé '
            f'd’un import précédent : {said} (à changer dans la liste du sigle au prochain import si c’est faux).</span>') if said else ''


def _remembered_acronyms(db: Session, match_id: int) -> dict:
    """P2-1320 : sigles déclarés à un import précédent de ce match ({'luc': 'A'}) ; ligne absente ou illisible : {}."""
    row = db.scalar(select(MatchDeclaredAcronyms).where(MatchDeclaredAcronyms.match_id == match_id))
    try:
        data = json.loads(row.acronyms_json or "{}") if row else {}
    except (TypeError, ValueError):
        return {}
    return {str(k): v for k, v in data.items() if v in ("A", "B")} if isinstance(data, dict) else {}


def _merged_acronyms(db: Session, match: Match, user, declared: dict, cleared: set) -> dict:
    """P2-1320 : sigles gardés de ce match, moins ceux remis à « non précisé », plus (prioritaires) ceux déclarés à cet import.
    La ligne mise à jour est seulement ajoutée à la session : enregistrée avec l'import réussi (un import refusé n'écrit rien)."""
    remembered = _remembered_acronyms(db, match.id)
    merged = {**{k: v for k, v in remembered.items() if k not in cleared}, **(declared or {})}
    if merged != remembered:
        row = db.scalar(select(MatchDeclaredAcronyms).where(MatchDeclaredAcronyms.match_id == match.id))
        if row is None:
            row = MatchDeclaredAcronyms(match_id=match.id, owner_id=user.id)
            db.add(row)
        row.acronyms_json = json.dumps(merged, sort_keys=True)
    return merged


def _save_sheet_forms(db: Session, match: Match, user: User, forms: dict, revision: int) -> None:
    row = db.scalar(select(MatchStatSheetForms).where(MatchStatSheetForms.match_id == match.id))
    if not row:
        row = MatchStatSheetForms(match_id=match.id, owner_id=user.id)
        db.add(row)
    row.revision = int(revision or 0)
    row.forms_json = json.dumps({"keys": dict(forms.get("keys") or {}), "complete": bool(forms.get("complete"))})


def _team_sheet(db: Session, match: Match) -> dict | None:
    """P2-507 : tableau de totaux par équipe importé (None si aucun ou illisible)."""
    try:
        row = db.scalar(select(MatchTeamSheet).where(MatchTeamSheet.match_id == match.id))
        sheet = team_sheet_mod.from_json(row.sheet_json) if row else None
    except Exception:
        return None
    if sheet and any(str(n).startswith(_JOURNAL_TEAM_NOTE) for n in sheet.get("non_lus") or []):
        # P3-1952 (sonde 635 `--sans-chrono --dater-fin --tableaux mt-ecart`) : note de l'import « journal à temps vidéo non
        # daté … une fois daté au tableau, ses actions seront comparées à ce tableau » encore affichée après le clic « Dater
        # les actions du journal au tableau » (journal daté, plus rien en attente) : retirée quand le journal n'est plus en attente.
        try:
            from analysis_product_routes import UPLOAD_DIR
            from services import pending_video_journal as pvj
            still_pending = bool(pvj.load(UPLOAD_DIR, match.id))
        except Exception:  # noqa: BLE001 — en cas de doute : note gardée
            still_pending = True
        if not still_pending:
            sheet["non_lus"] = [n for n in sheet["non_lus"] if not str(n).startswith(_JOURNAL_TEAM_NOTE)]
    return sheet


_JOURNAL_TEAM_NOTE = "tableau d'équipes tiré du journal à temps vidéo non daté remplacé par le tableau importé"


def _team_sheet_scope(db: Session, match: Match, events):
    """P1-1104 : tableau d'équipes d'une partie du match seulement (quarts ajoutés un par un, incomplets) : (actions codées de SA période, texte) ;
    sinon (events, ""). Avant : un tableau de Q1 comparé à tout le match (« score du tableau 2 – 1, buts codés 9 – 7 »)."""
    pending = _team_period_sheets(db, match)
    if not pending or not isinstance(pending.get("shown"), int) or pending["shown"] not in pending["sheets"]:
        return events, ""
    need = (1, 2) if pending["kind"] == "MT" else (1, 2, 3, 4)
    if all(p in pending["sheets"] for p in need):
        return events, ""
    shown = pending["shown"]
    quarters = {shown} if pending["kind"] == "Q" else ({1, 2} if shown == 1 else {3, 4})
    scoped = [e for e in events or [] if _int_or_none(e.get("periode")) in quarters]
    return scoped, "tableau comparé aux seules actions codées en " + ", ".join(f"P{q}" for q in sorted(quarters))


def _team_sheet_gaps_note(sheet: dict, coding, db: Session, match: Match, names: dict) -> str:
    """P2-795 : écarts tableau d'équipes / actions codées, repris dans le README de l'export (vide sans codage)."""
    if not (coding and coding.event_count):
        return ""
    try:
        from analytics.events import load_events, split_shootout
        period_s, overtime_s = _period_settings(db, match.id)
        events, _ = split_shootout(load_events(coding.csv_text or "", period_s=period_s, overtime_s=overtime_s)[0])
        events, scope = _team_sheet_scope(db, match, events)  # P1-1104
        gaps = team_sheet_mod.coding_gaps(sheet, events, names, refilmed=_refilmed_merges(match, coding)) if events else []
        if gaps and scope:
            gaps.append(scope)
    except Exception:
        return ""
    return (" ; écarts avec les actions codées (à vérifier, rien n'est corrigé) : " + " ; ".join(gaps)) if gaps else ""


def _join_notes(notes) -> str:
    """P3-1568 : notes « À vérifier » jointes par « ; » sans « ). ; » : le point final de chaque phrase est retiré
    (pas les points de suspension), un seul point à la fin si une note en avait un."""
    notes = [str(n).strip() for n in notes if str(n).strip()]
    dotted = any(n.endswith(".") for n in notes)
    parts = [n[:-1] if n.endswith(".") and not n.endswith("...") else n for n in notes]
    text = " ; ".join(parts)
    return text + "." if dotted and not text.endswith(".") else text


def _player_sheet_goals(box_rows) -> dict | None:
    """Buts par équipe de la feuille par joueuse (somme des lignes) ; None si une équipe n'a pas de ligne ou une case « buts » vide."""
    out = {}
    for T in ("A", "B"):
        mine = [r for r in (box_rows or []) if isinstance(r, dict) and r.get("equipe") == T]
        if not mine or not all(isinstance(r.get("buts"), (int, float)) for r in mine):
            return None
        out[T] = int(sum(r["buts"] for r in mine))
    return out


def _player_sheet_like_coding(box_rows, coded_goals) -> str:
    """P2-2723 (sonde 712 `sonde_youtube_capture.py --avant-capture --feuilles juste --tableaux ecart --xml --duree 8`) : « score du
    tableau 2 – 1, buts codés 1 – 1 : but manquant, en trop ou mal attribué ? » sans dire que la feuille par joueuse importée compte
    aussi 1 – 1, comme le codage (l'en-tête le disait, avec le tableau de score lu). Constat seulement (rien n'est conclu ni corrigé)."""
    sums = _player_sheet_goals(box_rows)
    if not sums or not coded_goals or any(coded_goals.get(T) is None for T in ("A", "B")):
        return ""
    if any(int(coded_goals[T]) != sums[T] for T in ("A", "B")):
        return ""
    return f" — la feuille par joueuse importée compte aussi {sums['A']} – {sums['B']}, comme le codage"


def _team_sheet_section(sheet: dict, names: tuple[str, str], coded_goals: dict | None, events=None, scope: str = "",
                        box_rows=None, board_notes=None, refilmed=None, video_end=None, unfilmed_pieces=None,
                        box_partial: str = "", other_goals=None, board=None, rejected=None,
                        rejected_gap: str = "") -> str:
    """P2-507 : section « Tableau d'équipes importé » du rapport : comparatif tel qu'importé, score par période,
    incohérences internes et, s'il y a un codage, écart de score avec les buts codés — tous « à vérifier »."""
    label = {"A": names[0], "B": names[1]}
    notes = team_sheet_mod.named_notes(sheet.get("verifier"), label) + ([scope] if scope else [])  # P3-1561
    if box_partial and box_rows:  # P3-1891 : feuille d'une partie du match seulement : ses totaux ne se comparent pas au tableau
        notes.append(f"feuille par joueuse non comparée à ce tableau : {box_partial}")
    else:
        notes += team_sheet_mod.box_gaps(sheet, box_rows or [], label, more_goals=True,
                                         coded=coded_goals)  # P1-1214, P3-1691, P3-2730 : écarts avec la feuille par joueuse
    if coded_goals is not None and (coded_goals["A"], coded_goals["B"]) != (sheet["A"]["buts"], sheet["B"]["buts"]):
        notes.append(f"score du tableau {team_sheet_mod.score(sheet)}, buts codés {coded_goals['A']} – "
                     f"{coded_goals['B']} : " + (rejected_gap or "but manquant, en trop ou mal attribué ?"
                                                  + ("" if box_partial else _player_sheet_like_coding(box_rows, coded_goals))))  # P2-2681, P2-2723
    if coded_goals is not None:  # P2-1567 : score par période (ou mi-temps) du tableau comparé aux buts codés de chaque période
        per_goals, halves = sheet.get("periodes") or {}, False
        if not per_goals and sheet.get("mi_temps"):
            per_goals, halves = sheet["mi_temps"], True
        notes += box_score.period_goal_checks(per_goals, events or [], label, halves=halves, doc="tableau",
                                              video_end=video_end, unfilmed_pieces=unfilmed_pieces,  # P3-1690, P3-1840 : comme les feuilles de période (P3-1642 / P3-1661)
                                              other=other_goals,  # P3-1950
                                              observations=board[0] if board else None,  # P3-2301
                                              board_side=board[1] if board else None,
                                              rejected=rejected)  # P2-2670
    notes += box_score.shorten_repeated_end_verdict(notes, board_notes)  # P2-1566 ; P3-2810 : score par période du tableau comparé au tableau de score lu en fin de période
    gaps = team_sheet_mod.coding_gaps(sheet, events or [], label, refilmed=refilmed)  # P2-795, P3-1631
    per = team_sheet_mod.periods_text(sheet, label)
    return ('<section id="tableauEquipes"><h2>Tableau de totaux par équipe importé</h2>'
            f'<p class="sub">Score {escape(names[0])} {escape(team_sheet_mod.score(sheet))} {escape(names[1])} (tel qu\'importé).'
            + (f" {escape(per)}." if per else "") + '</p>'
            + team_sheet_mod.comparison_html(sheet, label)
            + ('<p class="sub">À vérifier : ' + escape(_join_notes(notes)) + '</p>' if notes else '')
            + ('<div id="tableauEquipesEcarts"><p class="sub">Écarts avec les actions codées, à vérifier (action non '
               'codée, en trop ou mal attribuée ? lignes rejetées à l\'import non comptées ; rien n\'est corrigé) :</p><ul>'
               + "".join(f"<li>{escape(g)}</li>" for g in gaps) + '</ul></div>' if gaps else '')
            + ('<p class="sub">Non lu : ' + escape(" ; ".join(sheet.get("non_lus") or [])) + '</p>'
               if sheet.get("non_lus") else '')
            + '</section>')


def _box_rows(db: Session, match: Match) -> list:
    """Lignes de la feuille de totaux importée (vide si aucune ou illisible)."""
    try:
        box = _box_score(db, match.id)
        return box_score.from_csv(box.csv_text) if box and box.csv_text else []
    except Exception:
        return []


def _box_only_banner(db: Session, match: Match, names: tuple[str, str]) -> str:
    """P1-316 : match dont la seule donnée est une feuille de totaux par joueuse (feuille officielle importée) — le
    bandeau disait « toutes les statistiques ci-dessous sont non mesurées » et renvoyait vers l'import d'un fichier
    déjà importé. Il dit maintenant ce que contient la feuille (buts par équipe = somme des lignes de joueuses, telle
    qu'importée) et pourquoi les sections construites sur la chronologie des actions restent « – »."""
    box = _box_score(db, match.id)
    rows = box_score.from_csv(box.csv_text) if box and box.csv_text else []
    if not rows:
        return ""
    totals = box_score.team_totals(rows)
    goals = {T: totals[T].get("buts") for T in ("A", "B")}
    full = team_sheet_mod.complete_goals(goals, _team_sheet(db, match))
    from_sheet, goals = full != goals, full
    team = _team_sheet(db, match) if from_sheet else None
    # P3-1822 : tableau plus grand pour une équipe, plus petit pour l'autre : buts pris dans les deux fichiers, dit
    mixed = bool(team) and any(goals[T] != (team.get(T) or {}).get("buts") for T in ("A", "B"))
    mixed_txt = ""
    if mixed:
        extra = _final_score_team_sheet_doubt(team, goals, totals, True)
        mixed_txt = ("tableau d'équipes importé et feuille par joueuse : pour chaque équipe, le fichier qui compte le plus de "
                     "buts" + (extra[extra.find(" ; "):] if extra else ""))
    known = [T for T in ("A", "B") if goals[T] is not None]
    g = {T: "?" if goals[T] is None else goals[T] for T in ("A", "B")}
    _q = lambda v: "?" if v is None else v  # noqa: E731
    score = (f" ; buts {names[0]} {g['A']} – {g['B']} {names[1]} ("
             + (mixed_txt if mixed else ("tableau d'équipes importé ; " + _box_partial_scope(db, match)  # P3-1891
                                          if from_sheet and _box_partial_scope(db, match) else
                                          "tableau d'équipes importé, qui compte aussi des buts sans joueuse ; feuille par "  # P3-2152
                                          f"joueuse : {_q(totals['A'].get('buts'))} – {_q(totals['B'].get('buts'))}") if from_sheet else
                "somme des lignes de joueuses de la feuille, telle qu'importée"
                + (" ; " + _box_partial_scope(db, match) if _box_partial_scope(db, match) else "")) + ("" if len(known) == 2 else " ; « ? » : équipe absente de la feuille, buts inconnus")
             + ")" if known else "")
    n = len(rows)
    # P3-2073 (sonde 647) : tableau de totaux par équipe importé AUSSI (feuilles par joueuse + tableaux d'équipes) : « seule une
    # feuille … est importée » était faux ; les deux fichiers sont dits, chacun détaillé en fin de rapport.
    if _team_sheet(db, match):
        return (f"Aucun codage action par action pour ce match : seuls une feuille de totaux par joueuse "
                f"({n} {'joueuse' if n < 2 else 'joueuses'}{score}) et un tableau de totaux par équipe sont importés, "
                "détaillés en fin de rapport (« Feuille de match importée », « Tableau de totaux par équipe importé »). "
                "Les sections construites sur la chronologie des actions (score par période, tirs localisés, "
                "supériorités, possessions…) restent non mesurées (« – ») : coder le match ou importer le journal des "
                "actions pour les obtenir." + _box_period_note(db, match))
    return (f"Aucun codage action par action pour ce match : seule une feuille de totaux par joueuse est importée "
            f"({n} {'joueuse' if n < 2 else 'joueuses'}{score}), détaillée en fin de rapport (« Feuille de match "
            "importée »). Les sections construites sur la chronologie des actions (score par période, tirs localisés, "
            "supériorités, possessions…) restent non mesurées (« – ») : coder le match ou importer le journal des "
            "actions pour les obtenir." + _box_period_note(db, match))


def _team_sheet_banner(db: Session, match: Match, names: tuple[str, str]) -> str:
    """P2-507 : match dont la seule donnée est un tableau de totaux par équipe importé."""
    sheet = _team_sheet(db, match)
    if not sheet:
        return ""
    return (f"Aucun codage action par action pour ce match : seul un tableau de totaux par équipe est importé (score "
            f"{names[0]} {team_sheet_mod.score(sheet)} {names[1]}, tel qu'importé), détaillé en fin de rapport "
            "(« Tableau de totaux par équipe importé »). Les sections construites sur les actions ou les joueuses "
            "(chronologie, tirs localisés, supériorités, fiches joueuses…) restent non mesurées (« – ») : coder le "
            "match ou importer le journal des actions pour les obtenir.")


def _team_sheet_only_score(db: Session, match: Match, text: str, period_s: int, overtime_s) -> str:
    """P2-507 : score d'en-tête d'un match sans action codée, d'après le tableau d'équipes importé."""
    from analytics.events import load_events
    try:
        if load_events(text or "", period_s=period_s, overtime_s=overtime_s)[0]:
            return ""
    except Exception:
        return ""
    return team_sheet_mod.score(_team_sheet(db, match))


def _box_only_score(db: Session, match: Match, text: str, period_s: int, overtime_s) -> str:
    """P2-275 : en-tête du rapport d'un match à feuille de totaux seule — il affichait « – – – » alors que la feuille
    donne les buts des deux équipes (bandeau et listes de matchs : « 3 – 1 »). Score = somme des lignes de joueuses,
    seulement si la feuille donne les buts de CHAQUE joueuse des deux équipes ; sinon rien (l'en-tête reste « – »)."""
    from analytics.events import load_events
    try:
        if load_events(text or "", period_s=period_s, overtime_s=overtime_s)[0]:
            return ""
        box = _box_score(db, match.id)
        rows = box_score.from_csv(box.csv_text) if box and box.csv_text else []
    except Exception:
        return ""
    goals = []
    for T in ("A", "B"):
        mine = [r for r in rows if r.get("equipe") == T]
        if not mine or not all("buts" in r for r in mine):
            return ""
        goals.append(sum(r["buts"] for r in mine))
    full = team_sheet_mod.complete_goals(dict(zip("AB", goals)), _team_sheet(db, match))
    if full == dict(zip("AB", goals)) and _box_partial_scope(db, match):
        return ""  # P3-2142 : totaux d'une période (« Q1.csv ») : jamais le score de l'en-tête (dit par ``_partial_box_goals_note``)
    return f"{full['A']} – {full['B']}"


def _box_score_conceded_doubt(db: Session, match: Match, names: tuple[str, str]) -> str:
    """P1-2421 (sonde 682) : score de l'en-tête lu dans la feuille par joueuse (« 2 – 1 feuille de totaux ») donné sans réserve alors
    que les gardiennes d'une équipe y encaissent PLUS de buts que l'adversaire n'en marque (3 pour 1) : chaque but encaissé est un but
    de l'adversaire, donc la feuille est fausse quelque part et le score n'est pas sûr. Phrase « à vérifier », '' sinon. Moins de buts
    encaissés que de buts adverses (but dans le but vide, gardienne non notée) ne touche pas le score : rien. Rien n'est corrigé."""
    try:
        rows = _box_rows(db, match)
        if not rows or _box_partial_scope(db, match):
            return ""
        totals = box_score.team_totals(rows)
        sums = {T: totals[T].get("buts") for T in ("A", "B")}
        if None in sums.values():
            return ""
        full = team_sheet_mod.complete_goals(sums, _team_sheet(db, match))
    except Exception:
        return ""
    label = dict(zip("AB", names))
    out = []
    for T, O in (("A", "B"), ("B", "A")):
        conceded = totals[T].get("buts_encaisses")
        theirs = [r for r in rows if r.get("equipe") == O]
        if conceded is None or not theirs or not all("buts" in r for r in theirs) or conceded <= full[O]:
            continue
        out.append(f"les gardiennes de {label[T]} encaissent {conceded} buts sur la feuille, {label[O]} n'en marque que {full[O]}")
    if not out:
        return ""
    return ("À vérifier : " + " ; ".join(out) + " (chaque but encaissé est un but de l'adversaire : buteuse non notée ou buts "
            "encaissés mal reportés) — score de la feuille pas sûr.")


def _partial_box_goals_note(db: Session, match: Match, names: tuple[str, str]) -> str:
    """P3-2142 (sonde 654, `sonde_deux_fichiers.py --sans-xml --feuilles q12`) : feuilles par joueuse « Q1.csv » + « Q2.csv » seulement,
    sans codage ni tableau d'équipes qui complète les buts : l'en-tête de la page Statistiques affichait « Granville 1 – 0 feuille de
    totaux Lille » (totaux de « Q1.csv », P1-1090) et « Évolution du score » un « Score final 1 – 0 ». Phrase de la section, '' sinon."""
    try:
        rows = _box_rows(db, match)
        partial = _box_partial_scope(db, match) if rows else ""
        if not partial:
            return ""
        totals = box_score.team_totals(rows)
        sums = {T: totals[T].get("buts") for T in ("A", "B")}
        if None in sums.values() or team_sheet_mod.complete_goals(sums, _team_sheet(db, match)) != sums:
            return ""
    except Exception:
        return ""
    return (f"Score final non mesuré : {partial} — buts {names[0]} {sums['A']} – {sums['B']} {names[1]} dans "
            "ces totaux, pas ceux du match entier (rien n'est additionné tant qu'une période manque). Déroulé du score (temps en tête, "
            "séries, égalisations) non mesuré : la feuille ne donne pas l'instant de chaque but.")


def _box_only_score_source(db: Session, match: Match) -> str:
    """Source du score de l'en-tête sans codage (« feuille de totaux » par défaut, '') : P3-1822 — le score complété par le
    tableau d'équipes était donné comme « feuille de totaux » (« 2 – 2 feuille de totaux » alors que la feuille dit 1 – 2 et le
    tableau 2 – 1)."""
    rows = _box_rows(db, match)
    if not rows:
        return "tableau d'équipes"
    try:
        totals = box_score.team_totals(rows)
        sums = {T: totals[T].get("buts") for T in ("A", "B")}
        team = _team_sheet(db, match)
        full = team_sheet_mod.complete_goals(sums, team)
    except Exception:
        return ""
    if full == sums:
        return ""
    if all(full[T] == (team.get(T) or {}).get("buts") for T in ("A", "B")):
        return "tableau d'équipes"
    return "feuille de totaux et tableau d'équipes"


def _imported_final_score(db: Session, match: Match) -> str:
    """P2-1217 : score final donné par les fichiers de totaux importés (feuille par joueuse complétée par le tableau d'équipes,
    sinon le tableau seul), avec sa source — pour l'en-tête d'un codage partiel (« Score partiel : périodes 3, 4… » sous un 2 – 1,
    alors que la feuille du même match dit 6 – 3, rappelée seulement en fin de rapport). Vide si les buts ne sont pas connus."""
    try:
        rows, sheet = _box_rows(db, match), _team_sheet(db, match)
        partial_box = False
        if rows and _box_period_note(db, match).strip():
            # feuille d'une partie du match seulement (P1-1090) : pas un score final. P2-2134 (sonde 653 : feuilles Q1 / Q2 +
            # tableau d'équipes de MI-TEMPS complet 3 – 1, codage partiel) : l'en-tête taisait alors le score final du
            # tableau d'équipes complet (dit seulement en fin de rapport) : la feuille est écartée, le tableau reste.
            rows, partial_box = None, True
        if _is_video_journal_box(db, match) or _is_video_journal_team_sheet(db, match):
            # P2-1581 : totaux tirés du journal à temps vidéo gardé non daté (P1-1467), à côté d'actions codées (P1-1580) : ni une
            # feuille importée ni un score final (ses actions, pas encore datées, s'ajoutent à celles codées).
            return ""
        if sheet and _team_sheet_scope(db, match, [])[1]:
            sheet = None  # tableau d'une partie du match seulement (P1-1104)
        goals = _box_goals(db, match) if rows else {"A": None, "B": None}
        if rows and goals["A"] is not None and goals["B"] is not None:
            totals = box_score.team_totals(rows)
            from_sheet = sheet and any(goals[T] != totals[T].get("buts") for T in ("A", "B"))
            # P3-1932 (sonde 633 : feuilles de mi-temps 2 – 1, tableau d'équipes 3 – 1, codage partiel) : le tableau d'équipes,
            # source du score dit, compte plus de buts que la feuille par joueuse — l'en-tête le taisait (« (tableau d'équipes
            # importé ; à vérifier : …) »), alors que la page sans codage dit « compte aussi des buts sans joueuse ; feuille
            # par joueuse : 2 – 1 ». Score pris dans les deux fichiers (P3-1822) : dit par ``_final_score_team_sheet_doubt``.
            plain = from_sheet and all(goals[T] == (sheet.get(T) or {}).get("buts") for T in ("A", "B"))
            player = {T: totals[T].get("buts") for T in ("A", "B")}
            team_doubt = _final_score_team_sheet_doubt(sheet, goals, totals, bool(from_sheet))
            # P3-2080 (sonde 648) : score pris dans les deux fichiers : « et feuille par joueuse » complète la SOURCE
            # (« tableau d'équipes importé et feuille par joueuse ; à vérifier : … »), jamais ajouté derrière une autre réserve.
            both = " et feuille par joueuse" if team_doubt.startswith(" et feuille par joueuse") else ""
            team_doubt = team_doubt[len(both):]
            return (f"{goals['A']} – {goals['B']} ("
                    + (("tableau d'équipes importé, qui compte aussi des buts sans joueuse ; feuille par joueuse : "
                        f"{'?' if player['A'] is None else player['A']} – {'?' if player['B'] is None else player['B']}")
                       if plain else "tableau d'équipes importé" if from_sheet else "feuille par joueuse importée"
                       # P3-2630 (sonde 703) : tableau d'équipes du match entier au même score que la feuille : la source ne
                       # citait que la feuille, alors que la réserve qui suit parle du tableau d'équipes.
                       + (" et tableau d'équipes importé, même score"
                          if sheet and all(goals[T] == (sheet.get(T) or {}).get("buts") for T in ("A", "B")) else ""))
                    + both
                    + _one_check_word(_merge_team_total_into_board_doubt(
                        _final_score_board_doubt(db, match, sheet if from_sheet else None, None if from_sheet else rows),
                        team_doubt)
                                      + (_final_score_below_coded_doubt(db, match, goals)
                                         or _final_score_uncoded_gap_doubt(
                                             db, match, goals, sheet if from_sheet else None,
                                             # P1-2360 : score pris dans les deux fichiers → chaque équipe lue dans le sien
                                             team_src=({T: ("feuille" if goals[T] == player[T] and goals[T] != (sheet.get(T) or {}).get("buts")
                                                            else "tableau") for T in ("A", "B")} if both else None),
                                             # P3-2751 : tableau d'équipes du match au même score que la feuille
                                             same_sheet=(sheet if sheet and not from_sheet and all(
                                                 goals[T] == (sheet.get(T) or {}).get("buts") for T in ("A", "B")) else None))))
                    + ")")  # P3-1790
        if sheet and not rows:
            team_goals = {T: (sheet.get(T) or {}).get("buts") for T in ("A", "B")}
            return (f"{team_sheet_mod.score(sheet)} (tableau d'équipes importé"
                    + (", la feuille par joueuse ne couvrant qu'une partie du match" if partial_box else "")
                    + _one_check_word(_final_score_board_doubt(db, match, sheet, None)
                                      + (_final_score_below_coded_doubt(db, match, team_goals)
                                         or _final_score_uncoded_gap_doubt(db, match, team_goals, sheet))) + ")")  # P3-1790
    except Exception:
        return ""
    return ""


def _final_score_team_sheet_doubt(sheet: dict | None, goals: dict, totals: dict, from_sheet: bool = False) -> str:
    """P3-1771 : score final de la feuille par joueuse (en-tête « Score final 2 – 2 (feuille par joueuse importée) ») alors que le
    tableau d'équipes importé pour le même match compte MOINS de buts pour une équipe (la feuille est gardée, P0-926) : l'écart
    n'était dit qu'en fin de rapport (sonde 617 : feuilles 2–2, tableau d'équipes 2–1). Un tableau qui en compte davantage
    complète la feuille (buts sans joueuse) et devient la source dite : rien à ajouter. Renvoie « ; à vérifier : … » ou ''."""
    if not sheet:
        return ""
    try:
        team = {T: sheet[T]["buts"] for T in ("A", "B")}
    except (KeyError, TypeError):
        return ""
    if not all(isinstance(team[T], int) and isinstance(goals.get(T), int) for T in ("A", "B")):
        return ""
    # buts de la feuille gardés plutôt que ceux du tableau, plus petits (P0-926) : contradiction entre les deux fichiers
    if not any(team[T] < goals[T] and goals[T] == (totals.get(T) or {}).get("buts") for T in ("A", "B")):
        return ""
    if from_sheet:  # tableau plus grand pour une équipe (source dite), plus petit pour l'autre : buts de celle-ci pris sur la feuille
        # P3-2451 (sonde 685) : score pris dans les deux fichiers (3 – 2 : aucun des deux ne le dit) — ce que dit la feuille
        # par joueuse seule est dit aussi (avant : seulement le tableau d'équipes seul).
        pl = {T: "?" if (totals.get(T) or {}).get("buts") is None else totals[T]["buts"] for T in ("A", "B")}
        return (f" et feuille par joueuse ; à vérifier : le tableau d'équipes importé seul dit {team['A']} – {team['B']}, "
                f"la feuille par joueuse seule {pl['A']} – {pl['B']}")
    return f" ; à vérifier : le tableau d'équipes importé dit {team['A']} – {team['B']}"


def _final_score_below_coded_doubt(db: Session, match: Match, goals: dict) -> str:
    """P3-1920 (sonde 632) : en-tête d'un codage partiel « score codé 3 – 2, partiel : période 4 non codée · score final 3 – 1
    (tableau d'équipes importé …) » : le score final importé compte MOINS de buts pour une équipe que les seules périodes codées,
    ce qui est impossible (un score ne redescend pas) ; l'écart n'était dit que plus bas (section du fichier), sans réserve dans
    l'en-tête (et la comparaison aux périodes non codées, P3-1790, ne se fait pas pour une mi-temps codée en partie). Renvoie
    « ; à vérifier : … » ou '' (rien n'est corrigé ; buts codés après la fin de la vidéo comptés à part)."""
    try:
        from analytics.events import load_events, split_shootout
        if not all(isinstance(goals.get(T), int) for T in ("A", "B")):
            return ""
        coding = _coding(db, match.id)
        period_s, overtime_s = _period_settings(db, match.id)
        events = split_shootout(load_events(coding.csv_text if coding else "", period_s=period_s, overtime_s=overtime_s)[0])[0]
        if not any(e.get("type") == "tir" for e in events):
            return ""  # aucun tir codé : score codé inconnu
        coded = {T: sum(1 for e in events if e.get("type") == "tir" and e.get("issue") == "but" and e.get("equipe") == T)
                 for T in ("A", "B")}
        over = [T for T in ("A", "B") if coded[T] > goals[T]]
        if not over:
            return ""
        a, b = _names(match, coding)
        names = {"A": a, "B": b}
        who = " et ".join(f"{names[T]} ({coded[T]} codé{'s' if coded[T] > 1 else ''}, "
                          f"{goals[T]} dans ce score)" for T in over)
        return (f" ; à vérifier : le score codé, même partiel ({coded['A']} – {coded['B']}), compte déjà plus de buts que ce score "
                f"final pour {who} — but codé en trop ou mal attribué, ou fichier importé faux (un score ne redescend pas)")
    except Exception:
        return ""


_TEAM_AGREES_BOARD = "(le tableau d'équipes compte comme le tableau lu"
_TEAM_TOTAL_SAYS = " ; à vérifier : le tableau d'équipes importé dit "


def _merge_team_total_into_board_doubt(board: str, team_doubt: str) -> str:
    """P3-2850 (sonde 725 YouTube : feuilles de mi-temps 2 – 1, tableau d'équipes 1 – 1 comme le tableau lu) : en-tête « … feuille
    de MT1 différente du tableau de score lu par la vidéo en fin de P2 (le tableau d'équipes compte comme le tableau lu : feuille
    plutôt en cause) ; le tableau d'équipes importé dit 1 – 1 ; … » : le tableau d'équipes cité deux fois de suite. Son total est
    placé dans la parenthèse (« (le tableau d'équipes importé, 1 – 1 au total, compte comme le tableau lu : … ») et la réserve
    séparée retirée. Rien n'est corrigé ; autre cas (réserve absente, autre forme) : les deux textes mis bout à bout, inchangés."""
    if _TEAM_AGREES_BOARD in board and team_doubt.startswith(_TEAM_TOTAL_SAYS) and board.count(_TEAM_AGREES_BOARD) == 1:
        score = team_doubt[len(_TEAM_TOTAL_SAYS):]
        if re.fullmatch(r"\d+ – \d+", score):
            return board.replace(_TEAM_AGREES_BOARD,
                                 f"(le tableau d'équipes importé, {score} au total, compte comme le tableau lu")
    return board + team_doubt


def _one_check_word(text: str) -> str:
    """P3-1790 : réserves de l'en-tête mises bout à bout : un seul « à vérifier : » (« ; à vérifier : X ; Y »)."""
    head, sep, tail = text.partition(" ; à vérifier : ")
    return head + sep + tail.replace(" ; à vérifier : ", " ; ") if sep else text


def _final_score_uncoded_gap_doubt(db: Session, match: Match, goals: dict, sheet: dict | None,
                                    team_src: dict | None = None, same_sheet: dict | None = None) -> str:
    """P3-1790 (sonde 619) : en-tête d'un codage partiel « score codé 2 – 1, partiel : périodes 3, 4 non codées · score final 3 – 1
    (tableau d'équipes importé) » alors que le fichier importé donne lui-même 0 but aux périodes non codées (tableau de MT2 0 – 0) :
    l'en-tête laissait croire que l'écart venait des périodes non codées. Buts du fichier dans les périodes non codées (période par
    période, ou mi-temps entièrement non codées ; une valeur absente n'est jamais prise pour zéro) comparés à l'écart entre le score
    final importé et le score codé. Renvoie « ; à vérifier : … » ou '' (rien n'est corrigé).

    P1-2360 (sonde 676) : ``team_src`` ({'A': 'tableau' | 'feuille', …}) quand le score est pris dans les deux fichiers (P3-1822,
    « tableau d'équipes importé et feuille par joueuse ») : les buts non codés de chaque équipe sont lus dans le fichier d'où vient
    SON score (avant : toujours dans le tableau d'équipes — « non expliqué … (tableau d'équipes de MT2 : 0 – 0) » alors que la
    feuille par joueuse, source du score de Lille, lui donne justement 1 but en P3 non codée)."""
    if team_src and sheet is not None and set(team_src.values()) - {"tableau"}:
        return _mixed_uncoded_gap_doubt(db, match, goals, sheet, team_src)
    try:
        from analytics.events import load_events, missing_regular_periods, split_shootout
        coding = _coding(db, match.id)
        period_s, overtime_s = _period_settings(db, match.id)
        events = split_shootout(load_events(coding.csv_text if coding else "", period_s=period_s, overtime_s=overtime_s)[0])[0]
        missing = missing_regular_periods(events)
        if not events or not missing or any((_int_or_none(e.get("periode")) or 0) > 4 for e in events):
            return ""
        if not any(e.get("type") == "tir" for e in events):
            return ""  # aucun tir codé : score codé inconnu (jamais « 0 – 0 »)
        coded = {T: sum(1 for e in events if e.get("type") == "tir" and e.get("issue") == "but" and e.get("equipe") == T)
                 for T in ("A", "B")}
        if sheet is not None:
            per, halves = sheet.get("periodes") or {}, False
            if not per and sheet.get("mi_temps"):
                per, halves = sheet["mi_temps"], True
            doc = "tableau d'équipes"
        else:
            box = _box_score(db, match.id)
            per, halves = _box_period_goals(db, match, box.csv_text if box else "")
            doc = None
            if halves and same_sheet is not None and _halves_partly_coded(missing) and same_sheet.get("periodes"):
                # P3-2751 (sonde 715) : feuilles de MI-TEMPS, P4 seule non codée (MT2 codée en partie : inséparable) ; le tableau
                # d'équipes du match, au MÊME score, donne ses buts par quart : l'écart est contrôlé avec lui.
                per, halves, doc = same_sheet["periodes"], False, "tableau d'équipes"
        per = {int(k): v for k, v in (per or {}).items()}
        miss = {int(p) for p in missing}
        if halves:
            keys = []
            for h in (1, 2):
                quarters = {2 * h - 1, 2 * h}
                if quarters <= miss:
                    keys.append(h)
                elif quarters & miss:
                    return ""  # mi-temps codée en partie : ses buts non codés ne se séparent pas
        else:
            keys = sorted(miss)
        if not keys:
            return ""
        unc = {T: 0 for T in ("A", "B")}
        for k in keys:
            v = per.get(k) or {}
            if not all(isinstance(v.get(T), int) for T in ("A", "B")):
                return ""
            for T in ("A", "B"):
                unc[T] += v[T]
        if not all(isinstance(goals.get(T), int) for T in ("A", "B")):
            return ""
        if all(goals[T] - unc[T] == coded[T] for T in ("A", "B")):
            return ""
        labels = [f"MT{k}" if halves else f"P{k}" for k in keys]
        if doc is None:
            doc = "feuille" if len(keys) == 1 else "feuilles"
        full = _rejected_goals_whole_gap(match, coding, {T: goals[T] - unc[T] - coded[T] for T in ("A", "B")})
        if full:  # P2-2603 : le but rejeté à l'import fait tout l'écart : « non expliqué » était faux
            return f" ; à vérifier : écart avec le score codé ({coded['A']} – {coded['B']}) : {full}"
        return (f" ; à vérifier : écart avec le score codé ({coded['A']} – {coded['B']}) non expliqué par les périodes non codées "
                f"({doc} de {', '.join(labels)} : {unc['A']} – {unc['B']})"
                + _uncoded_gap_unfilmed_end(db, match, miss, halves,
                                            any(goals[T] - unc[T] > coded[T] for T in ("A", "B")),
                                            per=per, events=events,
                                            gap_teams={T for T in ("A", "B") if goals[T] - unc[T] > coded[T]})
                + _rejected_goals_cause(match, coding, {T for T in ("A", "B") if goals[T] - unc[T] > coded[T]}))
    except Exception:
        return ""


def _halves_partly_coded(missing) -> bool:
    """P3-2751 : une mi-temps dont un quart seulement est non codé (ses buts de fichier de mi-temps ne se séparent pas)."""
    miss = {int(p) for p in (missing or [])}
    return any(len({2 * h - 1, 2 * h} & miss) == 1 for h in (1, 2))


def _imported_final_uncoded_detail(db: Session, match: Match) -> str:
    """P2-2710 (sonde 711 `sonde_deux_fichiers.py --dater --feuilles q12 --tableaux juste --duree 8:00`) : en-tête d'un codage
    partiel « Score final 2 – 1 (tableau d'équipes importé …), sans chronologie : les périodes non codées n'y sont pas
    détaillées » alors que le fichier source de ce score donne lui-même les buts des périodes non codées (P3 0 – 0, P4 0 – 0)
    et que, ajoutés au score codé, ils font exactement ce score final. → « buts des périodes non codées d'après le tableau
    d'équipes importé : P3 0 – 0, P4 0 – 0 (sans chronologie) ; avec le score codé (2 – 1), ils font exactement ce score
    final ». Même choix de source que ``_imported_final_score`` (feuille par joueuse du match entier, sinon tableau d'équipes
    du match entier ; score pris dans les deux fichiers : rien) ; valeur absente jamais prise pour zéro ; écart non expliqué :
    '' (dit par ``_final_score_uncoded_gap_doubt``). Rien n'est compté."""
    try:
        from analytics.events import load_events, missing_regular_periods, split_shootout
        rows, sheet = _box_rows(db, match), _team_sheet(db, match)
        if rows and _box_period_note(db, match).strip():
            rows = None
        if _is_video_journal_box(db, match) or _is_video_journal_team_sheet(db, match):
            return ""
        if sheet and _team_sheet_scope(db, match, [])[1]:
            sheet = None
        if rows:
            goals = _box_goals(db, match)
            if goals["A"] is None or goals["B"] is None:
                return ""
            totals = box_score.team_totals(rows)
            if sheet and any(goals[T] != totals[T].get("buts") for T in ("A", "B")):
                if not all(goals[T] == (sheet.get(T) or {}).get("buts") for T in ("A", "B")):
                    return ""  # score pris dans les deux fichiers
                src = "tableau"
            else:
                src = "feuille"
        elif sheet:
            goals = {T: (sheet.get(T) or {}).get("buts") for T in ("A", "B")}
            src = "tableau"
        else:
            return ""
        if not all(isinstance(goals.get(T), int) for T in ("A", "B")):
            return ""
        coding = _coding(db, match.id)
        period_s, overtime_s = _period_settings(db, match.id)
        events = split_shootout(load_events(coding.csv_text if coding else "", period_s=period_s, overtime_s=overtime_s)[0])[0]
        missing = missing_regular_periods(events)
        if (not events or not missing or any((_int_or_none(e.get("periode")) or 0) > 4 for e in events)
                or not any(e.get("type") == "tir" for e in events)):
            return ""
        coded = {T: sum(1 for e in events if e.get("type") == "tir" and e.get("issue") == "but" and e.get("equipe") == T)
                 for T in ("A", "B")}
        if src == "tableau":
            per, halves = sheet.get("periodes") or {}, False
            if not per and sheet.get("mi_temps"):
                per, halves = sheet["mi_temps"], True
            doc = "le tableau d'équipes importé"
        else:
            box = _box_score(db, match.id)
            per, halves = _box_period_goals(db, match, box.csv_text if box else "")
            doc = "la feuille par joueuse importée"
            if (halves and sheet and sheet.get("periodes") and _halves_partly_coded(missing)
                    and all(goals[T] == (sheet.get(T) or {}).get("buts") for T in ("A", "B"))):
                # P3-2751 : feuilles de mi-temps inséparables, tableau d'équipes par quart au même score
                per, halves, doc = sheet["periodes"], False, "le tableau d'équipes importé"
        found = _uncoded_goals(per, halves, {int(p) for p in missing})
        if not found:
            return ""
        labels, unc, per = found
        with_rejected = ""
        if not all(goals[T] - unc[T] == coded[T] for T in ("A", "B")):
            # P3-2770 : écart restant fait exactement par les buts rejetés au dernier import (dit dans l'en-tête, P2-2603)
            rej = _rejected_goals(match, coding) or {}
            if rej.get("?") or not all(goals[T] - unc[T] - coded[T] == int(rej.get(T) or 0) for T in ("A", "B")):
                return ""
            if "tout l'écart" not in _imported_final_score(db, match):
                return ""  # l'en-tête ne dit pas que ces buts rejetés font l'écart : rien
            with_rejected = "rejected"
        keys = [int(lab[2:] if halves else lab[1:]) for lab in labels]
        detail = ", ".join(f"{lab} {per[k]['A']} – {per[k]['B']}" for lab, k in zip(labels, keys))
        what = "mi-temps non codées" if halves else "périodes non codées"
        if with_rejected:  # l'en-tête dit déjà que les buts rejetés font tout le reste de l'écart
            return f"buts des {what} d'après {doc} : {detail} (sans chronologie)"
        return (f"buts des {what} d'après {doc} : {detail} (sans chronologie) ; avec le score codé "
                f"({coded['A']} – {coded['B']}), ils font exactement ce score final")
    except Exception:
        return ""


def _uncoded_goals(per: dict, halves: bool, miss: set):
    """P1-2360 : (étiquettes, {'A', 'B'}) des buts d'un fichier dans les périodes non codées ; None si inséparables ou inconnus
    (mi-temps codée en partie, valeur absente : jamais prise pour zéro), () si aucune période non codée n'est concernée."""
    per = {int(k): v for k, v in (per or {}).items()}
    if halves:
        keys = []
        for h in (1, 2):
            quarters = {2 * h - 1, 2 * h}
            if quarters <= miss:
                keys.append(h)
            elif quarters & miss:
                return None
    else:
        keys = sorted(miss)
    if not keys:
        return ()
    unc = {T: 0 for T in ("A", "B")}
    for k in keys:
        v = per.get(k) or {}
        if not all(isinstance(v.get(T), int) for T in ("A", "B")):
            return None
        for T in ("A", "B"):
            unc[T] += v[T]
    return [f"MT{k}" if halves else f"P{k}" for k in keys], unc, per


def _mixed_uncoded_gap_doubt(db: Session, match: Match, goals: dict, sheet: dict, team_src: dict) -> str:
    """P1-2360 : ``_final_score_uncoded_gap_doubt`` d'un score pris dans les deux fichiers : chaque équipe comparée au fichier
    d'où vient son score (tableau d'équipes ou feuilles par joueuse de période). Seules les équipes dont l'écart reste
    inexpliqué sont nommées : « non expliqué par les périodes non codées pour Granville (tableau d'équipes de MT2 : 0 but) »."""
    try:
        from analytics.events import load_events, missing_regular_periods, split_shootout
        coding = _coding(db, match.id)
        period_s, overtime_s = _period_settings(db, match.id)
        events = split_shootout(load_events(coding.csv_text if coding else "", period_s=period_s, overtime_s=overtime_s)[0])[0]
        missing = missing_regular_periods(events)
        if not events or not missing or any((_int_or_none(e.get("periode")) or 0) > 4 for e in events):
            return ""
        if not any(e.get("type") == "tir" for e in events):
            return ""
        if not all(isinstance(goals.get(T), int) for T in ("A", "B")):
            return ""
        coded = {T: sum(1 for e in events if e.get("type") == "tir" and e.get("issue") == "but" and e.get("equipe") == T)
                 for T in ("A", "B")}
        miss = {int(p) for p in missing}
        per_s, halves_s = sheet.get("periodes") or {}, False
        if not per_s and sheet.get("mi_temps"):
            per_s, halves_s = sheet["mi_temps"], True
        box = _box_score(db, match.id)
        per_b, halves_b = _box_period_goals(db, match, box.csv_text if box else "")
        found = {}
        for src, per, halves in (("tableau", per_s, halves_s), ("feuille", per_b, halves_b)):
            if src in team_src.values():
                found[src] = (_uncoded_goals(per, halves, miss), halves)
        if any(r is None for r, _ in found.values()):
            return ""
        unc_of = {}
        for T in ("A", "B"):
            r, _ = found[team_src.get(T, "tableau")]
            unc_of[T] = r[1][T] if r else 0
        bad = [T for T in ("A", "B") if goals[T] - unc_of[T] != coded[T]]
        if not bad:
            return ""
        a, b = _names(match, coding)
        names = {"A": a, "B": b}
        parts = []
        for T in bad:
            src = team_src.get(T, "tableau")
            r, _ = found[src]
            if r:
                labels = r[0]
                doc = "tableau d'équipes" if src == "tableau" else ("feuille" if len(labels) == 1 else "feuilles")
                parts.append(f"{names[T]} ({doc} de {', '.join(labels)} : {unc_of[T]} but{'s' if unc_of[T] > 1 else ''})")
            else:
                parts.append(f"{names[T]} ({'tableau d' + chr(39) + 'équipes' if src == 'tableau' else 'feuille par joueuse'} : "
                             "aucun but possible hors des périodes codées)")
        r0, halves0 = found[team_src.get(bad[0], "tableau")]
        lacking = {T for T in bad if goals[T] - unc_of[T] > coded[T]}
        full = _rejected_goals_whole_gap(match, coding, {T: goals[T] - unc_of[T] - coded[T] for T in ("A", "B")})
        if full:  # P2-2603
            return f" ; à vérifier : écart avec le score codé ({coded['A']} – {coded['B']}) : {full}"
        return (f" ; à vérifier : écart avec le score codé ({coded['A']} – {coded['B']}) non expliqué par les périodes non codées "
                f"pour {' et '.join(parts)}"
                + _uncoded_gap_unfilmed_end(db, match, miss, halves0, bool(lacking), per=(r0[2] if r0 else None), events=events,
                                            gap_teams=lacking)
                + _rejected_goals_cause(match, coding, lacking))
    except Exception:
        return ""


def coding_rows_not_counted(text: str, errors, names) -> list[str]:
    """P1-2163 (sonde 656 : durée de période réglée à 7:00 APRÈS l'import d'un journal codé en 8:00) : lignes du codage
    ENREGISTRÉ que le calcul du rapport ne compte pas (« ligne 3 : chrono invalide (période de 7:00) »), décrites par leur
    contenu : [« P2 7:20 Lille #9 tir but — chrono invalide (période de 7:00) »]. Avant, elles disparaissaient du score et
    des listes sans un mot. Rien n'est corrigé."""
    from analytics.events import period_label as ev_period_label
    msgs = {}
    for e in errors or []:
        m = re.match(r"ligne (\d+) : (.+)$", str(e))
        if m:
            msgs.setdefault(int(m.group(1)), m.group(2))
    if not msgs:
        return [str(e) for e in errors or []][:20]
    body = (text or "").lstrip("\ufeff")
    first = body.split("\n", 1)[0]
    dialect = ";" if first.count(";") > first.count(",") else ","
    label = {"A": names[0], "B": names[1]}
    out = []
    for n, r in enumerate(csv.DictReader(io.StringIO(body), delimiter=dialect), start=2):
        if n not in msgs:
            continue
        per = str(r.get("periode") or "").strip()
        cap = str(r.get("joueur") or "").strip()
        what = " ".join(x for x in (
            (ev_period_label(per) if per.isdecimal() else per), str(r.get("chrono") or "").strip(),
            label.get(str(r.get("equipe") or "").strip().upper(), str(r.get("equipe") or "").strip()),
            (f"#{cap}" if cap else ""), str(r.get("type") or "").replace("_", " ").strip(),
            str(r.get("issue") or "").replace("_", " ").strip()) if x)
        out.append(f"{what or f'ligne {n}'} — {msgs.pop(n)}")
    out += [f"ligne {n} — {m}" for n, m in sorted(msgs.items())]
    return out


def _coding_rows_not_counted_html(text: str, errors, names, period_s, board_longer: dict | None = None) -> str:
    """P1-2163 : bandeau de la page Statistiques pour ``coding_rows_not_counted``."""
    items = coding_rows_not_counted(text, errors, names)
    if not items:
        return ""
    n = len(items)
    shown = " ; ".join(items[:5]) + (f" ; et {n - 5} autre{'s' if n - 5 > 1 else ''}" if n > 5 else "")
    hint = ""
    from analytics.report import _duree_min
    if any("chrono invalide" in i for i in items):
        hint = (f" Chrono plus long que la durée de période réglée ({_duree_min(period_s)}) : régler la durée ou corriger "
                "la ligne dans « Coder le match ».")
        if board_longer and board_longer.get("clock") is not None:  # P1-2573 : le tableau lu par la vidéo le montre aussi
            from analytics.events import period_label as ev_period_label
            clock = int(board_longer["clock"])
            hint += (f" Le tableau lu par la vidéo affiche {ev_period_label(board_longer.get('period') or 1)} "
                     f"{clock // 60}:{clock % 60:02d} : les périodes de ce match durent sans doute plus que la durée réglée.")
    return (f'<p class="warn" id="codageLignesNonComptees" style="margin:8px 0 0"><b>'
            f'{n} {pl(n, "ligne du codage enregistré non comptée", "lignes du codage enregistré non comptées")}</b> '
            f'(score, buts et statistiques calculés sans {pl(n, "elle", "elles")}, rien n\'est corrigé) : '
            f'{escape(shown)}.{escape(hint)}</p>')


def _rejected_goals_whole_gap(match: Match, coding, gap: dict) -> str:
    """P2-2603 (sonde 700 : but de Lille « P2 7:08 » rejeté, chrono invalide sur des périodes réglées à 7:00) : l'en-tête
    disait « écart avec le score codé (2 – 0) non expliqué par les périodes non codées (…) ; 1 but de Lille rejeté à
    l'import, non compté » — le but rejeté fait TOUT l'écart. ``gap`` : buts du fichier hors périodes non codées moins buts
    codés, par équipe. Texte quand les buts rejetés égalent exactement l'écart de chaque équipe (aucune en trop) ; '' sinon."""
    try:
        if any(int(gap.get(T) or 0) < 0 for T in ("A", "B")) or not any(gap.get(T) for T in ("A", "B")):
            return ""
        rej = _rejected_goals(match, coding) or {}
        if any(int(rej.get(T) or 0) != int(gap.get(T) or 0) for T in ("A", "B")):
            return ""
        names = dict(zip(("A", "B"), _names(match, coding)))
    except Exception:  # noqa: BLE001
        return ""
    parts = [f"{nb(int(gap[T]), 'but', 'buts')} de {names[T]}" for T in ("A", "B") if gap.get(T)]
    total = sum(int(gap[T]) for T in ("A", "B") if gap.get(T))
    return (f"{' et '.join(parts)} {'rejeté' if total == 1 else 'rejetés'} à l'import, "
            f"{'non compté' if total == 1 else 'non comptés'} (à recoder) — {'il explique' if total == 1 else 'ils expliquent'} "
            "tout l'écart")


def _rejected_goals_partial_gap(match: Match, coding, gap: dict) -> str:
    """P3-2711 (sonde 711 `sonde_un_fichier_pause.py --pause 30 --q3-codage --dater --feuilles mt-juste --tableaux ecart --xlsx
    classeur-equipes --duree 7`) : tableau d'équipes 3 – 1, buts codés 2 – 0 : « but manquant, en trop ou mal attribué ? » alors
    que le but de Lille rejeté à l'import fait exactement l'écart de Lille (P2-2681 ne traitait que l'écart entier). → « 1 but de
    Lille rejeté à l'import, non compté (à recoder) : il explique l'écart de Lille ; Granville : but manquant, en trop ou mal
    attribué ? ». Seulement si une équipe est exactement expliquée et que l'autre garde un écart ; '' sinon."""
    try:
        rej = _rejected_goals(match, coding) or {}
        exact = [T for T in ("A", "B") if int(gap.get(T) or 0) > 0 and int(rej.get(T) or 0) == int(gap[T])]
        rest = [T for T in ("A", "B") if T not in exact and int(gap.get(T) or 0) != 0]
        if len(exact) != 1 or not rest:
            return ""
        names = dict(zip(("A", "B"), _names(match, coding)))
    except Exception:  # noqa: BLE001
        return ""
    T, U = exact[0], rest[0]
    n = int(gap[T])
    return (f"{nb(n, 'but', 'buts')} de {names[T]} {'rejeté' if n == 1 else 'rejetés'} à l'import, "
            f"{'non compté' if n == 1 else 'non comptés'} (à recoder) : {'il explique' if n == 1 else 'ils expliquent'} "
            f"l'écart de {names[T]} ; {names[U]} : but manquant, en trop ou mal attribué ?")


def _rejected_goals_cause(match: Match, coding, lacking: set) -> str:
    """P3-2173 (sonde 657) : écart du score final avec le score codé (le fichier compte plus de buts que le codage pour une
    équipe) alors qu'un but de cette équipe a été rejeté au dernier import (chrono invalide, instant non daté…) : cause
    possible dite dans l'en-tête (avant : seulement dans le rappel du dernier import). '' sinon."""
    try:
        rej = _rejected_goals(match, coding)
        if not any(rej.get(T) for T in ("A", "B") if T in lacking):
            return ""  # P1-2360 : rien de rejeté → noms jamais lus (codage incomplet ne fait plus taire toute la réserve)
        names = dict(zip(("A", "B"), _names(match, coding)))
    except Exception:  # noqa: BLE001
        return ""
    parts = [f"{nb(int(rej[T]), 'but', 'buts')} de {names[T]}" for T in ("A", "B") if T in lacking and rej.get(T)]
    if not parts:
        return ""
    total = sum(int(rej[T]) for T in ("A", "B") if T in lacking and rej.get(T))
    return (f" ; {' et '.join(parts)} {'rejeté' if total == 1 else 'rejetés'} à l'import, "
            f"{'non compté' if total == 1 else 'non comptés'} (à recoder)")


def _period_file_may_lack_coded_goals(per: dict | None, events: list | None, key: int, halves: bool) -> bool:
    """P3-1890 (sonde 629) : le fichier de la période (ou mi-temps) ``key`` compte-t-il PLUS de buts que le codage de cette période
    pour une équipe ? Fichier absent ou valeur manquante : True (inconnu, la cause reste possible). Avant, « fin de P2 non filmée : des
    buts marqués ensuite peuvent manquer au codage » était cité dans l'en-tête alors que la feuille de P2 comptait autant de buts que
    le codage de P2 (l'écart était en P1, dont la fin est filmée)."""
    if per is None or events is None:
        return True
    v = per.get(key) or {}
    if not all(isinstance(v.get(T), int) for T in ("A", "B")):
        return True
    quarters = {2 * key - 1, 2 * key} if halves else {key}
    coded = {T: sum(1 for e in events if e.get("type") == "tir" and e.get("issue") == "but" and e.get("equipe") == T
                    and _int_or_none(e.get("periode")) in quarters) for T in ("A", "B")}
    return any(v[T] > coded[T] for T in ("A", "B"))


def _uncoded_gap_unfilmed_end(db: Session, match: Match, missing: set, halves: bool, more: bool,
                              per: dict | None = None, events: list | None = None, gap_teams: set | None = None) -> str:
    """P3-1850 (lacune 624) : écart du score final avec le score codé non expliqué par les périodes non codées, la vidéo s'arrêtant
    PENDANT une période codée (chrono lu non nul) : « ; fin de MT1 non filmée (vidéo arrêtée en P2 6:30) : des buts marqués ensuite
    peuvent manquer au codage » — cause possible, dite seulement quand le fichier compte PLUS de buts que le codage (``more``) ;
    morceau absent de la vidéo d'une période codée où le score lu monte (P3-1840) cité avant ; captures du lien en attente : « pas encore mesurée … ». Avant, cette cause n'était dite que plus bas, dans la section feuille.
    '' sinon (rien n'est corrigé)."""
    if not more:
        return ""
    try:
        from analytics.box_score import _coded_period_end_unfilmed, _coded_period_unfilmed_pieces
        coded_keys = ([h for h in (1, 2) if not {2 * h - 1, 2 * h} & missing] if halves
                      else [q for q in (1, 2, 3, 4) if q not in missing])
        # P3-1890 : seules les périodes codées dont le fichier compte plus de buts que le codage (ou inconnu) peuvent l'expliquer
        coded_keys = [k for k in coded_keys if _period_file_may_lack_coded_goals(per, events, k, halves)]
        pieces = _unfilmed_pieces(db, match)  # P3-1840 : morceau absent d'une période codée où le score lu monte
        out = ""
        if pieces:
            piece_side, piece_lacking = None, {}
            if per is not None and events is not None:
                # P3-2081 : morceau où seul le score d'une équipe sans écart monte : n'explique rien (côtés prouvés seulement)
                try:
                    from services import analysis_product
                    from services.analysis_diagnostics import coded_team_side
                    ocr = ((analysis_product.cached_snapshot(db, match) or {}).get("diagnostics") or {}).get(
                        "latest_repeated_score")
                    piece_side = coded_team_side(dict(zip(("A", "B"), _names(match, _coding(db, match.id)))), ocr)
                except Exception:  # noqa: BLE001 — côtés inconnus : morceau cité comme avant
                    piece_side = None
                for k in coded_keys:
                    v = per.get(k) or {}
                    if all(isinstance(v.get(T), int) for T in ("A", "B")):
                        qs = {2 * k - 1, 2 * k} if halves else {k}
                        piece_lacking[k] = {T for T in ("A", "B") if v[T] > sum(
                            1 for e in events if e.get("type") == "tir" and e.get("issue") == "but" and e.get("equipe") == T
                            and _int_or_none(e.get("periode")) in qs)
                            # P3-2753 (sonde 715) : équipe sans écart au score final (écarts de période qui se compensent) :
                            # son morceau n'explique pas l'écart du score final
                            and (gap_teams is None or T in gap_teams)}
            out = "".join(_coded_period_unfilmed_pieces(pieces, k, halves, piece_lacking.get(k), piece_side, events)  # P3-2111
                          for k in coded_keys)
        video_end = _video_diag(db, match, "video_end_unfilmed") or _video_end_pending(db, match)
        if not video_end or video_end.get("clock") == 0:
            return out
        stop = int(video_end["period"])
        p = (stop + 1) // 2 if halves else stop
        if p not in coded_keys:
            return out  # arrêt dans une période non codée : déjà couverte par la comparaison ci-dessus
        from analytics.box_score import _sheet_upto
        lacking = None  # P3-2000 : équipes dont le fichier de cette période compte plus de buts que son codage
        if per is not None and events is not None and all(isinstance((per.get(p) or {}).get(T), int) for T in ("A", "B")):
            quarters = {2 * p - 1, 2 * p} if halves else {p}
            lacking = {T for T in ("A", "B") if per[p][T] > sum(
                1 for e in events if e.get("type") == "tir" and e.get("issue") == "but" and e.get("equipe") == T
                and _int_or_none(e.get("periode")) in quarters)}
            try:
                video_end = _end_with_side(db, match, video_end, dict(zip(("A", "B"), _names(match, _coding(db, match.id)))))
            except Exception:  # noqa: BLE001 — côtés inconnus : règle du total seule
                pass
        return out + _coded_period_end_unfilmed(video_end, p, halves, f"MT{p}" if halves else f"P{p}",
                                                _sheet_upto(per, p) if per is not None else None, lacking)  # P2-1940
    except Exception:
        return ""


def _new_gap_periods(notes) -> list[int]:
    """Périodes des contrôles fichiers de période / tableau de score lu qui disent un écart nouveau (« même écart » exclu)."""
    return sorted({int(m.group(1)) for n in notes or [] if "même écart" not in n
                   for m in [re.match(r"(?:Fin de )?P(\d)\b", n)] if m})


def _final_score_board_doubt(db: Session, match: Match, sheet: dict | None, rows) -> str:
    """P3-1770 : score final importé (en-tête « Score final 3 – 1 (tableau d'équipes importé) ») contredit par le tableau de score lu
    par la vidéo en fin d'une période (fichiers de période additionnés : P2-1565 / P2-1566) — avant, l'en-tête l'affirmait sans
    réserve, l'écart n'étant dit qu'en fin de rapport (sonde 617 : tableau d'équipes de P1 2–0, tableau de score 1–0 au début de P2).
    Renvoie « ; à vérifier : … » ou ''."""
    try:
        label = dict(zip("AB", _names(match, _coding(db, match.id))))
        if sheet is not None:
            per, halves = sheet.get("periodes") or {}, False
            if not per and sheet.get("mi_temps"):
                per, halves = sheet["mi_temps"], True
            notes = _period_sheets_board_checks(db, match, per, label, halves, source="tableau")
            what = "tableau d'équipes"
            if not _new_gap_periods(notes):
                # P3-2292 (sonde 669, ``sonde_deux_fichiers.py --chevauchement --chevauchement-variante chrono --feuilles juste
                # --tableaux mt-ecart``) : score pris au tableau d'équipes de mi-temps (non contredit), mais feuille par joueuse
                # de P1 (Lille 0) contredite par le tableau de score lu en P1 0:20 (1–1) : seul le détail en fin de rapport le
                # disait, l'en-tête « (… ; feuille par joueuse : 2 – 1) » non (cas inverse de P3-1910).
                box = _box_score(db, match.id)
                if box is not None and box.csv_text:
                    bper, bhalves = _box_period_goals(db, match, box.csv_text)
                    bnotes = _period_sheets_board_checks(db, match, bper, label, bhalves)
                    if _new_gap_periods(bnotes):
                        notes, halves, what, per = bnotes, bhalves, "feuilles", bper
        else:
            box = _box_score(db, match.id)
            per, halves = _box_period_goals(db, match, box.csv_text if box else "")
            notes = _period_sheets_board_checks(db, match, per, label, halves)
            what = "feuilles"
            if not _new_gap_periods(notes):
                # P3-1910 : feuilles par joueuse de MI-TEMPS (fin de MT1 non lue) ou sans écart, mais tableau d'équipes de période
                # importé, au même total que la feuille, qui contredit le tableau de score lu (sonde 631 : tableau d'équipes de P1
                # 2–0, tableau lu 1–1 en P1) : l'en-tête « Score final 3 – 1 (feuille par joueuse importée) » le taisait.
                team = _team_sheet(db, match)
                goals = _box_goals(db, match)
                if (team and not _team_sheet_scope(db, match, [])[1]
                        and all(isinstance(goals.get(T), int) and (team.get(T) or {}).get("buts") == goals[T] for T in "AB")):
                    tper, thalves = team.get("periodes") or {}, False
                    if not tper and team.get("mi_temps"):
                        tper, thalves = team["mi_temps"], True
                    tnotes = _period_sheets_board_checks(db, match, tper, label, thalves, source="tableau")
                    if _new_gap_periods(tnotes):
                        notes, halves, what, per = tnotes, thalves, "tableau d'équipes", tper
    except Exception:
        return ""
    # « même écart qu'à la fin de la période précédente » : pas un nouvel écart, la période fautive est déjà dite
    periods = _new_gap_periods(notes)
    if not periods:
        return ""
    if what == "feuilles" and periods[-1] <= (2 if halves else 1):
        # P3-1830 : jusqu'à la dernière période en cause, un seul fichier est additionné (feuille de MT1, ou de P1) — avant :
        # « feuilles différentes » au pluriel générique (sonde YouTube 2 parties + feuilles de mi-temps, lacune 622)
        what = "feuille de " + ("MT1" if halves else "P1")
    # P3-2200 (sonde 660) : tableau lu avant la fin de la période (vidéo arrêtée à P1 0:20) : « lu par la vidéo en fin de P1 »
    # faisait croire à une lecture en fin de période ; le contrôle détaillé dit « P1 (fin de période non lue au tableau) ».
    early = {}
    for n in notes or []:
        # P3-2211 (sonde 661) : aussi « tableau lu ensuite en P2 1:30 » (fin de P1 non lue, partie du lien capturée trop court,
        # 1re lecture de la période suivante : P2-1721) — l'en-tête disait « lu par la vidéo en fin de P1 ».
        m = re.match(r"P(\d) \((fin de [^)]*?non lue) au tableau[^)]*\) : tableau lu (?:ensuite )?en (P\d \d+:\d\d)", n)
        if m and "même écart" not in n:
            early.setdefault(int(m.group(1)), (m.group(3), m.group(2).replace("fin de période", f"fin de P{m.group(1)}")))
        # P3-2211 : « Fin de P1 : … tableau de score lu au début de P2 (fin de P1 non filmée ; P2 7:58, …) » (P3-1569)
        m = re.match(r"Fin de P(\d) : .*?lu au début de P\d \((fin de P\d non filmée) ; (P\d \d+:\d\d)", n)
        if m and "même écart" not in n:
            early.setdefault(int(m.group(1)), (m.group(3), m.group(2)))
    where = " du tableau de score lu par la vidéo "
    if any(p in early for p in periods):
        spots = [(f"en {early[p][0]} ({early[p][1]})" if p in early else f"en fin de P{p}") for p in periods]
        where += (", ".join(spots[:-1]) + " et " if len(spots) > 1 else "") + spots[-1]
    else:
        where += "en fin de " + (", ".join(f"P{p}" for p in periods[:-1]) + " et " if len(periods) > 1 else "") + f"P{periods[-1]}"
    both = _board_doubt_other_same(db, match, what, per, halves, periods, sheet)
    if both:
        return " ; à vérifier : " + what + both + " différents" + where
    return (" ; à vérifier : " + what + " différent" + ("es" if what == "feuilles" else "e" if what.startswith("feuille ") else "")
            + where + _board_doubt_other_agrees(db, match, what, per, label, halves, periods, sheet))


def _board_doubt_other_same(db: Session, match: Match, what: str, per: dict, halves: bool, periods: list[int],
                            sheet: dict | None = None) -> str:
    """P3-2830 (sonde 723 : feuilles par joueuse et tableau d'équipes de P1 tous deux 2–0, tableau de score lu 1–0 en fin de P1) :
    l'en-tête « Score final 3 – 1 (feuille par joueuse importée et tableau d'équipes importé, même score ; à vérifier : feuille de P1
    différente du tableau de score lu … » ne nommait que la feuille, alors que L'AUTRE fichier importé compte exactement les mêmes
    buts jusqu'à la dernière période en cause (il contredit donc le tableau lu de la même façon). Renvoie « et tableau d'équipes
    (même score jusqu'à P1) » ou '' (autre fichier absent, autre découpage, une valeur manquante ou un score différent : '')."""
    try:
        if what == "tableau d'équipes":
            other, who = _box_period_goals_other(db, match, halves), "feuilles par joueuse"
        else:
            team = sheet if sheet is not None else _team_sheet(db, match)
            other, who = _other_period_goals(_team_period_goals_arg(team), halves), "tableau d'équipes"
        if not other or not per or not periods:
            return ""
        last = max(periods)
        for p in range(1, last + 1):
            a, b = (per or {}).get(p), other.get(p)
            if not a or not b or any(not isinstance(a.get(T), int) or a.get(T) != b.get(T) for T in ("A", "B")):
                return ""
    except Exception:
        return ""
    return f" et {who} (même score jusqu'à {'MT' if halves else 'P'}{last})"


def _board_doubt_other_agrees(db: Session, match: Match, what: str, per: dict, label: dict, halves: bool,
                              periods: list[int], sheet: dict | None = None) -> str:
    """P2-2700 (lacune 709) : en-tête « Score final … ; à vérifier : feuille de MT1 différente du tableau de score lu par la vidéo
    en fin de P2 » alors que L'AUTRE fichier importé (tableau d'équipes pour une feuille par joueuse, et inversement) compte, à la
    fin de chaque période en cause, le score lu au tableau (P2-2691, contrôle détaillé : « … est plutôt à vérifier ») : l'en-tête
    laissait le doute entre fichier et lecture. Renvoie « (le tableau d'équipes compte comme le tableau lu : feuille plutôt en
    cause) » ou '' (rien n'est corrigé ; côtés du bandeau non prouvés, autre découpage ou autre fichier absent : '')."""
    try:
        if what == "tableau d'équipes":
            other, source, who, checked = _box_period_goals_other(db, match, halves), "tableau", "la feuille par joueuse", what
        else:
            team = sheet if sheet is not None else _team_sheet(db, match)
            other = _other_period_goals(_team_period_goals_arg(team), halves)
            source, who, checked = "feuille", "le tableau d'équipes", "feuille"
        if not other or not per:
            return ""
        notes = _period_sheets_board_checks(db, match, per, label, halves, source=source, other=other)
    except Exception:
        return ""
    gaps = [n for n in notes or [] if "même écart" not in n
            for m in [re.match(r"(?:Fin de )?P(\d)\b", n)] if m and int(m.group(1)) in periods]
    if not gaps or not all("plutôt à vérifier" in n for n in gaps):
        return ""
    return f" ({who} compte comme le tableau lu : {checked} plutôt en cause)"


def _one_sided_sheet_goals(rows, names: tuple[str, str]) -> str:
    """P2-972 : phrase du rapport quand la feuille de totaux donne les buts d'une équipe et pas ceux de l'autre ; '' sinon. Avant : « Aucun tir codé :
    buts non mesurés, importer la feuille des buts », alors que cette feuille venait d'être importée."""
    known, unknown = [], []
    for T, name in zip("AB", names):
        goals = [r.get("buts") for r in rows or [] if r.get("equipe") == T]
        if goals and None not in goals:
            known.append(f"{sum(goals)} but{'s' if sum(goals) > 1 else ''} pour {name} (somme des joueuses)")
        else:
            unknown.append(f"{name} (buts {'de certaines joueuses vides' if any(g is not None for g in goals) else 'non importés'})")
    if not known or not unknown:
        return ""
    return (f"Feuille importée : {known[0]}. Score inconnu : il manque {unknown[0]}. Ajouter la feuille de cette équipe, avec les buts, pour "
            "l'obtenir ; le déroulé du score demande en plus l'instant des buts.")


# P2-1204 : section du rapport -> indicateurs du tableau d'équipes importé qui la concernent.
_SHEET_SECTION_STATS = (
    ("tirs", "Tirs : où, comment, avec quelle réussite", ("tirs", "tirs_cadres", "buts_pen", "tirs_pen")),
    ("situations", "Supériorité, infériorité et situations de tir", ("buts_sup", "tirs_sup", "excl_provoquees", "buts_ca", "tirs_ca",
                                                                      "penalties_obtenus")),
    ("possessions", "Possessions et transitions", ("pertes", "buts_ca", "tirs_ca")),
    ("passes", "Passes et réseau de jeu", ("passes_dec", "passes_reussies", "passes_tot")),
    ("defense", "Défense et gardiennes", ("arrets", "buts_encaisses", "interceptions", "contres", "duels_gagnes", "duels", "exclusions",
                                          "penalties_concedes", "fautes_ord", "relances_reussies", "relances")),
)


def _team_sheet_section_note(sheet: dict, names: dict, stats, source: str = "Tableau d'équipes importé (tel qu'importé, sans chronologie ni joueuses") -> str:
    """P2-1204 : indicateurs d'une section donnés par le tableau d'équipes importé seul (« – » = absent, jamais zéro), rappelés en
    tête de la section dont le contenu, construit sur les actions codées, reste non mesuré (avant : seulement des « – »)."""
    parts = []
    for stat in stats:
        if stat in sheet["A"] or stat in sheet["B"]:
            vals = [str(sheet[T][stat]) if stat in sheet[T] else "–" for T in ("A", "B")]
            parts.append(f"{box_score.FULL_LABELS.get(stat, box_score.LABELS.get(stat, stat))} : {names['A']} {vals[0]}, {names['B']} {vals[1]}")
    if not parts:
        return ""
    return (source + " ; « – » : absent, jamais zéro) — "
            + " · ".join(parts) + ". Le contenu ci-dessous ne compte que les actions codées.")


def _box_only_comparison(db: Session, match: Match, text: str, names: tuple[str, str], period_s: int,
                         overtime_s) -> str:
    """P2-261 : aucune action dans la source du rapport (ni codage ni événement vérifié) mais une feuille de totaux :
    comparatif d'équipes tiré de la feuille (jamais mélangé avec un codage existant)."""
    from analytics.events import load_events
    if load_events(text or "", period_s=period_s, overtime_s=overtime_s)[0]:
        return ""
    box = _box_score(db, match.id)
    rows = box_score.from_csv(box.csv_text) if box and box.csv_text else []
    if not rows:
        # P2-1199 : tableau d'équipes importé seul — le comparatif n'affichait que des « – » alors que le tableau donne
        # buts, tirs, arrêts… ; repris ici (tel qu'importé), toujours détaillé en fin de rapport.
        sheet = _team_sheet(db, match)
        if sheet:
            return team_sheet_mod.comparison_html(sheet, {"A": names[0], "B": names[1]}).replace(
                'id="cmpTableauEquipes"', 'id="cmpComparatifTableau"', 1)
        return ""
    html = box_score.comparison_html(rows, {"A": names[0], "B": names[1]}, goals=_box_own_goals(db, match))
    partial_scope = _box_partial_scope(db, match)
    if html and partial_scope:  # P2-2370 : totaux d'une période (« Q1 ») présentés comme ceux du match dans le comparatif
        html = html.replace('<div id="cmpFeuille">', '<div id="cmpFeuille"><p class="sub warn" id="cmpFeuillePartielle">'
                            + escape(f"Attention : {partial_scope} — chiffres ci-dessous de cette partie seulement, "
                                     "pas ceux du match entier.") + '</p>', 1)
    checks = box_score.conceded_checks(rows, {"A": names[0], "B": names[1]}) if html else []
    if checks:  # P2-2424 (sonde 682) : « Arrêts % 63 % » du comparatif sans réserve, le contrôle n'était dit qu'en fin de rapport
        html = html.replace('<div id="cmpFeuille">', '<div id="cmpFeuille"><p class="sub warn" id="cmpFeuilleControles">'
                            + escape("« Arrêts % » et « Buts encaissés » ci-dessous à vérifier (feuille incohérente, rien n'est "
                                     "corrigé) : " + " ".join(checks)) + '</p>', 1)
    sheet = _team_sheet(db, match)
    if html and sheet:  # P2-1210 : comparatif de la feuille par joueuse (6 – 3) sous un en-tête 7 – 3 venu du tableau d'équipes
        tot = box_score.team_totals(rows)
        diff = [T for T in ("A", "B") if tot[T].get("buts") != sheet[T]["buts"]]
        # P3-2151 (sonde 655 : feuille par joueuse 3 – 1, tableau d'équipes 2 – 1) : « il compte des buts absents des lignes
        # de joueuses » n'est vrai que si le tableau compte PLUS de buts que la feuille pour chaque équipe qui diffère.
        def _more(T):
            a, b = tot[T].get("buts"), sheet[T]["buts"]
            return isinstance(a, (int, float)) and isinstance(b, (int, float)) and b > a
        what = (", il compte des buts absents des lignes de joueuses" if diff and all(_more(T) for T in diff) else
                ", ses buts diffèrent de ceux des lignes de joueuses")
        partial = _box_partial_scope(db, match)  # P3-1891 : feuille d'une partie du match seulement, pas comparable
        gaps = [] if partial else team_sheet_mod.box_gaps(sheet, rows, {"A": names[0], "B": names[1]})  # P1-1214
        html = html.replace('<div id="cmpFeuille">', '<div id="cmpFeuille"><p class="sub" id="cmpFeuilleTableau">'
                            + escape(f"Un tableau de totaux par équipe est aussi importé (buts {names[0]} {sheet['A']['buts']} – "
                                     f"{sheet['B']['buts']} {names[1]}"
                                     + (f" ; {partial}, elle n'est pas comparée à ce tableau" if partial and diff else
                                        what if diff else "")
                                     + ") : ses indicateurs, tels qu'importés, sont dans « Tableau de totaux par équipe importé »."
                                     + (" Écarts avec la feuille par joueuse, à vérifier (rien n'est corrigé ; comparatif ci-dessous "
                                        "d'après la feuille) : " + " ; ".join(gaps) + "." if gaps else ""))
                            + ' <a href="#tableauEquipes">Voir le tableau</a></p>', 1)
    return html


def _box_goals(db: Session, match: Match) -> dict:
    """P2-1207 : buts par équipe de la feuille par joueuse (None si une ligne ne les donne pas), complétés par le tableau
    d'équipes du même match (buts sans joueuse) — pour le % d'arrêts calculé sur les buts adverses."""
    rows = _box_rows(db, match)
    goals = {T: sum(r["buts"] for r in rows if r["equipe"] == T)
             if any(r["equipe"] == T for r in rows) and all("buts" in r for r in rows if r["equipe"] == T) else None
             for T in ("A", "B")}
    return team_sheet_mod.complete_goals(goals, _team_sheet(db, match))


def _box_own_goals(db: Session, match: Match) -> dict:
    """P1-2400 (sonde 680) : buts à mettre en regard des AUTRES colonnes de la feuille par joueuse (% d'arrêts « arrêts / (arrêts +
    buts de l'adversaire) », passes décisives > buts…). Feuille d'une partie du match seulement (totaux de « Q1.csv ») : les buts
    du tableau d'équipes du match ENTIER ne la complètent pas — avant, « Arrêts % 67 / 25 » mêlait les arrêts de Q1 aux buts
    du match (3 – 1) dans le comparatif, le tableur feuille_equipes.csv et l'export. Sinon : ``_box_goals``."""
    if _box_partial_scope(db, match):
        rows = _box_rows(db, match)
        return {T: sum(r["buts"] for r in rows if r["equipe"] == T)
                if any(r["equipe"] == T for r in rows) and all("buts" in r for r in rows if r["equipe"] == T) else None
                for T in ("A", "B")}
    return _box_goals(db, match)


def _box_teams_csv(db: Session, match: Match, names: dict) -> str:
    """Tableur « comparatif des équipes » de la feuille par joueuse ; P1-2400 : feuille d'une partie du match seulement, dite
    par une dernière ligne « portée » (avant : rien ne la distinguait des totaux du match)."""
    text = box_score.teams_csv(_box_rows(db, match), names, goals=_box_own_goals(db, match))
    partial = _box_partial_scope(db, match)
    if partial and _box_rows(db, match):
        from analytics.stats_export import _csv
        text = text + _csv([["portée", partial + " — pas les totaux du match entier", ""]])
    # P1-2413 (sonde 681) : arrêts + buts subis > tirs adverses, buts encaissés ≠ buts adverses : « Arrêts % » donné sans réserve
    # dans le tableur (la page Statistiques dit « % d'arrêts non fiable »). Lignes « à vérifier » ajoutées, rien n'est corrigé.
    checks = _box_team_checks(db, match, names)
    if checks:
        from analytics.stats_export import _csv
        text = text + _csv([["à vérifier", c, ""] for c in checks])
    return text


def _box_team_checks(db: Session, match: Match, names: dict) -> list[str]:
    """P1-2411 / P1-2413 / P2-2415 : contrôles des TOTAUX D'ÉQUIPE de la feuille par joueuse (arrêts + buts subis > tirs adverses,
    buts encaissés ≠ buts adverses, passes décisives > buts, exclusions provoquées > commises adverses, penalties, sprints) pour
    le rapport exporté et le tableur ; la page Statistiques les donne déjà (« Feuille de match importée »). Rien n'est corrigé."""
    try:
        rows = _box_rows(db, match)
        if not rows:
            return []
        return (box_score.conceded_checks(rows, names)
                + box_score.team_cross_checks(rows, names, goals=_box_own_goals(db, match)))
    except Exception:
        return []


def _coded_period_goals(events) -> dict:
    """P3-2780 : buts codés par période (quarts, hors tirs au but) des seules périodes où une action est codée."""
    from analytics.events import SHOOTOUT
    out: dict = {}
    for e in events or []:
        if e.get("situation") == SHOOTOUT:
            continue
        try:
            p = int(e.get("periode"))
        except (TypeError, ValueError):
            continue
        row = out.setdefault(p, {"A": 0, "B": 0})
        if e.get("type") == "tir" and e.get("issue") == "but" and e.get("equipe") in ("A", "B"):
            row[e["equipe"]] += 1
    return out


def _period_sheets_board_checks(db: Session, match: Match, sheet_goals: dict, label: dict, halves: bool,
                                source: str = "feuille", other: dict | None = None, coded: dict | None = None) -> list[str]:
    """P2-1565 : feuilles par joueuse de période additionnées comparées au score lu au tableau en fin de période (sonde 590 :
    feuille de P1 « Granville 2 buts » alors que le tableau lisait 1–0 à P1 0:00, non dit quand le codage concorde avec le tableau)."""
    if not sheet_goals:
        return []
    observations = _score_observations(db, match)  # vidéo actuelle seulement (jamais ``stale_source``)
    if not observations:
        return []
    from analytics.scoreboard_clock import period_sheets_vs_board
    from services.analysis_diagnostics import coded_team_side, short_part_span
    try:
        from services import analysis_product
        diag = (analysis_product.cached_snapshot(db, match) or {}).get("diagnostics") or {}
        ocr = diag.get("latest_repeated_score")
        pending = [{"from_s": m.get("from_s"), "to_s": m.get("to_s"),  # P3-1900
                    "txt": (f"partie {m['part']} du lien capturée seulement "
                            f"{short_part_span(m['captured_s'], m.get('start_s'))}")}
                   for m in diag.get("short_captured_parts") or [] if isinstance(m, dict) and m.get("part")
                   and m.get("captured_s") is not None and not m.get("refilmed_in_next")]  # P1-2260
    except Exception:
        ocr, pending = None, []
    return period_sheets_vs_board(sheet_goals, observations, a_side=coded_team_side(label, ocr), names=label, halves=halves,
                                  source=source, pending=pending, other=other, coded=coded)  # P2-2691 ; P3-2780


def _box_coding_comparison(db: Session, match: Match, box, coded_text: str):
    """Actions codées comparées à la feuille de totaux (P1-1103 : seulement celles de SA période pour une feuille d'une
    partie du match) : (événements, comparés, périodes manquantes, note de période, note « écarts ci-dessus »)."""
    from analytics.events import load_events, missing_regular_periods, split_shootout
    period_s, overtime_s = _period_settings(db, match.id)
    events, _ = split_shootout(load_events(coded_text or "", period_s=period_s, overtime_s=overtime_s)[0])
    period_note = _box_period_note(db, match).strip()
    compared, missing = events, missing_regular_periods(events)
    scope = ""
    pending = _box_period_sheets(db, match, box.csv_text) if period_note else None
    if pending and isinstance(pending.get("shown"), int) and pending["shown"] in pending["sheets"]:
        # P1-1103 : feuille d'une partie du match seulement (périodes ajoutées une par une, incomplètes) : comparée aux seules actions
        # codées de SA période — avant, comparée à tout le match (« 1 but sur la feuille, 2 dans le codage » pour un but codé en P2) et
        # « la feuille couvre le match entier », contraire à la note juste en dessous.
        shown = pending["shown"]
        quarters = {shown} if pending["kind"] == "Q" else ({1, 2} if shown == 1 else {3, 4})
        compared = [e for e in events if _int_or_none(e.get("periode")) in quarters]
        missing = []
        if events:  # P2-2380 : sans aucune action codée, il n'y a pas d'écart « ci-dessus »
            scope = ", ".join(f"P{q}" for q in sorted(quarters))
            period_note += f" Écarts ci-dessus : feuille comparée aux seules actions codées en {scope}."
    return events, compared, missing, period_note, scope


def _box_gaps_with_rejected(gaps: list, match: Match, coding, names: tuple[str, str]) -> list:
    """P2-2682 (sonde 708) : « Granville : 3 buts sur la feuille importée, 2 dans le codage. » alors que le 3ᵉ but de
    Granville a été rejeté au dernier import (chrono invalide) : la cause sûre est dite quand les buts rejetés de l'équipe
    font exactement l'écart (feuille au-dessus du codage). Rien n'est compté ni corrigé."""
    try:
        rej = _rejected_goals(match, coding) or {}
    except Exception:  # noqa: BLE001
        return gaps
    if not any(rej.get(T) for T in ("A", "B")):
        return gaps
    out = []
    for g in gaps:
        text = str(g)
        for T, name in zip(("A", "B"), names):
            m = re.match(rf"^{re.escape(name)} : (\d+) buts? sur la feuille importée, (\d+) dans le codage\.$", text)
            n = int(rej.get(T) or 0)
            if m and n and int(m.group(1)) - int(m.group(2)) == n:
                text = (text[:-1] + f" — {nb(n, 'but', 'buts')} de {name} {'rejeté' if n == 1 else 'rejetés'} à l'import, "
                        f"{'non compté' if n == 1 else 'non comptés'} (à recoder) : {'il explique' if n == 1 else 'ils expliquent'} "
                        "cet écart.")
                break
        out.append(text)
    return out


def _team_sheet_checks_with_board(db: Session, match: Match, checks: list, coding=None) -> list:
    """P3-2840 (sonde 724) : écart d'un tableau d'équipes de période déclarée SOUS le codage dont le tableau de score lu par la
    vidéo montre les buts codés : dit dans l'avis d'import et son rappel (``box_score.board_confirms_team_sheet_period_gap``).
    Jamais bloquant, rien n'est corrigé."""
    if not checks or not any("tableau de totaux par équipe déclaré P" in str(c) for c in checks):
        return checks
    try:
        from analytics.events import load_events
        coding = coding if coding is not None else _coding(db, match.id)
        period_s, overtime_s = _period_settings(db, match.id)
        events = load_events((coding.csv_text if coding else "") or "", period_s=period_s, overtime_s=overtime_s)[0]
        names = _names(match, coding)
        label = {"A": names[0], "B": names[1]}
        return box_score.board_confirms_team_sheet_period_gap(checks, events, label, _score_observations(db, match),
                                                              _board_side(db, match, label))
    except Exception:  # noqa: BLE001 — un avis facultatif ne casse jamais la page
        return checks


def _box_gaps_with_board(db: Session, match: Match, gaps: list, compared, names: tuple[str, str]) -> list:
    """P2-2690 (sonde 709) : écart de buts feuille par joueuse / codage (feuille sous le codage) dont le tableau de score lu
    par la vidéo montre les buts codés : dit (``box_score.board_confirms_goal_gaps``). Jamais bloquant."""
    if not gaps or not compared:
        return gaps
    try:
        label = {"A": names[0], "B": names[1]}
        return box_score.board_confirms_goal_gaps(gaps, compared, label, _score_observations(db, match),
                                                  _board_side(db, match, label))
    except Exception:  # noqa: BLE001
        return gaps


def _box_gaps_with_team_sheet(db: Session, match: Match, gaps: list, names: tuple[str, str]) -> list:
    """P3-2713 (sonde 711 `sonde_youtube_capture.py --parties 2 --xml --feuilles ecart --tableaux mt-juste --xlsx fichiers
    --duree 8`) : « Granville : 2 buts sur la feuille importée, 1 dans le codage. » taisait que le tableau d'équipes importé
    (match entier) en compte aussi 1, comme le codage → « — le tableau d'équipes importé en compte 1, comme le codage : la
    feuille est plutôt à vérifier. » Seulement pour une feuille et un tableau du match entier et une ligne pas encore
    expliquée (but rejeté, tableau de score lu : P2-2682 / P2-2690). Rien n'est corrigé."""
    if not gaps:
        return gaps
    try:
        if _box_period_note(db, match).strip() or _is_video_journal_team_sheet(db, match):
            return gaps
        sheet = _team_sheet(db, match)
        if not sheet or _team_sheet_scope(db, match, [])[1]:
            return gaps
        team = {T: (sheet.get(T) or {}).get("buts") for T in ("A", "B")}
    except Exception:  # noqa: BLE001
        return gaps
    try:  # P2-2851 : buts des feuilles de période et buts codés par période (écart situé dans des périodes non codées ?)
        box = _box_score(db, match.id)
        per_goals, halves = _box_period_goals(db, match, box.csv_text if box else "")
        coded = _with_coded_goals({"x": 1}, db, match) if per_goals else None
        coded = (coded or {}).get("coded") or {}
    except Exception:  # noqa: BLE001
        per_goals, halves, coded = {}, False, {}
    out = []
    for g in gaps:
        text = str(g)
        for T, name in zip(("A", "B"), names):
            m = re.match(rf"^{re.escape(name)} : (\d+) buts? sur la feuille importée, (\d+) dans le codage\.$", text)
            if m and isinstance(team[T], int) and team[T] == int(m.group(2)) != int(m.group(1)):
                where = box_score.excess_in_uncoded_periods(per_goals, halves, coded, T, int(m.group(1)) - int(m.group(2)))
                if where:
                    n = int(m.group(1)) - int(m.group(2))
                    text = (text[:-1] + f" — le tableau d'équipes importé en compte {team[T]}, comme le codage, mais "
                            f"{'ce but' if n == 1 else f'ces {n} buts'} de la feuille {'est' if n == 1 else 'sont'} en "
                            f"{where} ({'période non codée' if ',' not in where else 'périodes non codées'}) : le codage ne "
                            "départage pas la feuille et le tableau d'équipes, l'un des deux est à vérifier.")
                else:
                    text = text[:-1] + f" — le tableau d'équipes importé en compte {team[T]}, comme le codage : la feuille est plutôt à vérifier."
                break
        out.append(text)
    return out


def box_coding_gaps_text(db: Session, match: Match, names: tuple[str, str], coded_text: str) -> str:
    """P2-2491 (sonde 689) : écarts feuille de totaux / codage (« Rouen : 4 buts sur la feuille importée, 2 dans le
    codage »), dits sur la page et dans le rapport, repris dans le README du dossier (muet avant). Vide sans écart."""
    box = _box_score(db, match.id)
    rows = box_score.from_csv(box.csv_text) if box and box.csv_text else []
    if not rows or not coded_text:
        return ""
    _events, compared, _missing, _note, scope = _box_coding_comparison(db, match, box, coded_text)
    gaps = box_score.compare_with_coding(rows, compared, {"A": names[0], "B": names[1]}) if compared else []
    gaps = _box_gaps_with_rejected(gaps, match, _coding(db, match.id), names)  # P2-2682
    gaps = _box_gaps_with_board(db, match, gaps, compared, names)  # P2-2690
    gaps = _box_gaps_with_team_sheet(db, match, gaps, names)  # P3-2713
    if not gaps:
        return ""
    shown = [str(g).strip().rstrip(".") for g in gaps[:6]]
    return ("écarts avec le codage, à vérifier (dits dans rapport_statistique.html"
            + (f" ; feuille comparée aux seules actions codées en {scope}" if scope else "") + ") : "
            + " ; ".join(shown) + (f" ; et {len(gaps) - 6} autre(s)" if len(gaps) > 6 else ""))


def _box_score_html(db: Session, match: Match, names: tuple[str, str], coded_text: str) -> str:
    box = _box_score(db, match.id)
    rows = box_score.from_csv(box.csv_text) if box and box.csv_text else []
    if not rows:
        return ""
    period_s, overtime_s = _period_settings(db, match.id)
    label = {"A": names[0], "B": names[1]}
    events, compared, missing, period_note, _scope = _box_coding_comparison(db, match, box, coded_text)
    sheet_goals, sheet_halves = _box_period_goals(db, match, box.csv_text) if not period_note else ({}, False)
    # P2-1562 / P3-1563 : feuilles de période (ou de mi-temps) additionnées : buts comparés période par période
    video_end = _video_diag(db, match, "video_end_unfilmed") if (sheet_goals or missing) else None
    period_goals = box_score.period_goal_checks(sheet_goals, events, label, halves=sheet_halves,  # P3-1661 : captures en attente
                                                video_end=_end_with_side(db, match, video_end or _video_end_pending(db, match),
                                                                         label) if sheet_goals else None,  # P3-2000
                                                unfilmed_pieces=_unfilmed_pieces(db, match) if sheet_goals else None,  # P3-1840
                                                other=_other_period_goals(_team_period_goals_arg(_team_sheet(db, match)),
                                                                          sheet_halves) if sheet_goals else None,  # P3-1950
                                                observations=_score_observations(db, match) if sheet_goals else None,  # P3-2301
                                                board_side=_board_side(db, match, label) if sheet_goals else None,
                                                rejected=_rejected_goal_rows(match, _coding(db, match.id))
                                                if sheet_goals else None)  # P2-2670
    period_goals += box_score.shorten_repeated_end_verdict(period_goals, _period_sheets_board_checks(  # P3-2810
        db, match, sheet_goals, label, sheet_halves, other=_other_period_goals(  # P2-1565
            _team_period_goals_arg(_team_sheet(db, match)), sheet_halves) if sheet_goals else None,  # P2-2691
        coded=_coded_period_goals(events) if sheet_goals else None))  # P3-2780
    goal_free = _goal_free_periods(missing, sheet_goals, sheet_halves)  # P3-1700
    return box_score.render_html(rows, label, _box_gaps_with_team_sheet(db, match, _box_gaps_with_board(  # P3-2713
                                     db, match, _box_gaps_with_rejected(  # P2-2682
                                         box_score.compare_with_coding(rows, compared, label) if compared else [],
                                         match, _coding(db, match.id), names), compared, names), names),  # P2-2690
                                 missing,
                                 ([period_note] if period_note else [])  # P1-1090
                                 + period_goals
                                 + box_score.minutes_checks(rows, label, period_s, overtime_s)
                                 + box_score.conceded_checks(rows, label)
                                 + box_score.foul_checks(rows, label)
                                 + box_score.cap_checks(rows, label)
                                 + box_score.keeper_checks(rows, label)  # P2-1430
                                 + box_score.situation_sum_checks(rows, label)  # P2-1421
                                 # P1-1418 : passes décisives > buts, exclusions / penalties obtenus > commis adverses, sprints > périodes
                                 + box_score.team_cross_checks(rows, label, goals=_box_own_goals(db, match),
                                                               periods=max([4] + [p for p in (_int_or_none(e.get("periode")) for e in events)
                                                                                  if p is not None])),
                                 video_end=video_end or (_video_end_pending(db, match) if missing else None),  # P3-1650 / P3-1660
                                 goal_free=goal_free, goal_free_halves=sheet_halves)  # P3-1811


def _goal_free_periods(missing, sheet_goals, halves):
    """P3-1700 : périodes sans événement codé dont la feuille de période (ou de mi-temps) importée compte 0 but pour les deux
    équipes (buts lisibles). Une feuille de mi-temps à 0 but couvre ses deux quarts."""
    out = []
    for p in missing or []:
        q = _int_or_none(p)
        if q is None or q > 4:
            continue
        sheet = (sheet_goals or {}).get((1 if q <= 2 else 2) if halves else q) or {}
        if sheet and all(sheet.get(T) == 0 for T in ("A", "B")):
            out.append(q)
    return out


# P2-1390 : parties vidéo importées À LA CRÉATION du match, pas encore assemblées (assemblage en tâche de fond) quand
# les fichiers de stats créés avec elles sont importés : {match_id: (décalages, durée totale)} lus par ffprobe sur les
# parties enregistrées, dans l'ordre d'assemblage. Avant : chaque ligne « partie 2 » était rejetée (« aucune vidéo
# assemblée en plusieurs parties »). Posé seulement pendant cet import (``pending_parts``), jamais deviné.
_PENDING_PARTS: dict[int, tuple[list[float], float]] = {}
_PENDING_PART_NAMES: dict[int, list[str]] = {}  # P2-1394 : noms des fichiers vidéo, même ordre que les décalages


@contextmanager
def pending_parts(match_id: int, offsets: list[float] | None, duration: float | None, names=None):
    if offsets and len(offsets) > 1 and duration:
        _PENDING_PARTS[match_id] = (list(offsets), float(duration))
        if names and len(names) == len(offsets):
            _PENDING_PART_NAMES[match_id] = [str(n or "") for n in names]
    try:
        yield
    finally:
        _PENDING_PARTS.pop(match_id, None)
        _PENDING_PART_NAMES.pop(match_id, None)


def _pending(match: Match):
    if getattr(match, "video_source", None) == "upload" and not getattr(match, "video_path", None):
        return _PENDING_PARTS.get(getattr(match, "id", None))
    return None


def _part_offsets(match: Match, db: Session | None = None) -> list[float]:
    """Décalages (s) des parties d'une vidéo importée en plusieurs fichiers, sinon des liens YouTube du
    match dont les durées précédentes sont relevées (vide sinon : aucune partie au-delà n'est calée)."""
    pending = _pending(match)
    if pending:
        return list(pending[0])
    if getattr(match, "video_source", None) != "upload" or not getattr(match, "video_path", None):
        if db is not None and not getattr(match, "video_path", None):
            parts = _youtube_parts(db, match.id)
            if len(parts) > 1:
                return youtube_parts.offsets(parts)
        return []
    from analysis_product_routes import UPLOAD_DIR
    from services.video_parts import read_manifest
    manifest = read_manifest(UPLOAD_DIR / Path(match.video_path).name) or {}
    offsets = []
    for part in manifest.get("parts") or []:
        try:
            offsets.append(float(part.get("offset") or 0))
        except (TypeError, ValueError, AttributeError):
            return []
    return offsets


def _part_spans(match: Match, db: Session | None = None) -> list[tuple[str, float, float | None]]:
    """P2-1394 : (nom du fichier vidéo, début, durée) de chaque partie d'une vidéo IMPORTÉE en plusieurs fichiers — parties
    en attente d'assemblage (``pending_parts``) ou manifeste de la vidéo assemblée. Vide sinon (liens YouTube, une partie)."""
    pending = _pending(match)
    if pending:
        names = _PENDING_PART_NAMES.get(getattr(match, "id", None)) or []
        offsets, total = pending
        if len(names) != len(offsets):
            return []
        ends = list(offsets[1:]) + [total]
        return [(names[i], float(offsets[i]), float(ends[i]) - float(offsets[i])) for i in range(len(offsets))]
    if db is not None and not getattr(match, "video_path", None):
        return _youtube_spans(_youtube_parts(db, match.id))
    if getattr(match, "video_source", None) != "upload" or not getattr(match, "video_path", None):
        return []
    from analysis_product_routes import UPLOAD_DIR
    from services.video_parts import read_manifest
    manifest = read_manifest(UPLOAD_DIR / Path(match.video_path).name) or {}
    spans = []
    for part in manifest.get("parts") or []:
        try:
            duration = float(part.get("duration") or 0) or None
            spans.append((str(part.get("name") or ""), float(part.get("offset") or 0), duration))
        except (TypeError, ValueError, AttributeError):
            return []
    return spans if len(spans) > 1 else []


def _youtube_spans(parts: list[dict]) -> list[tuple[str, float, float | None]]:
    """P2-1397 : (libellé écrit devant le lien, début, durée) des liens YouTube d'un match en plusieurs parties, pour les
    parties dont le début est calé (durées précédentes relevées). Libellé absent → nom vide (aucun journal reconnu)."""
    if len(parts or []) < 2:
        return []
    offsets = youtube_parts.offsets(parts)
    return [(str(parts[i].get("label") or ""), float(offsets[i]), youtube_parts.valid_duration(parts[i].get("duration_s")))
            for i in range(len(offsets))]


_NO_ASSEMBLY = "(aucune vidéo assemblée en plusieurs parties) — pour des liens YouTube, ouvrir chaque partie précédente dans la page de codage relève sa durée"


def _no_valid_event_detail(bundle_notes, conflicts, errors) -> str:
    """Message du refus « aucun événement valide » : la vraie raison d'abord.

    P0-969 : quarts non lus. P2-2270 (sonde 667 `sonde_deux_fichiers.py --sans-chrono --reimport Q2bis.xml`) : journal
    à temps vidéo codé sur le fichier de la partie 2, réimporté seul : toutes ses lignes étaient refusées (« période 2
    du fichier ≠ période 1 lue au tableau ») et l'avertissement P2-2162 qui en donne la cause (instants comptés depuis
    le début de la partie 2 ; colonne « partie » à ajouter) n'était dit qu'avec un import en partie réussi : il est
    repris ici, avant les lignes refusées."""
    said = [n for n in bundle_notes if "non lus" in n and "quart" in n]
    said += [str(c) for c in conflicts or [] if "semblent comptés depuis le début de la partie" in str(c)
             and c not in bundle_notes][:2]
    detail = "Aucun événement valide dans le(s) fichier(s). " + " · ".join(said + list(errors[:5]))
    return detail[:2500]


def _assembling_parts_hint(db: Session, match: Match, errors: list[str]) -> list[str]:
    """P2-1392 : lignes « partie 2 » importées pendant que les parties vidéo du match sont ENCORE en cours d'assemblage
    (fichiers importés, vidéo assemblée pas encore enregistrée) : le refus parlait de liens YouTube. Il dit désormais
    d'attendre la fin de l'assemblage puis de réimporter (rien n'est deviné : les lignes restent refusées)."""
    if not (getattr(match, "video_source", None) == "upload" and not getattr(match, "video_path", None)):
        return errors
    if not any(_NO_ASSEMBLY in e for e in errors):
        return errors
    try:
        from video_action_routes import workflow_active
        active = workflow_active(db, match.id)
    except Exception:
        active = False
    if not active:
        return errors
    hint = ("(les parties vidéo importées sont en cours d’assemblage) — réimporter ce fichier quand l’analyse de la "
            "vidéo a démarré : les débuts des parties seront alors connus")
    return [e.replace(_NO_ASSEMBLY, hint) for e in errors]


def _part_count(match: Match, db: Session) -> int:
    """P1-317 : nombre de parties vidéo du match, calées ou non (liens YouTube dont les durées ne sont pas toutes
    relevées). 0 pour une vidéo importée : son manifeste cale toutes ses parties (``_part_offsets``)."""
    if getattr(match, "video_path", None):
        return 0
    parts = _youtube_parts(db, match.id)
    return len(parts) if len(parts) > 1 else 0


def _video_duration(match: Match, db: Session | None = None) -> float | None:
    """P1-225 : durée (s) de la vidéo du match à laquelle se rapporte video_s, si elle est connue sans deviner :
    fichier(s) importé(s) (manifeste d'assemblage, sinon ffprobe) ou liens YouTube dont toutes les durées sont relevées.
    None sinon (capture navigateur, lien unique sans durée…) : aucun instant n'est alors retiré."""
    pending = _pending(match)
    if pending:
        return pending[1]
    try:
        if getattr(match, "video_source", None) == "upload" and getattr(match, "video_path", None):
            from analysis_product_routes import UPLOAD_DIR
            from services.video_parts import read_manifest
            path = UPLOAD_DIR / Path(match.video_path).name
            manifest = read_manifest(path) or {}
            duration = float(manifest.get("duration") or 0)
            if duration <= 0:
                from services.browser_capture_media import ffprobe_video
                meta = ffprobe_video(path)
                duration = float(meta.get("duration") or 0) if meta.get("ok") else 0.0
            return duration if math.isfinite(duration) and duration > 0 else None
        if db is not None and not getattr(match, "video_path", None):
            parts = _youtube_parts(db, match.id)
            durations = [youtube_parts.valid_duration(p.get("duration_s")) for p in parts]
            if durations and all(d is not None for d in durations):
                return round(sum(durations), 3)
    except Exception:  # durée illisible : on ne retire rien plutôt que de bloquer l'import
        return None
    return None


def _clip(text, limit: int) -> str:
    """P3-2472 : point d'import trop long coupé à la fin d'un mot, avec « … » (avant : coupé au caractère, en plein mot —
    « … feuille Granville 2 – 1 Li »)."""
    text = str(text or "")
    if len(text) <= limit:
        return text
    cut = text[:limit - 2]
    space = cut.rfind(" ")
    if space > limit * 0.6:
        cut = cut[:space]
    return cut.rstrip(" ,;:—–-(") + " …"


def _file_date_link_html(match: Match, notes) -> str:
    """P2-2484 : date lue dans un fichier importé (P3-2471) : l'avis disait « la renseigner sur le match » sans chemin pour le
    faire. Lien vers la page « Modifier le match », date pré-remplie, à valider par la coach (jamais appliquée seule)."""
    if (getattr(match, "match_date", "") or "").strip():
        return ""
    for note in notes or []:
        m = re.match(r"date écrite dans « (.*?) » : (\d{2})/(\d{2})/(\d{4}), antérieure", str(note))
        if m:
            iso = f"{m.group(4)}-{m.group(3)}-{m.group(2)}"
            return (f'<p id="fileDateApply"><a href="/matches/{match.id}/modifier?date={iso}&amp;retour=statistiques">'
                    f'Renseigner le {m.group(2)}/{m.group(3)}/{m.group(4)} comme date du match</a> (lue dans '
                    f'« {escape(m.group(1))} » ; à valider sur la page suivante, seulement si c\'est bien la date du match : '
                    f'les durées d\'exclusion et de possession du rapport en dépendent)</p>')
    return ""


def _file_date_notes(match: Match, originals) -> list[str]:
    """P3-2471 : date écrite dans un fichier importé (ligne de titre « Date : 12/10/2024 », clé « date » d'un JSON) alors
    que le match n'a pas de date : les règles actuelles étaient supposées sans un mot. La date n'est jamais appliquée seule
    (ce peut être celle de l'export) ; elle est dite quand elle change les règles (avant juillet 2025)."""
    from analytics.rules import CHANGE_DATE, RULES_BEFORE_2025, file_match_date, parse_match_date
    dated = parse_match_date(getattr(match, "match_date", "") or "")
    found = {}
    for name, raw in originals or []:
        text = raw
        try:  # classeur Excel : ligne de titre de la 1re feuille (cellule texte « Date : 12/10/2024 »)
            from analytics.xlsx_import import is_xlsx, xlsx_title_date, xlsx_to_csv
            if raw is not None and is_xlsx(raw):
                text = xlsx_title_date(raw) or xlsx_to_csv(raw)  # P3-2480 : case date stockée en nombre Excel
        except Exception:
            text = None
        day = text if hasattr(text, "year") else (file_match_date(text) if text is not None else None)
        if day and (dated and abs((day - dated).days) > 1 or not dated and day < CHANGE_DATE):
            found.setdefault(day, name)
    if dated:
        # P1-2485 : match daté, fichier d'une autre date (un mauvais fichier parmi plusieurs ?) : dit, rien n'est changé.
        return [f"date écrite dans « {name} » : {day.strftime('%d/%m/%Y')}, différente de la date du match "
                f"({dated.strftime('%d/%m/%Y')}) — fichier d'un autre match, ou date de l'export ? Lignes gardées telles "
                f"quelles : à vérifier" for day, name in sorted(found.items())][:2]
    return [f"date écrite dans « {name} » : {day.strftime('%d/%m/%Y')}, antérieure à juillet 2025 — non appliquée (peut être "
            f"celle de l'export) : si c'est la date du match, la renseigner sur le match (règles d'avant juillet 2025 : "
            f"exclusion {RULES_BEFORE_2025.exclusion_s} s, possession {RULES_BEFORE_2025.possession_s} s ; règles actuelles "
            f"supposées en attendant)" for day, name in sorted(found.items())][:2]


def _parse_absent_zero(value) -> bool:
    """P2-519 : case « joueuse absente d'une feuille de période = n'a pas joué (0) » : cochée ou non, jamais devinée."""
    v = (value if isinstance(value, str) else "").strip().lower()
    if v in ("", "0", "non", "false", "off"):
        return False
    if v in ("1", "oui", "true", "on"):
        return True
    raise ValueError("Option « joueuse absente = 0 » : valeur non reconnue (cocher ou décocher la case).")


@router.post("/matches/{match_id}/codage/import")
async def coding_import(
    match_id: int,
    request: Request,
    files: list[UploadFile] = File(...),
    mode: str = Form("remplacer"),
    equipe_a: str = Form(""),
    equipe_b: str = Form(""),
    categorie: str = Form(""),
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
    """Importe un ou plusieurs CSV d'événements (ex. un par période, ou feuille exportée d'un autre outil).

    mode=remplacer : le codage existant est remplacé ; mode=ajouter : les lignes importées sont fusionnées
    au codage existant (doublons exacts entre sources ignorés). Seules les lignes valides sont enregistrées.
    """
    # P1-828 : lecture et calculs dans un fil à part. Sur la boucle d'événements, un gros fichier (2 Mo de lignes
    # rejetées : 13 s) figeait le site pour tout le monde. Verrou par match : deux envois simultanés restent l'un après l'autre.
    return await run_in_threadpool(
        _coding_locked, _coding_import, match_id, request, db, files=files, mode=mode, equipe_a=equipe_a, equipe_b=equipe_b,
        categorie=categorie, notre_equipe=notre_equipe, equipe_fichiers=equipe_fichiers, colonne_temps=colonne_temps,
        fichiers_inverses=fichiers_inverses, periodes_fichiers=periodes_fichiers,
        periodes_absentes_zero=periodes_absentes_zero, equipes_fichiers=equipes_fichiers, sigles_fichiers=sigles_fichiers)


def _coding_locked(work, match_id: int, request: Request, db: Session, **options):
    """Écriture du codage d'un match, exécutée dans un fil : jamais deux à la fois pour un même match (sans cela, deux
    enregistrements simultanés se croiseraient et la vérification de révision ne protégerait plus rien)."""
    from services.match_write_lock import match_write_lock
    with match_write_lock("codage", match_id, db):
        return work(match_id, request, db, **options)


def _coding_import(match_id: int, request: Request, db: Session, *, files, mode, equipe_a, equipe_b, categorie,
                   notre_equipe, equipe_fichiers, colonne_temps, fichiers_inverses, periodes_fichiers,
                   periodes_absentes_zero, equipes_fichiers=(), sigles_fichiers=()):
    user, match = _owned_match(match_id, request, db)
    try:  # P2-90 : notre équipe (A) à domicile / à l'extérieur -> colonne « Home / Away » traduite
        venue = parse_venue(notre_equipe)
        # P2-326 : équipe déclarée des fichiers sans colonne equipe (feuille d'une seule équipe), jamais devinée.
        file_team = normalize_file_team(equipe_fichiers)
        # P2-1220 : équipe déclarée fichier par fichier (« feuille1.csv » = A, « feuille2.csv » = B), prioritaire.
        from analytics.app_bridge import declared_file_teams, parse_declared_teams
        file_team = declared_file_teams(file_team, parse_declared_teams(equipes_fichiers))
        # P2-1319 : sigle de club déclaré (« LUC = notre équipe ») pour un match saisi avec des noms courts, jamais deviné.
        from analytics.app_bridge import cleared_acronyms, parse_declared_acronyms, with_declared_acronyms
        said_acronyms = parse_declared_acronyms(sigles_fichiers)
        # P2-1320 : sigles déclarés à un import précédent de ce match : gardés (« LUC= » les efface, une déclaration les remplace).
        declared_acronyms = _merged_acronyms(db, match, user, said_acronyms, cleared_acronyms(sigles_fichiers))
        # P2-1325 : sigles lus avec un choix gardé (non redit à cet import) : rappelés dans le bandeau d'import.
        kept_used = {k.upper(): v for k, v in sorted(declared_acronyms.items()) if k not in said_acronyms}
        kept_info = {"kept_acronyms": kept_used} if kept_used else {}
        # P2-357 : sens déclaré d'une colonne « Temps » / « Time » ambiguë (restant, écoulé, vidéo), jamais deviné.
        time_column = normalize_time_column(colonne_temps)
        # P2-513 : période DÉCLARÉE d'un tableau d'équipes (un fichier par période), jamais devinée.
        if not isinstance(periodes_fichiers, (list, tuple)):  # appel direct sans le paramètre (défaut Form)
            periodes_fichiers = []
        declared_periods = team_sheet_mod.parse_declared_periods(periodes_fichiers)
        # P2-519 : « joueuse absente d'une feuille de période = 0 » : choix DÉCLARÉ (case à cocher), jamais par défaut.
        absent_zero = _parse_absent_zero(periodes_absentes_zero)
    except ValueError as exc:
        raise HTTPException(400, detail=str(exc))
    uploads = [f for f in (files or []) if f is not None and (f.filename or "")]
    if not uploads:
        raise HTTPException(400, detail="Sélectionne au moins un fichier CSV.")
    try:  # P2-807 : archive .zip de fichiers de stats : ses fichiers importés comme s'ils étaient choisis un par un
        uploads, archive_notes, _ = stats_archive.expand(uploads, STATS_FILE_EXTENSIONS, MAX_IMPORT_FILES,
                                                         MAX_IMPORT_BYTES)
    except ValueError as exc:
        raise HTTPException(400, detail=str(exc)[:1500])
    archive_info = {"archive_notes": [n[:400] for n in archive_notes[:6]]} if archive_notes else {}
    absent = [n for n in declared_periods if n not in {Path(f.filename or "").name for f in uploads}]
    if absent:
        raise HTTPException(400, detail="Période déclarée pour un fichier absent de l'import : " + ", ".join(absent)[:300])
    if len(uploads) > MAX_IMPORT_FILES:
        raise HTTPException(400, detail=f"Trop de fichiers (max {MAX_IMPORT_FILES}).")
    sources = []
    originals = []  # P1-1467 : fichiers tels qu'envoyés, gardés si le journal attend la lecture du tableau
    for upload in uploads:
        name = Path(upload.filename or "fichier.csv").name
        if Path(name).suffix.lower() in {".numbers", ".xlsb"}:
            # P2-55 : Numbers / Excel binaire : dire comment faire plutôt qu'un refus sec
            # (P2-335 : .ods LibreOffice et .xlsm Excel avec macros sont lus ; P2-420 : .xls Excel 97-2003 lu).
            raise HTTPException(400, detail=f"{name} : format non lu. Ouvre-le dans ton tableur et enregistre-le "
                                            "en .xlsx (Excel) ou en CSV, puis importe ce fichier.")
        if Path(name).suffix.lower() == ".pdf":
            # P2-110 : feuille de résultats officielle en PDF (World Aquatics, fédération) : tableau non relu de façon
            # fiable (colonnes sur deux lignes, blocs par équipe) — dire comment l'obtenir dans un format lu.
            raise HTTPException(400, detail=f"{name} : les PDF ne sont pas lus (tableaux non relus de façon fiable). "
                                            "Copie le tableau des joueuses dans un tableur (une ligne par joueuse : "
                                            "bonnet, buts/tirs, exclusions…) et enregistre-le en .xlsx ou CSV, "
                                            "ou demande le fichier Excel / CSV à l'organisateur.")
        from services.video_convert import CONVERT_EXTENSIONS
        if Path(name).suffix.lower() in {".mp4", ".webm", ".mov", ".m4v", ".ogv"} | CONVERT_EXTENSIONS:
            # P3-723 : vidéo choisie parmi les fichiers de stats -> dire où la mettre au lieu du refus générique
            raise HTTPException(400, detail=f"{name} : c'est une vidéo, pas un fichier de statistiques. Choisis-la dans "
                                            "« Vidéo(s) du match » (page Nouvelle analyse, avec les fichiers de stats si "
                                            "besoin) ou, pour un match existant, dans « Fichier(s) vidéo de ce match » "
                                            "de sa page résultat.")
        if Path(name).suffix.lower() not in STATS_FILE_EXTENSIONS:
            raise HTTPException(400, detail=f"{name} : seuls les fichiers .csv, .tsv, .txt, .xlsx / .xlsm / .xls (Excel), "
                                            ".ods (LibreOffice), .zip (dossier compressé), .xml "
                                            "(timeline Sportscode / Nacsport) ou .json (liste d'actions) sont acceptés.")
        raw = upload.file.read(MAX_IMPORT_BYTES + 1)
        upload.file.close()
        if Path(name).suffix.lower() == ".ods" and len(raw) <= MAX_IMPORT_BYTES:
            from analytics.xlsx_import import is_ods
            if not is_ods(raw):  # P2-335 : extension .ods mais pas un classeur OpenDocument (fichier renommé, abîmé)
                raise HTTPException(400, detail=f"{name} : ce n'est pas un classeur LibreOffice (.ods) lisible. "
                                                "Ouvre-le dans ton tableur et enregistre-le en .ods, .xlsx (Excel) "
                                                "ou en CSV, puis importe ce fichier.")
        if Path(name).suffix.lower() == ".xls" and len(raw) <= MAX_IMPORT_BYTES:
            from analytics.xlsx_import import is_workbook
            # P2-420 : un vrai .xls (Excel 97-2003) est lu ; un « .xls » texte (export tabulé d'un site) est lu comme
            # un CSV ; une page HTML ou un « Classeur XML 2003 » renommés .xls ne sont pas lus : le dire.
            # P2-421 : une page web AVEC tableau (« Exporter vers Excel » de nombreux sites) est lue tableau par tableau.
            head = raw[:512].lstrip(b"\xef\xbb\xbf\xff\xfe\x00 \t\r\n").lower()
            if not is_workbook(raw) and (head.startswith(b"<") or b"<\x00" == head[:2]):
                raise HTTPException(400, detail=f"{name} : ce « .xls » est en réalité une page web sans tableau ou un "
                                                "classeur XML (export d'un site). Ouvre-le dans ton tableur et "
                                                "enregistre-le en .xlsx (Excel) ou en CSV, puis importe ce fichier.")
            utf16 = raw[:2] in (b"\xff\xfe", b"\xfe\xff") or (raw[1:2] == b"\x00" and raw[3:4] == b"\x00")
            if not is_workbook(raw) and (raw[:4] == b"\xd0\xcf\x11\xe0" or (b"\x00" in raw[:4096] and not utf16)):
                raise HTTPException(400, detail=f"{name} : fichier Excel .xls illisible (tronqué ou endommagé). "
                                                "Ouvre-le dans ton tableur et enregistre-le en .xlsx (Excel) ou en "
                                                "CSV, puis importe ce fichier.")
        sources.append((name, raw if len(raw) <= MAX_IMPORT_BYTES else None))
        originals.append((name, raw if len(raw) <= MAX_IMPORT_BYTES else None))
    coding = _coding(db, match.id)
    default_a, default_b = _names(match, coding)
    aliases = with_declared_acronyms(team_aliases(equipe_a.strip() or default_a, equipe_b.strip() or default_b, venue),
                                     declared_acronyms)
    from analytics.structured import flatten_unread
    sources = flatten_unread(sources, aliases)  # P1-927 : JSON / XML rangés (équipes > joueuses, quarts > actions…)
    from analytics import bundle
    from analytics.app_bridge import BOX_CLASH_MARKER
    bundle_notes: list[str] = []
    bundle_notes += bundle.missing_results(sources)  # P1-954
    from analytics import roster_sheet  # P1-952 : effectif (bonnet + nom) : les noms servent, aucune joueuse n'est ajoutée
    sources, roster_names, roster_count = roster_sheet.collect(sources, aliases, bundle_notes, file_team)
    if not sources and not (mode == "ajouter" and coding and coding.csv_text):
        why = ("Nombres lus, mais statistique inconnue : rien à compter. " if any(roster_sheet.UNNAMED in n for n in bundle_notes) else
               f"Effectif seul ({len(roster_names)} nom(s) lu(s)), sans aucune statistique : rien à compter. L'importer avec la feuille "
               "de statistiques ou le journal d'actions du match. ")
        raise HTTPException(400, detail=(why + " · ".join(bundle_notes))[:1500])
    if not declared_periods and not any((n or "").strip() for n in (fichiers_inverses if isinstance(fichiers_inverses, (list, tuple)) else [])):
        sources = bundle.prepare(sources, aliases, bundle_notes, time_column)  # P0-944 / P1-945 : mi-temps, onglets d'un classeur
    # Feuilles de totaux par joueuse (buts, tirs… sans chronologie) : enregistrées à part, jamais datées.
    sources, box_files = _split_box_scores(sources, aliases)
    # P2-385 : fichiers DÉCLARÉS codés avec A / B inversées (staff adverse : « A » = son équipe) ; jamais deviné.
    if not isinstance(fichiers_inverses, (list, tuple)):  # appel direct sans le paramètre (défaut Form)
        fichiers_inverses = []
    swap_names = sorted({Path(n).name for n in fichiers_inverses if (n or "").strip()})
    box_names_set = {n for n, _ in box_files}
    if [n for n in swap_names if n in box_names_set]:
        raise HTTPException(400, detail="Inversion A / B : non prise en charge pour une feuille de totaux par joueuse "
                                        "(" + ", ".join(n for n in swap_names if n in box_names_set)[:200] + ") — "
                                        "corriger sa colonne équipe ou écrire le nom des équipes.")
    # P0-926 : journaux d'actions sans aucune colonne de temps (et rien d'autre) : actions comptées, jamais datées.
    untimed = None
    if sources and not swap_names and not declared_periods and not (coding and coding.event_count):
        from analytics import untimed_journal
        # P1-929 : à côté d'une feuille par joueuse ou d'un tableau d'équipes, lus chacun à leur façon puis réunis.
        beside = [(n, raw) for n, raw in sources if _read_team_sheet_source(raw, aliases) is not None]
        untimed = untimed_journal.read([s for s in sources if s not in beside], aliases, file_team,
                                       ("minute",) if _scoreboard_readings(db, match) else ("minute", "video")) if len(beside) < len(sources) else None
        if untimed and not untimed["actions"]:
            raise HTTPException(400, detail=("Aucune action lisible dans le(s) fichier(s). " + " · ".join(untimed["erreurs"][:5]))[:1500])
        if untimed:
            untimed_label, sources = " + ".join(n for n, _ in sources if (n, _) not in beside)[:90], beside
            if box_files:
                untimed["equipes"] = None  # la feuille de totaux de l'utilisateur donne déjà les buts
            box_files += [(untimed_label, untimed["joueuses"])] if untimed["joueuses"] else []
    unknown = [n for n in swap_names if n not in {name for name, _ in sources}]
    if unknown:
        raise HTTPException(400, detail="Inversion A / B demandée pour un fichier absent de l'import : "
                                        + ", ".join(unknown)[:300])
    # P2-516 : feuilles de totaux PAR JOUEUSE d'une seule période DÉCLARÉE : additionnées seulement si P1–P4 sont
    # toutes là (colonne par colonne, joueuse par joueuse), puis lues comme une feuille du match complet.
    box_period_files: set[str] = set()
    box_period_errors: list[str] = []
    box_period_unread: list[str] = []
    # P2-804 : feuilles par joueuse d'un CLASSEUR nommées par leur seule période (« Q1 »…« Q4 », lecture stricte comme
    # les feuilles d'actions, P2-51) : leur période ne peut pas être déclarée au formulaire (une déclaration par
    # fichier). Lue dans le nom seulement si les feuilles du classeur couvrent P1–P4 sans doublon ; sinon rien ne
    # change (feuilles réunies comme avant, écarts dits).
    from analytics.app_bridge import period_from_name, team_and_period_in_name
    box_sheet_periods: dict[str, int] = {}
    by_book: dict[str, dict] = {}
    for n, _ in box_files:
        if " › " not in n or n.split(" › ")[0] in declared_periods:
            continue
        side, quarter = team_and_period_in_name(n, aliases)  # P0-953 : « Granville Q1 » : un onglet par équipe ET par quart
        quarter = period_from_name(n) or (quarter if side else None)
        if quarter:
            by_book.setdefault(n.split(" › ")[0], {}).setdefault(side, []).append((n, int(quarter)))
    # P1-1001 : fichiers SÉPARÉS par joueuse nommés exactement « Q1 » … « Q4 » (comme les onglets P2-804 et les tableaux
    # d'équipes P0-944) : additionnés s'ils couvrent P1–P4 sans doublon et qu'aucune période n'est déclarée. Avant : réunis
    # comme UNE feuille du match (buts d'un seul quart par joueuse). « p1.csv » … ou « 1.csv » : période toujours à déclarer (P2-516).
    if not declared_periods:
        import re
        from analytics.app_bridge import _file_stem
        plain = [(n, int(m.group(1))) for n, _ in box_files if " › " not in n
                 for m in [re.fullmatch(r"q\s*([1-4])", _file_stem(n).strip(), re.I)] if m]
        if plain:
            by_book.setdefault("", {}).setdefault(None, []).extend(plain)
    for sides in by_book.values():
        found = [[p for _, p in items] for items in sides.values()]
        if all(len(f) == len(set(f)) and {1, 2, 3, 4} <= set(f) for f in found):
            for items in sides.values():
                box_sheet_periods.update(dict(items))

    def _box_period(n):
        return box_sheet_periods.get(n) or declared_periods.get(n.split(" › ")[0])
    # P2-805 : feuilles par joueuse qui ressemblent à des feuilles de PÉRIODE mais dont la période n'est pas lue (nom
    # ambigu « Joueuses P1 », ou Q1–Q3 sans Q4) : avant, réunies sans un mot comme LA feuille du match (écarts faux
    # avec le codage, sans dire pourquoi). Rien n'est additionné ni deviné : le point à vérifier dit comment faire.
    box_period_hints: list[str] = list(bundle_notes)
    # P1-1090 : feuilles par joueuse d'UNE période importées une par une (« Q1.csv » puis « Ajouter » « Q2.csv »…) : gardées telles quelles avec la
    # feuille enregistrée et additionnées dès que toutes les périodes sont là (même somme que l'import ensemble, P1-1001 / P0-944). Avant : jamais
    # additionnées, chaque quart ajouté refusé « valeurs différentes ». Rien n'est additionné tant qu'une période manque (jamais comptée zéro).
    box_pending_new = None  # état à enregistrer après la feuille (None : rien à garder)
    # P1-1579 : feuille par joueuse TIRÉE du journal à temps vidéo gardé non daté (P1-1467), puis vraie(s) feuille(s) importée(s) en
    # « Ajouter » : avant, réunies ligne à ligne avec elle (« déjà présente (feuille déjà importée) avec des valeurs différentes —
    # ligne ignorée ») : les totaux du journal gardés, ceux de la feuille officielle ignorés (score final faux). Elle est remplacée.
    journal_box = bool(box_files) and not untimed and mode == "ajouter" and _is_video_journal_box(db, match)
    if journal_box:
        box_period_hints += [
            "Feuille par joueuse tirée du journal à temps vidéo non daté remplacée par la feuille importée (le journal reste "
            "gardé : une fois daté au tableau, ses actions seront comparées à cette feuille)."]
    box_summed_goals = None  # P2-1562 : buts par période des feuilles par joueuse de période additionnées
    box_summed_kind = "Q"  # P3-1563 : « MT » pour des feuilles de mi-temps
    box_pending_handled = False  # la feuille enregistrée est remplacée ici (ne pas la réunir encore une fois en « Ajouter »)
    box_pending_skip: set[str] = set()
    # P1-1100 : aussi quand des actions sont importées en même temps (« actions.csv » + « Q1.csv », puis Q2… ajoutés) : avant, le 1er quart
    # n'était pas gardé et les suivants étaient refusés « valeurs différentes », alors que le point à vérifier promettait la somme.
    # P1-2330 : onglets d'UN classeur nommés par leur seule période, mais pas toutes (« stats.xlsx » avec « Q1 » et « Q2 ») : avant, réunis comme
    # une feuille du match (lignes de Q2 rejetées « valeurs différentes », score final de Q1 seul, « nommer chaque feuille Q1…Q4 » alors qu'elles
    # l'étaient). Traités comme des fichiers séparés « Q1.csv » + « Q2.csv » (P2-1105) : gardés, rien n'additionné tant qu'une période manque.
    one_book = bool(box_files) and all(" › " in n for n, _ in box_files) \
        and len({n.split(" › ")[0] for n, _ in box_files}) == 1
    # P1-2340 : onglets d'UN classeur nommés par équipe ET période, mais pas les quatre périodes (« Granville Q1 », « Lille Q1 »,
    # « Granville Q2 », « Lille Q2 ») : avant, réunis comme une feuille du match (totaux de Q1 seuls lus comme ceux du match, lignes de Q2
    # « déjà présente … valeurs différentes — ligne ignorée »), ou refusés sans colonne Equipe. Les deux onglets d'équipe d'une même période
    # sont réunis en UNE feuille de cette période (« stats.xlsx › Q1 »), puis traités comme les onglets « Q1 », « Q2 » (P1-2330) : gardés,
    # rien n'additionné tant qu'une période manque, additionnés quand Q3, Q4 sont ajoutés. Chaque période doit avoir ses deux équipes.
    if one_book and not untimed and not declared_periods and not box_sheet_periods:
        tab_book = box_files[0][0].split(" › ")[0]
        tab_items, tab_by_period = [], {}
        for n, t in box_files:
            try:
                side, quarter = team_and_period_in_name(n.split(" › ")[-1], aliases)
            except Exception:
                side, quarter = None, None
            if side not in ("A", "B") or not quarter or not str(quarter).isdecimal():
                tab_items = []
                break
            tab_items.append((n, int(quarter)))
            tab_by_period.setdefault(int(quarter), []).append((side, n, t))
        tab_teams = _team_period_tabs(tab_book, tab_items, aliases) if tab_items else None
        if tab_teams and set(tab_teams) == {"A", "B"} and tab_teams["A"] == tab_teams["B"] \
                and len(tab_teams["A"]) < 4 and all(len(v) == 2 for v in tab_by_period.values()):
            tab_names = {"A": equipe_a.strip() or default_a or "Équipe A", "B": equipe_b.strip() or default_b or "Équipe B"}
            merged, merge_ok = [], True
            for p, tabs in sorted(tab_by_period.items()):
                rows, errs = box_score.parse_files([(n, t) for _, n, t in tabs], aliases, names=tab_names, file_team=file_team,
                                                 timed=True)
                if errs or not rows or len({r.get("equipe") for r in rows}) != 2:
                    merge_ok = False
                    break
                merged.append((f"{tab_book} › Q{p}", box_score.to_csv(rows), [n.split(" › ")[-1] for _, n, _ in tabs]))
            if merge_ok:
                box_period_hints.append(
                    f"Onglets par équipe et par période du classeur « {Path(tab_book).name[:40]} » : les deux onglets d'équipe de chaque "
                    "période réunis en une feuille de cette période ("
                    + " ; ".join(f"{_period_list('Q', [int(nm.rsplit('Q', 1)[1])])} = " + " + ".join(f"« {s[:30]} »" for s in src)
                                 for nm, _, src in merged) + ").")
                box_files = [(nm, txt) for nm, txt, _ in merged]
    lone_keys ={n: _lone_period_key(n, aliases, sheet_ok=one_book) for n, _ in box_files} if box_files and not untimed \
        and not declared_periods and not box_sheet_periods else {}
    if lone_keys and all(lone_keys.values()) and len({k[0] for k in lone_keys.values()}) == 1 \
            and len(set(lone_keys.values())) == len(lone_keys):
        kind = next(iter(lone_keys.values()))[0]
        need = (1, 2) if kind == "MT" else (1, 2, 3, 4)
        current = {lone_keys[n][1]: (Path(n).name, t if isinstance(t, str) else str(t)) for n, t in box_files}
        existing = _box_score(db, match.id) if mode == "ajouter" and not journal_box else None
        pending = _box_period_sheets(db, match, existing.csv_text) if existing and existing.csv_text else None
        if pending and pending["kind"] == kind and not set(pending["sheets"]) & set(current):
            combined = {**pending["sheets"], **current}
            box_pending_handled = True
            box_pending_skip = {n for n, _ in box_files}
            if set(need) <= set(combined):
                period_boxes = [(nm, p, t) for p, (nm, t) in sorted(combined.items())]
                summer = box_score.sum_halves if kind == "MT" else box_score.sum_periods
                summed, box_period_errors, box_period_unread = summer(
                    period_boxes, aliases, names={"A": equipe_a.strip() or default_a or "Équipe A",
                                                  "B": equipe_b.strip() or default_b or "Équipe B"},
                    file_team=file_team, absent_is_zero=absent_zero)
                if summed is None:
                    raise HTTPException(400, detail=" · ".join(box_period_errors)[:1500])
                box_summed_goals = box_score.period_goal_totals(  # P2-1562 / P3-1563 (mi-temps)
                    period_boxes, aliases, names={"A": equipe_a.strip() or default_a or "Équipe A",
                                                  "B": equipe_b.strip() or default_b or "Équipe B"}, file_team=file_team) or None
                box_summed_kind = kind
                label = ("feuilles ajoutées une par une (" + ", ".join(nm for nm, _, _ in period_boxes) + ")")[:100]
                box_pending_skip.add(label)
                box_files = [(label, box_score.to_csv(summed))]
                box_period_hints.append(f"totaux du match = somme des feuilles par joueuse {_period_list(kind, combined)} "
                                        "ajoutées une par une (" + ", ".join(f"« {nm[:30]} »" for nm, _, _ in period_boxes) + ").")
            else:
                box_pending_new = {"kind": kind, "sheets": combined, "shown": _shown_period(pending)}
                missing = [p for p in need if p not in combined]
                first = combined[_shown_period(pending)][0]
                box_files = [("feuille déjà importée", existing.csv_text)]
                box_pending_skip.add("feuille déjà importée")
                box_period_hints.append(
                    f"Feuille(s) par joueuse " + ", ".join(f"« {nm[:30]} »" for nm, _ in current.values()) + " gardée(s) pour "
                    + _period_list(kind, current) + f" ; reçue(s) : {_period_list(kind, combined)}, manque(nt) : {_period_list(kind, missing)}. "
                    f"Rien n'est additionné tant qu'une période manque : la feuille enregistrée reste « {first[:30]} », affichée seule (ses totaux ne sont pas ceux du match entier), "
                    "jusqu'à ce que les feuilles manquantes soient ajoutées (« Ajouter ») ou que toutes soient importées ensemble en « Remplacer ».")
        elif not existing and 1 < len(current) < len(need):
            # P2-1105 : plusieurs périodes importées ensemble, mais pas toutes (« Q1.csv » + « Q2.csv ») : avant, réunies ligne à ligne (valeurs
            # du 2e quart « ignorées » en erreurs) avec « période(s) non lue(s), déclarer la période » alors qu'elles étaient lues et gardées.
            # Rien n'est additionné tant qu'une période manque (comme une par une) : la feuille de la 1re période est affichée, c'est dit.
            shown = min(current)
            box_pending_new = {"kind": kind, "sheets": current, "shown": shown}
            missing = [p for p in need if p not in current]
            box_pending_skip = {n for n, _ in box_files}
            box_files = [(n, t) for n, t in box_files if lone_keys[n][1] == shown]
            box_period_hints.append(
                "Feuilles par joueuse " + ", ".join(f"« {nm[:30]} »" for _, (nm, _) in sorted(current.items())) + f" gardées pour "
                f"{_period_list(kind, current)} ; manque(nt) : {_period_list(kind, missing)}. Rien n'est additionné tant qu'une période manque : "
                f"la feuille enregistrée est « {current[shown][0][:30]} », affichée seule (ses totaux ne sont pas ceux du match entier), jusqu'à ce que les feuilles manquantes "
                "soient ajoutées (« Ajouter ») ou que toutes soient importées ensemble en « Remplacer ».")
        elif existing and not pending and len(current) < len(need):
            # P2-1111 : feuille(s) d'une période (« Q2.csv », ou « Q1.csv » + « Q2.csv » + « Q3.csv ») AJOUTÉE(S) à une feuille du match ENTIER déjà
            # enregistrée : avant, réunies ligne à ligne avec elle (valeurs d'un quart « ignorées » en erreurs, joueuses absentes de la feuille
            # du match ajoutées avec les totaux d'un seul quart) et « période(s) non lue(s), déclarer la période » alors qu'elles étaient lues.
            # Rien n'est mélangé : la feuille enregistrée reste telle quelle, c'est dit.
            missing = [p for p in need if p not in current]
            box_pending_skip = {n for n, _ in box_files} | {"feuille déjà importée"}
            box_pending_handled = True
            box_files = [("feuille déjà importée", existing.csv_text)]
            box_period_hints.append(
                "Feuille(s) par joueuse " + ", ".join(f"« {nm[:30]} »" for _, (nm, _) in sorted(current.items())) + f" : période(s) "
                f"{_period_list(kind, current)} lue(s) dans leur nom ; manque(nt) : {_period_list(kind, missing)}. Non ajoutée(s) : une feuille du "
                "match ENTIER est déjà enregistrée, et des totaux de période ne s'additionnent pas à ceux du match (rien n'est mélangé, "
                "la feuille enregistrée reste inchangée). Pour des totaux par période : importer ensemble toutes les feuilles "
                "(Q1 à Q4, ou MT1 et MT2) en « Remplacer ».")
        elif not existing and len(current) < len(need):
            box_pending_new = {"kind": kind, "sheets": current, "shown": next(iter(current)) if len(current) == 1 else None}  # 1re feuille d'une période (« Remplacer », ou aucune feuille enregistrée)
    from analytics.app_bridge import period_hint_in_name
    hinted: dict[str, list] = {}
    team_tab_books: set[str] = set()
    team_tab_refusals: list[str] = []
    for n, _ in box_files:
        book = n.split(" › ")[0]
        if n in box_sheet_periods or book in declared_periods or n in box_pending_skip:
            continue
        p = period_from_name(n) or period_hint_in_name(n)
        if p:
            hinted.setdefault(book if " › " in n else "", []).append((n, int(p)))
    lone_halves = [n for n, _ in box_files if bundle.half_of(n)[0] and n not in bundle.half_pairs([m for m, _ in box_files])
                   and n.split(" › ")[0] not in declared_periods and n not in box_pending_skip]
    for book, items in list(hinted.items()) + [("", [(n, 0)]) for n in lone_halves if not any(n in dict(v) for v in hinted.values())]:
        if len(items) < 2:
            # P1-1083 : UNE feuille par joueuse nommée comme une période (« Q1.csv », « MT1.csv »), importée seule ou « Ajouter » à une feuille
            # déjà importée : enregistrée comme totaux du MATCH sans un mot (buts d'un seul quart par joueuse) ; les quarts ajoutés ensuite étaient
            # refusés « valeurs différentes » sans dire quoi faire. Rien n'est deviné ni additionné : le point à vérifier dit comment faire.
            n, p = items[0]
            what = f"la période P{p}" if p else "une seule mi-temps"
            # P2-2380 : feuille gardée comme feuille de période (en attente des autres) : le rapport ne la lit plus comme le match entier
            kept = bool(box_pending_new and any(nm == Path(n).name for nm, _ in box_pending_new["sheets"].values()))
            read_as = ("gardée comme feuille de cette période, affichée seule (ses totaux ne sont pas ceux du match entier)" if kept
                       else "lue comme les totaux du MATCH")
            box_period_hints.append(
                f"Feuille par joueuse « {n.split(' › ')[-1][:40]} » : nom de {what}, {read_as} (rien n'est deviné) — "
                "s'il s'agit de la feuille d'une période, importer ensemble toutes les feuilles du match (Q1 à Q4, ou MT1 et MT2) en « Remplacer », "
                "ou ajouter les autres une par une (« Ajouter ») : elles seront additionnées quand toutes les périodes seront là (P1-1090).")
            continue
        shown = ", ".join(f"« {n.split(' › ')[-1][:40]} »" for n, _ in items[:6])
        found = sorted({p for _, p in items})
        tab_teams = _team_period_tabs(book, items, aliases)
        if tab_teams:
            # P3-2331 : onglets d'un classeur nommés par équipe ET période, mais pas toutes (« Granville Q1 », « Lille Q1 », « Granville Q2 »,
            # « Lille Q2 ») : avant, « période(s) non lue(s) … nommer chaque feuille du classeur Q1…Q4 » et, par onglet, « colonne equipe absente …
            # nommer le fichier comme l'équipe », alors que chaque onglet porte l'équipe et la période. Rien n'est deviné ni additionné : c'est dit.
            names_ab = {"A": equipe_a.strip() or default_a or "Équipe A", "B": equipe_b.strip() or default_b or "Équipe B"}
            got = " ; ".join(f"{names_ab[t]} " + ", ".join(f"P{q}" for q in sorted(ps)) for t, ps in sorted(tab_teams.items()))
            miss = {t: [q for q in range(1, 5) if q not in tab_teams.get(t, set())] for t in ("A", "B")}
            if len({tuple(v) for v in miss.values()}) == 1:
                miss_txt = ", ".join(f"P{q}" for q in miss["A"])
            else:
                miss_txt = " ; ".join(f"{names_ab[t]} " + ", ".join(f"P{q}" for q in v) for t, v in miss.items() if v)
            team_tab_hint = (f"Onglets par équipe et par période du classeur « {Path(book).name[:40]} » lus : {got} ; manque(nt) : {miss_txt}. "
                             "Les quatre périodes de chaque équipe sont nécessaires pour additionner les totaux du match (rien n'est deviné) "
                             "— importer le classeur avec un onglet par équipe et par période, de Q1 à Q4.")
            team_tab_books.add(book)
            box_period_hints.append(team_tab_hint + " En attendant, onglets réunis comme une seule feuille du match (une même joueuse "
                                    "sur plusieurs onglets n'est pas additionnée).")
            team_tab_refusals.append(team_tab_hint + " Rien n'a été importé.")
            continue
        missing = [f"P{q}" for q in range(1, 5) if q not in found]
        how = ("nommer chaque feuille du classeur Q1, Q2, Q3, Q4" if book else
               "déclarer la période de chaque fichier au formulaire d'import")
        box_period_hints.append(
            f"Feuilles par joueuse {shown} : période(s) non lue(s), réunies comme une seule feuille du match (une même "
            "joueuse sur plusieurs feuilles n'est pas additionnée) — s'il s'agit de feuilles de période, " + how
            + " ; les quatre périodes sont nécessaires"
            + (f" ({', '.join(missing)} absente(s))" if missing else "") + ".")

    halves = bundle.half_pairs([n for n, _ in box_files]) if not declared_periods and not box_sheet_periods else {}
    if halves:  # P0-944 : « MT1 » + « MT2 » : avant, la 1re mi-temps était prise pour le match
        summed, box_period_errors, box_period_unread = box_score.sum_halves(
            [(n, halves[n], t) for n, t in box_files if n in halves], aliases,
            names={"A": equipe_a.strip() or default_a or "Équipe A", "B": equipe_b.strip() or default_b or "Équipe B"},
            file_team=file_team, absent_is_zero=absent_zero)
        if summed is None:
            raise HTTPException(400, detail=" · ".join(box_period_errors)[:1500])
        box_period_hints.append("totaux du match = somme des feuilles des deux mi-temps.")
        if len(halves) == len(box_files):  # P3-1563 : buts de chaque mi-temps gardés
            box_summed_goals = box_score.period_goal_totals(
                [(n, halves[n], t) for n, t in box_files], aliases,
                names={"A": equipe_a.strip() or default_a or "Équipe A", "B": equipe_b.strip() or default_b or "Équipe B"},
                file_team=file_team) or None
            box_summed_kind = "MT"
        box_files = [(("feuilles par mi-temps (" + ", ".join(sorted(halves)) + ")")[:100], box_score.to_csv(summed))] + [
            (n, t) for n, t in box_files if n not in halves]
    if (declared_periods or box_sheet_periods) and box_files:
        period_boxes = [(n, _box_period(n), t) for n, t in box_files if _box_period(n)]
        if period_boxes:
            summed, box_period_errors, box_period_unread = box_score.sum_periods(
                period_boxes, aliases, names={"A": equipe_a.strip() or default_a or "Équipe A",
                                              "B": equipe_b.strip() or default_b or "Équipe B"}, file_team=file_team,
                absent_is_zero=absent_zero)
            if summed is None:
                raise HTTPException(400, detail=" · ".join(box_period_errors)[:1500])
            box_period_files = {n.split(" › ")[0] for n, _, _ in period_boxes}
            if len(period_boxes) == len(box_files):  # P2-1562 : feuille du match = cette seule somme
                box_summed_goals = box_score.period_goal_totals(
                    period_boxes, aliases, names={"A": equipe_a.strip() or default_a or "Équipe A",
                                                  "B": equipe_b.strip() or default_b or "Équipe B"}, file_team=file_team) or None
            label = "feuilles par période (" + ", ".join(sorted({n for n, _, _ in period_boxes})) + ")"
            box_files = [(label[:100], box_score.to_csv(summed))] + [
                (n, t) for n, t in box_files if not _box_period(n)]
    # P2-507 : tableau de totaux PAR ÉQUIPE importé seul (aucune action codée, aucun fichier d'actions) : enregistré à
    # part (score, périodes, indicateurs par équipe), jamais converti en actions. Avec un codage : contrôle du score.
    team_sheet = team_sheet_label = None
    team_pending_new, team_pending_handled = None, False  # P1-1091
    if sources and not (coding and coding.event_count):
        # P2-511 : plusieurs tableaux d'équipes d'un même match (ou « Ajouter » à un tableau déjà importé) : réunis
        # indicateur par indicateur, valeurs différentes non lues ; scores différents : refus expliqué.
        read = [(name, _read_team_sheet_source(raw, aliases)) for name, raw in sources]
        if all(sheet is not None for _, sheet in read):
            label = " + ".join(name for name, _ in read)
            sheet_periods = declared_periods or bundle.quarters_by_name([n for n, _ in read])  # P0-944
            # P1-1091 : tableaux d'équipes d'UN quart (ou d'une mi-temps) ajoutés un par un (« Q1.csv » puis « Ajouter » « Q2.csv »…) : avant,
            # chacun refusé « scores différents ». Gardés et additionnés dès que toutes les périodes sont là (même somme que l'import ensemble) ;
            # rien n'est additionné tant qu'une période manque (le tableau enregistré reste le premier, lu comme le match, et c'est dit).
            q_keys = {n: _lone_period_key(n, aliases) for n, _ in read} if not declared_periods else {}
            q_alone = bool(q_keys) and all(q_keys.values()) and len({k[0] for k in q_keys.values()}) == 1 \
                and len(set(q_keys.values())) == len(q_keys)
            if q_alone:
                from analytics.app_bridge import _decode
                kind = next(iter(q_keys.values()))[0]
                need = (1, 2) if kind == "MT" else (1, 2, 3, 4)
                raws = dict(sources)
                current = {q_keys[n][1]: (Path(n).name, sh, _decode(raws[n]) if isinstance(raws.get(n), (bytes, bytearray)) else str(raws.get(n) or ""))
                           for n, sh in read}
                saved_sheet = _saved_team_sheet(db, match, mode)
                pending = _team_period_sheets(db, match) if saved_sheet else None
                if pending and pending["kind"] == kind and not set(pending["sheets"]) & set(current):
                    combined = {**pending["sheets"], **current}
                    team_pending_handled = True
                    sheet_periods = {}
                    names_in = ", ".join(nm for _, (nm, _, _) in sorted(combined.items()))
                    if set(need) <= set(combined):
                        if kind == "MT":
                            joined = f"1re mi-temps\n{combined[1][2].strip()}\n2e mi-temps\n{combined[2][2].strip()}\n"
                            summed = team_sheet_mod.read_team_sheet(joined, aliases)
                            why = None if summed is not None else (team_sheet_mod.merge([(nm, sh) for nm, sh, _ in combined.values()])[1]
                                                                   or "tableaux des deux mi-temps illisibles ensemble")
                        else:
                            summed, why = team_sheet_mod.sum_periods([(nm, p, sh) for p, (nm, sh, _) in sorted(combined.items())])
                        if summed is None:
                            raise HTTPException(400, detail=why[:1500])
                        read = [(f"tableaux ajoutés un par un ({names_in})", summed)]
                        label = read[0][0][:200]
                    else:
                        team_pending_new = {"kind": kind, "sheets": combined, "shown": _shown_period(pending)}
                        missing = [p for p in need if p not in combined]
                        first = combined[_shown_period(pending)][0]
                        notes = [v for v in saved_sheet.get("verifier") or [] if "P1-1091" not in v and "tableau d'un seul quart" not in v
                                 and "tableau d'une seule mi-temps" not in v]
                        saved_sheet["verifier"] = [
                            f"tableaux d'équipes d'une partie du match seulement (P1-1091) — reçu(s) : {_period_list(kind, combined)} ; manque(nt) : "
                            f"{_period_list(kind, missing)}. Le tableau affiché est « {first[:40]} », lu comme le match entier, jusqu'à ce que les "
                            "tableaux manquants soient ajoutés (« Ajouter ») : ils seront alors additionnés."] + notes
                        read = [("tableau déjà importé", saved_sheet)]
                        label = f"tableau déjà importé ({first[:60]})"
                elif not saved_sheet and len(current) == 1:
                    team_pending_new = {"kind": kind, "sheets": current, "shown": next(iter(current))}
            if sheet_periods:
                # P2-513 : tableaux d'équipes PAR PÉRIODE déclarée : additionnés seulement si P1–P4 sont toutes là.
                summed, why = team_sheet_mod.sum_periods([(n, sheet_periods[n], s) for n, s in read
                                                          if n in sheet_periods])
                if summed is None:
                    if not declared_periods:  # quarts lus dans les noms, incomplets : scores différents = refus habituel (période à déclarer)
                        why = (team_sheet_mod.merge(read)[1] or why) + _lone_periods_hint([n for n, _ in read], aliases)  # P2-1110
                    raise HTTPException(400, detail=why[:1500])
                read = ([("tableaux par période", summed)]
                        + [(n, s) for n, s in read if n not in sheet_periods])
            if _saved_team_sheet(db, match, mode) and not team_pending_handled:
                read.insert(0, ("tableau déjà importé", _team_sheet(db, match)))
            if len(read) == 1:
                team_sheet = read[0][1]
                from analytics.app_bridge import period_from_name
                if not sheet_periods and not period_from_name(read[0][0]) and bundle.half_of(read[0][0])[0] and not team_sheet.get("periodes"):
                    # P1-1091 : « MT1.csv » importé seul : lu comme le match entier sans un mot (comme un quart seul, ci-dessous)
                    team_sheet.setdefault("verifier", []).insert(0, f"« {read[0][0][:60]} » : tableau d'une seule mi-temps, d'après son nom ? Lu comme "
                                                                    "le match entier — sinon importer les deux mi-temps ensemble (MT1 et MT2), "
                                                                    "ou ajouter l'autre (« Ajouter ») : additionnées quand les deux sont là")
                if not sheet_periods and period_from_name(read[0][0]) and not team_sheet.get("periodes"):
                    team_sheet.setdefault("verifier", []).insert(0, f"« {read[0][0][:60]} » : tableau d'un seul quart, d'après son nom ? Lu comme "
                                                                    "le match entier — sinon importer les quatre quarts ensemble (Q1 à Q4), "
                                                                    "ou ajouter les autres un par un (« Ajouter ») : additionnés quand les quatre sont là")
            else:
                team_sheet, why = team_sheet_mod.merge(read)
                if team_sheet is None:
                    if read and read[0][0] == "tableau déjà importé" and not team_pending_handled:  # P2-1112
                        why += _lone_periods_hint([n for n, _ in read[1:]], aliases, saved_full=True)
                    raise HTTPException(400, detail=why[:1500])
            team_sheet_label, sources = label, []
    if untimed:
        if team_sheet is not None and untimed["equipes"]:
            joined, why = team_sheet_mod.merge([(team_sheet_label, team_sheet), (untimed_label, untimed["equipes"])])
            if joined is None:  # scores différents : le tableau écrit par l'utilisateur est gardé, l'écart est dit
                box_period_hints.append(f"score du tableau {team_sheet_label} ({team_sheet_mod.score(team_sheet)}) différent des buts du journal "
                                        f"{untimed_label} ({team_sheet_mod.score(untimed['equipes'])}) : tableau gardé, à vérifier.")
            team_sheet = joined or team_sheet
        elif team_sheet is None:
            team_sheet, team_sheet_label = untimed["equipes"], untimed_label
        box_period_errors += untimed["erreurs"]
        box_period_hints += [f"{untimed_label} : {n}." for n in untimed["notes"]]
        if team_sheet is None and not box_files:
            raise HTTPException(400, detail=("Journal sans temps, actions d'une seule équipe et sans joueuse : rien à compter. Ajouter une "
                                             "colonne « bonnet » ou « chrono ».")[:1500])
        if not box_files:  # aucune joueuse nommée : tout est dit avec le tableau d'équipes
            team_sheet["verifier"] = untimed["notes"] + untimed["erreurs"][:5] + untimed["colonnes"]
    # P2-798 : tableau d'équipes d'une période DÉCLARÉE importé AVEC des actions : pris en charge plus bas (somme
    # P1–P4), plus refusé (avant : 400 « seulement sans actions codées », alors que le refus des tableaux aux scores
    # différents conseillait justement de déclarer la période de chaque fichier).
    side_declared = ({n for n, raw in sources if n in declared_periods and _read_team_sheet_source(raw, aliases)
                      is not None} if team_sheet is None else set())
    leftover = ([n for n in declared_periods if n not in box_period_files and n not in side_declared]
                if team_sheet is None else [])
    if leftover:
        raise HTTPException(400, detail="Période déclarée par fichier : seulement pour des tableaux de totaux par "
                                        "équipe importés sans actions codées, ou des feuilles de totaux par joueuse ("
                                        + ", ".join(leftover)[:200]
                                        + "). Pour un fichier d'actions, la période vient de sa colonne « période ».")
    box_rows, box_errors, box_ignored, box_checks = [], [], [], []
    box_warnings: list[str] = []
    box_names = {"A": equipe_a.strip() or default_a or "Équipe A", "B": equipe_b.strip() or default_b or "Équipe B"}
    if box_files:
        existing_box = _box_score(db, match.id) if mode == "ajouter" and not box_pending_handled and not journal_box else None
        if existing_box and existing_box.csv_text:
            # P2-82 : « Ajouter » complète la feuille déjà importée (colonnes d'un autre fichier) au lieu de la remplacer ;
            # une valeur différente pour la même joueuse et la même colonne est refusée et listée.
            box_files = [("feuille déjà importée", existing_box.csv_text)] + box_files
        try:
            box_rows, box_errors = box_score.parse_files(box_files, aliases, ignored=box_ignored, total_checks=box_checks,
                                                         names=box_names, file_team=file_team, warnings=box_warnings)
            roster_sheet.name_rows(box_rows, roster_names)
            clashes = [e for e in box_errors if BOX_CLASH_MARKER in e]
            if not existing_box and not hinted and len(box_files) > 1 and len(clashes) >= 4 and 2 * len(clashes) >= len(box_rows):
                # P2-948 : deux matchs (ou deux périodes) : garder la 1re feuille en ignorant l'autre donnerait un faux match
                raise HTTPException(400, detail=(f"Feuilles par joueuse contradictoires ({', '.join(n for n, _ in box_files)[:200]}) : {len(clashes)} joueuses y ont des valeurs "
                                                 "différentes — plusieurs matchs, ou une feuille par période ? Rien n'est additionné ni choisi : importer un match à la fois, "
                                                 "ou les quatre quarts / les deux mi-temps (noms Q1 à Q4, MT1 et MT2). " + " · ".join(clashes[:2]))[:1500])
            box_errors = box_period_errors + box_errors
            if untimed:
                box_ignored = untimed["colonnes"] + box_ignored
            box_warnings[:0] = box_period_hints  # P2-805
            if box_period_unread:
                box_warnings.insert(0, f"{len(box_period_unread)} joueuse(s) : colonnes non additionnées sur les "
                                       "périodes — " + " ; ".join(box_period_unread[:8])
                                    + (f" (+{len(box_period_unread) - 8})" if len(box_period_unread) > 8 else ""))
        except ValueError as exc:
            raise HTTPException(400, detail=str(exc))
        if not sources:
            if not box_rows:
                if team_tab_books:  # P3-2331 : pas « colonne equipe absente … nommer le fichier comme l'équipe » pour ces onglets
                    other = [h for h in box_period_hints if not h.startswith("Onglets par équipe et par période")]
                    errs = [e for e in box_errors if not (BOX_TEAM_MISSING_MARKER in e
                                                          and e.split(" › ")[0] in team_tab_books)]
                    raise HTTPException(400, detail=("Aucune ligne valide dans la feuille de totaux. " + " · ".join(
                        team_tab_refusals + other + errs[:5]))[:1500])
                raise HTTPException(400, detail=("Aucune ligne valide dans la feuille de totaux. " + " · ".join(
                    (box_period_hints if hinted else []) + box_errors[:5]))[:1500])  # P0-953 : une feuille par équipe et par quart : dire quoi faire
            date_notes = _file_date_notes(match, originals)  # P3-2481 : feuille de totaux importée seule
            _save_box_score(db, match, user, box_rows)
            _save_box_period_sheets(db, match, user, box_pending_new, box_score.to_csv(box_rows), box_summed_goals,
                                    box_summed_kind)  # P1-1090
            if team_sheet is not None:
                _save_team_sheet(db, match, user, team_sheet, team_sheet_label)
            if equipe_a.strip() or equipe_b.strip():
                if not coding:
                    coding = MatchStatCoding(match_id=match.id, owner_id=user.id, csv_text="", event_count=0,
                                             category=_default_category(match, None))
                    db.add(coding)
                coding.team_a = equipe_a.strip()[:80] or coding.team_a
                coding.team_b = equipe_b.strip()[:80] or coding.team_b
            _keep_video_journal(match, untimed, originals, box_rows, team_sheet_label if team_sheet is not None else "",
                                dict(equipe_a=equipe_a, equipe_b=equipe_b, categorie=categorie, notre_equipe=notre_equipe,
                                     equipe_fichiers=equipe_fichiers, colonne_temps=colonne_temps,
                                     equipes_fichiers=_as_list(equipes_fichiers), sigles_fichiers=_as_list(sigles_fichiers)),
                                replace=mode != "ajouter")
            db.commit()
            request.session["stats_import"] = _remember_import(match, coding, {**archive_info, **kept_info, "files": len(uploads), "kept": 0, "duplicates": 0,
                                               "box_players": len(box_rows), "error_count": len(box_errors),
                                               "errors": [e[:160] for e in box_errors[:20]], "conflict_count": 0, "conflicts": [],
                                               "ignored_columns": [_clip(c, 400) for c in box_ignored[:10]],
                                               "box_checks": [_clip(c, 400) for c in box_checks[:6]],
                                       "box_warnings": [_clip(c, 500) for c in box_warnings[:4] + date_notes]},
                                               carry_from_revision=int(getattr(coding, "revision", 0) or 0) if coding else 0)
            if "application/json" in (request.headers.get("accept") or ""):
                return {"ok": True, "evenements": 0, "feuille_joueuses": len(box_rows), "erreurs": box_errors[:50],
                        "colonnes_non_lues": box_ignored[:10], "ecarts_ligne_total": box_checks[:6],
                        "points_a_verifier_feuille": box_warnings[:4] + date_notes, **archive_info}
            return RedirectResponse(f"/matches/{match.id}/statistiques?import=1", status_code=303)
    if team_sheet is not None and not box_files:
        team_sheet["non_lus"] = bundle_notes + list(team_sheet.get("non_lus") or [])
        if mode == "ajouter" and _is_video_journal_team_sheet(db, match):  # P1-1579
            team_sheet["non_lus"].insert(0, "tableau d'équipes tiré du journal à temps vidéo non daté remplacé par le tableau importé (le "
                                            "journal reste gardé : une fois daté au tableau, ses actions seront comparées à ce tableau)")
        date_notes = _file_date_notes(match, originals)  # P3-2481 : tableau d'équipes importé seul
        _save_team_sheet(db, match, user, team_sheet, team_sheet_label)
        db.flush()
        _save_team_period_sheets(db, match, user, team_pending_new)  # P1-1091
        if equipe_a.strip() or equipe_b.strip():
            if not coding:
                coding = MatchStatCoding(match_id=match.id, owner_id=user.id, csv_text="", event_count=0,
                                         category=_default_category(match, None))
                db.add(coding)
            coding.team_a = equipe_a.strip()[:80] or coding.team_a
            coding.team_b = equipe_b.strip()[:80] or coding.team_b
        _keep_video_journal(match, untimed, originals, [], team_sheet_label,
                            dict(equipe_a=equipe_a, equipe_b=equipe_b, categorie=categorie, notre_equipe=notre_equipe,
                                 equipe_fichiers=equipe_fichiers, colonne_temps=colonne_temps,
                                 equipes_fichiers=_as_list(equipes_fichiers), sigles_fichiers=_as_list(sigles_fichiers)),
                            replace=mode != "ajouter")
        db.commit()
        request.session["stats_import"] = _remember_import(match, coding, {**archive_info, **kept_info, "files": len(uploads), "kept": 0, "duplicates": 0, "box_players": 0,
                                           "team_sheet": f"{team_sheet_label} : tableau de totaux par équipe importé "
                                                         f"(score {team_sheet_mod.score(team_sheet)})"[:300],
                                           "error_count": 0, "errors": [], "conflict_count": 0, "conflicts": [],
                                           "ignored_columns": [],
                                           "team_sheet_checks": [c[:400] for c in team_sheet_mod.named_notes((team_sheet.get("verifier") or [])[:6], box_names)]  # P3-2414
                                           + [c[:400] for c in (team_sheet.get("non_lus") or [])[:4]]
                                           + [c[:400] for c in date_notes]},
                                           carry_from_revision=int(getattr(coding, "revision", 0) or 0) if coding else 0)
        if "application/json" in (request.headers.get("accept") or ""):
            return {"ok": True, "evenements": 0, "feuille_joueuses": 0,
                    "tableau_equipes": {"A": team_sheet["A"], "B": team_sheet["B"],
                                        "periodes": team_sheet.get("periodes") or {}},
                    # P3-2420 : écrits avec les noms d'équipe, comme l'avis d'import (P3-2414), plus « équipe A / B »
                    "points_a_verifier_tableau": team_sheet_mod.named_notes(team_sheet.get("verifier") or [], box_names),
                    "non_lus": (team_sheet.get("non_lus") or []) + date_notes, **archive_info}
        return RedirectResponse(f"/matches/{match.id}/statistiques?import=1", status_code=303)
    # P2-794 : tableau de totaux PAR ÉQUIPE importé AVEC un fichier d'actions (ou ajouté à un codage) : avant, il ne
    # servait qu'au contrôle du score puis disparaissait sans un mot (score égal : rien dit), alors qu'importé AVANT les
    # actions il restait enregistré et affiché — le rapport dépendait de l'ordre d'import. Il est maintenant enregistré
    # (tel qu'importé, jamais converti en actions) et toujours contrôlé contre le codage par ``merge_csv_files``.
    side_sheets = []
    for name, raw in sources:
        sheet = _read_team_sheet_source(raw, aliases)
        if sheet is not None:
            side_sheets.append((name, sheet))
        else:
            side_sheets += _workbook_team_sheets(name, raw, aliases)  # P2-799
    side_sheet = side_sheet_label = side_sheet_why = None
    side_pending_new, side_compare_periods = False, {}  # P1-1101 (False : tableaux d'une période gardés laissés tels quels)
    side_periods = {n: declared_periods[n] for n, _ in side_sheets if n in declared_periods}
    from analytics.app_bridge import period_from_name
    for n, _ in side_sheets:
        # P2-801 : feuille d'équipes d'un CLASSEUR (« match.xlsx › Q2 ») : sa période ne peut pas être déclarée au
        # formulaire (une déclaration par fichier) ; elle est lue dans le nom de la feuille seulement s'il est sans
        # ambiguïté (« Q2 », « P3 », « 3e période » : même lecture stricte que les feuilles d'actions, P2-51).
        if " › " in n and n not in side_periods and period_from_name(n):
            side_periods[n] = int(period_from_name(n))
    if side_sheets:
        side_sheet_label = " + ".join(n for n, _ in side_sheets)
        read = list(side_sheets)
        if side_periods:
            # P2-798 : tableaux d'équipes PAR PÉRIODE déclarée, à côté des actions : additionnés seulement si P1–P4
            # sont toutes là (même règle que sans actions) ; sinon non enregistrés, dit (les actions restent importées).
            summed, why = team_sheet_mod.sum_periods([(n, side_periods[n], s) for n, s in side_sheets
                                                      if n in side_periods])
            read = ([("tableaux par période", summed)] if summed is not None else []) + [
                (n, s) for n, s in side_sheets if n not in side_periods]
            if summed is None:
                side_sheet_why, read = why, []
        # P1-1101 : tableaux d'équipes nommés par leur seule période (« Q1.csv », « MT2.csv ») importés AVEC des actions, ou ajoutés un par un
        # à un codage : avant, « Q1.csv » était enregistré comme le match entier sans un mot et comparé à TOUT le codage (faux « écart ») ;
        # « Q2.csv » ajouté ensuite était refusé « scores différents ». Même règle que sans actions (P1-1091) : gardés, additionnés quand
        # toutes les périodes sont là, et un quart est comparé aux seuls buts codés de son quart.
        side_keys = {n: _lone_period_key(n, aliases) for n, _ in side_sheets} if not side_periods else {}
        side_handled = False
        if side_keys and all(side_keys.values()) and len({k[0] for k in side_keys.values()}) == 1 \
                and len(set(side_keys.values())) == len(side_keys):
            from analytics.app_bridge import _decode
            kind = next(iter(side_keys.values()))[0]
            need = (1, 2) if kind == "MT" else (1, 2, 3, 4)
            raws = dict(sources)
            current = {side_keys[n][1]: (Path(n).name, sh, _decode(raws[n]) if isinstance(raws.get(n), (bytes, bytearray)) else str(raws.get(n) or ""))
                       for n, sh in side_sheets}
            side_compare_periods = {n: (side_keys[n][1] if kind == "Q" else ((1, 2) if side_keys[n][1] == 1 else (3, 4)))
                                    for n, _ in side_sheets}  # P1-1102 : une mi-temps comparée à ses deux quarts
            saved_sheet = _saved_team_sheet(db, match, mode)
            pending = _team_period_sheets(db, match) if saved_sheet else None
            combined = None
            if pending and pending["kind"] == kind and not set(pending["sheets"]) & set(current):
                combined = {**pending["sheets"], **current}
            elif not saved_sheet:
                combined = dict(current)
            if combined is not None:
                names_in = ", ".join(nm for _, (nm, _, _) in sorted(combined.items()))
                if set(need) <= set(combined):
                    if kind == "MT":
                        joined = f"1re mi-temps\n{combined[1][2].strip()}\n2e mi-temps\n{combined[2][2].strip()}\n"
                        summed = team_sheet_mod.read_team_sheet(joined, aliases)
                        why = None if summed is not None else "tableaux des deux mi-temps illisibles ensemble"
                    else:
                        summed, why = team_sheet_mod.sum_periods([(nm, p, sh) for p, (nm, sh, _) in sorted(combined.items())])
                    if summed is not None:
                        side_sheet, side_sheet_label, side_handled = summed, f"tableaux additionnés ({names_in})"[:200], True
                        side_pending_new = None
                    else:
                        side_sheet_why, side_handled = why, True
                elif pending:
                    missing = [p for p in need if p not in combined]
                    first = combined[_shown_period(pending)][0]
                    notes = [v for v in saved_sheet.get("verifier") or [] if "P1-1091" not in v and "tableau d'un seul quart" not in v
                             and "tableau d'une seule mi-temps" not in v]
                    saved_sheet["verifier"] = [
                        f"tableaux d'équipes d'une partie du match seulement (P1-1091) — reçu(s) : {_period_list(kind, combined)} ; manque(nt) : "
                        f"{_period_list(kind, missing)}. Le tableau affiché est « {first[:40]} », lu comme le match entier, jusqu'à ce que les "
                        "tableaux manquants soient ajoutés (« Ajouter ») : ils seront alors additionnés."] + notes
                    side_sheet, side_sheet_label, side_handled = saved_sheet, f"tableau déjà importé ({first[:60]})", True
                    side_pending_new = {"kind": kind, "sheets": combined, "shown": _shown_period(pending)}
                elif len(current) == 1:
                    (nm, sh, _), = current.values()
                    what = ("tableau d'un seul quart, d'après son nom ? Lu comme le match entier — sinon importer les quatre quarts ensemble "
                            "(Q1 à Q4), ou ajouter les autres un par un (« Ajouter ») : additionnés quand les quatre sont là") if kind == "Q" else (
                           "tableau d'une seule mi-temps, d'après son nom ? Lu comme le match entier — sinon importer les deux mi-temps ensemble "
                           "(MT1 et MT2), ou ajouter l'autre (« Ajouter ») : additionnées quand les deux sont là")
                    sh = dict(sh)
                    sh["verifier"] = [f"« {nm[:60]} » : {what}"] + list(sh.get("verifier") or [])
                    side_sheet, side_handled = sh, True
                    side_pending_new = {"kind": kind, "sheets": current, "shown": next(iter(current))}
        if _saved_team_sheet(db, match, mode) and not side_handled:
            read.insert(0, ("tableau déjà importé", _team_sheet(db, match)))
        if side_handled:
            pass
        elif len(read) == 1:
            side_sheet = read[0][1]
        elif read:
            side_sheet, side_sheet_why = team_sheet_mod.merge(read)
            if side_sheet is None and side_sheet_why and not side_periods:
                side_sheet_why += _lone_periods_hint([n for n, _ in side_sheets], aliases,  # P2-1110 / P2-1112
                                                     saved_full=bool(read and read[0][0] == "tableau déjà importé"))
    prior_forms = None
    if mode == "ajouter" and coding and coding.csv_text:
        sources.insert(0, ("codage existant", coding.csv_text))
        prior_forms = _sheet_forms(db, match, coding.revision)  # P2-1072
        if prior_forms:
            prior_forms["label"] = "codage existant"
    forms_out: dict = {}
    conflicts: list[str] = [] if box_files else list(bundle_notes)
    conflicts += _file_date_notes(match, originals)  # P3-2471
    from analytics.app_bridge import BOARD_READER, REJECTED_ROWS, rejected_row_for, PENDING_PART_INSTANTS
    raw_rows: dict = {}
    _sink = REJECTED_ROWS.set(raw_rows)  # P2-689 : champs bruts des lignes rejetées (pré-remplir le codage)
    pending_instants: list = []
    _pending_sink = PENDING_PART_INSTANTS.set(pending_instants)  # P2-1400
    board_reader = _board_reader(db, match)
    _reader_sink = BOARD_READER.set(board_reader)  # P1-1462 : tableau relu sur la vidéo aux instants sans lecture
    try:
        period_s, overtime_s = _period_settings(db, match.id)
        text, parsed, errors, duplicates = merge_csv_files(sources, conflicts=conflicts, aliases=aliases,
                                                           part_offsets=_part_offsets(match, db),
                                                           part_count=_part_count(match, db),
                                                           part_spans=_part_spans(match, db),
                                                           youtube_links=not match.video_path and len(_youtube_parts(db, match.id)) > 1,
                                                           period_s=period_s, overtime_s=overtime_s,
                                                           scoreboard=_scoreboard_readings(db, match),
                                                           video_duration_s=_video_duration(match, db),
                                                           file_team=file_team, time_column=time_column,
                                                           swapped_files=swap_names, sheet_periods={**side_compare_periods, **side_periods},
                                                           known_names=roster_names,
                                                           prior_forms=prior_forms, forms_out=forms_out)
    except ValueError as exc:
        raise HTTPException(400, detail=str(exc))
    finally:
        REJECTED_ROWS.reset(_sink)
        PENDING_PART_INSTANTS.reset(_pending_sink)
        BOARD_READER.reset(_reader_sink)
        if board_reader is not None:
            board_reader.close()
    if board_reader is not None and board_reader.skipped:
        conflicts.append(f"tableau relu sur la vidéo pour {board_reader.used} instants (relecture bornée par import) : "
                         f"{board_reader.skipped} {'ligne datée' if board_reader.skipped < 2 else 'lignes datées'} par le seul "
                         "temps vidéo non relue(s), restée(s) rejetée(s) ci-dessus — les importer à part (mode ajouter) ou les "
                         "coder à la main")
    errors = _assembling_parts_hint(db, match, errors)  # P2-1392
    if side_sheet is not None and not side_periods and len(side_sheets) >= 2:
        # P2-798 : plusieurs tableaux d'équipes NON déclarés au même score, réunis comme tableaux du match complet —
        # mais si leur SOMME est exactement le score codé (et pas leur score commun), ce sont très probablement des
        # tableaux de période (ex. 1 – 0 à chaque période, 4 – 0 codé) : rien n'est enregistré ni additionné, la
        # question est posée (déclarer la période de chaque fichier).
        total = _period_sheets_summing_to_coded(side_sheets, side_sheet, parsed)
        if total:
            side_sheet = None
            side_sheet_why = (f"{len(side_sheets)} tableaux au même score {team_sheet_mod.score(side_sheets[0][1])} "
                              f"dont la somme ({total['A']} – {total['B']}) est le score codé : tableaux par période ? "
                              "Rien n'est additionné ni choisi : déclarer la période de chaque fichier puis réimporter."
                              + _lone_periods_hint([n for n, _ in side_sheets], aliases))  # P2-1110
    from analytics.app_bridge import rejected_shots
    shots_rejected = rejected_shots(errors, raw_rows)  # P1-716
    from analytics.app_bridge import same_rejected_action
    recode, recode_seen, rejected_twice = [], {}, 0
    for err in errors:
        if any(m in err for m in NOT_AN_ACTION_MARKERS):
            continue  # P2-2462 : ligne de totaux / bloc d'en-tête répété : pas une action à recoder (« Coder à la main : PTotal »)
        fields = rejected_row_for(err, raw_rows)
        if fields and same_rejected_action(err, fields, recode_seen):
            rejected_twice += 1  # P3-2704 : dit à côté du nombre de lignes rejetées
            continue  # P2-2673 : même action rejetée dans deux sources (codage existant + fichier réimporté) : une fois
        if fields and len(recode) < 20:
            recode.append({"error": err[:260], **fields})
    errors = box_errors + errors
    if not parsed:
        raise HTTPException(400, detail=_no_valid_event_detail(bundle_notes, conflicts, errors))
    if box_rows:
        _save_box_score(db, match, user, box_rows)
        _save_box_period_sheets(db, match, user, box_pending_new, box_score.to_csv(box_rows), box_summed_goals,
                                box_summed_kind)  # P1-1100 : aussi avec des actions
    side_sheet_note = None
    if side_sheet is not None:
        _save_team_sheet(db, match, user, side_sheet, side_sheet_label)
        if side_pending_new is not False:
            db.flush()
            _save_team_period_sheets(db, match, user, side_pending_new)  # P1-1101
        side_sheet_note = (f"{side_sheet_label} : tableau de totaux par équipe enregistré tel quel (score "
                           f"{team_sheet_mod.score(side_sheet)}), comparé au codage en fin de rapport — les totaux du "
                           "rapport restent calculés à partir des actions")[:300]
    elif side_sheet_why:
        if any(" › " in n for n, _ in side_sheets):
            # P2-801 : feuilles d'un classeur : « déclarer la période de chaque fichier » est impossible pour elles.
            side_sheet_why += " Classeur : nommer chaque feuille d'équipes Q1, Q2, Q3, Q4 (période lue dans le nom)"
        side_sheet_note = (f"{side_sheet_label} : tableau de totaux par équipe non enregistré — {side_sheet_why}")[:900]
    # P2-734 : « Ajouter » garde les lignes rejetées de l'import précédent dans le rappel (codage inchangé depuis).
    carry_from = int(coding.revision or 0) if mode == "ajouter" and coding and coding.csv_text else None
    existing = int(coding.event_count or 0) if carry_from is not None else 0  # P2-735
    if not coding:
        coding = MatchStatCoding(match_id=match.id, owner_id=user.id)
        db.add(coding)
    coding.csv_text = text
    coding.event_count = len(parsed)
    if equipe_a.strip():
        coding.team_a = equipe_a.strip()[:80]
    if equipe_b.strip():
        coding.team_b = equipe_b.strip()[:80]
    coding.category = categorie if categorie in ("femmes", "hommes") else _default_category(match, coding)
    coding.revision = (coding.revision or 0) + 1
    coding.updated_at = datetime.now(timezone.utc)
    _save_sheet_forms(db, match, user, forms_out, coding.revision)  # P2-1072
    from services import pending_part_instants
    # P2-1400 : instants relatifs à une partie YouTube non calée, gardés pour être recalés quand sa durée sera relevée.
    pending_part_instants.store(db, match, user.id, [] if match.video_path else pending_instants,
                                replace=carry_from is None)
    # P1-1467 : actions importées : plus rien en attente. P1-1580 : sauf des actions datées AJOUTÉES (« Ajouter ») à côté du journal à
    # temps vidéo gardé : avant, il était oublié sans un mot (bouton « Dater » disparu, ses actions jamais datées).
    _keep_video_journal(match, None, [], [], "", {}, replace=mode != "ajouter")
    db.commit()
    # P1-53 : écarts entre la colonne « score » du fichier et les buts codés, affichés à part des recouvrements.
    score_checks = [_score_order_named(c, _names(match, coding)) for c in conflicts if c.startswith("colonne score")]
    # P2-103 : colonnes du fichier dont aucune statistique n'est tirée, listées à part (ni erreur ni recouvrement).
    ignored_columns = box_ignored + [c for c in conflicts if c.startswith(IGNORED_PREFIX)]
    # P1-225 : instants vidéo au-delà de la fin de la vidéo, retirés : listés à part (ce ne sont pas des recouvrements).
    video_checks = [c for c in conflicts if c.startswith("instant vidéo")]
    conflicts = [c for c in conflicts if not c.startswith("colonne score") and not c.startswith(IGNORED_PREFIX)
                 and not c.startswith("instant vidéo")]
    # P2-2702 : écart du tableau d'équipes importé avec le codage fait exactement des buts rejetés (cet import ou le précédent)
    conflicts = _team_sheet_conflicts_rejected(conflicts, recode, _previous_recode(match, carry_from))
    conflicts = _team_sheet_conflicts_unfilmed_end(db, match, conflicts)  # P3-2740
    refilmed = _refilmed_counts(conflicts)  # P3-1631 : avant les noms d'équipes (codes A / B)
    conflicts = _overlap_team_names(conflicts, _names(match, coding))  # P3-1170
    request.session["stats_import"] = _remember_import(match, coding, {**archive_info, **kept_info, "files": len(uploads), "kept": len(parsed), "duplicates": duplicates,
                                       "box_players": len(box_rows),
                                       "error_count": len(errors), "errors": [_clip(e, 260) for e in group_rejections(errors)[:20]],
                                       "conflict_count": len(conflicts), "conflicts": [_clip(c, 900) for c in conflicts[:20]],
                                       "overlap_count": sum(OVERLAP_MARK in c for c in conflicts),
                                       "score_checks": [_clip(c, 220) for c in score_checks[:6]],
                                       "video_checks": [_clip(c, 260) for c in video_checks[:6]],
                                       "ignored_columns": [_clip(c, 400) for c in ignored_columns[:10]],
                                       "box_checks": [_clip(c, 400) for c in box_checks[:6]],
                                       "box_warnings": [_clip(c, 500) for c in box_warnings[:4]],
                                       "recode": recode, "rejected_shots": shots_rejected, "existing": existing,
                                       **({"rejected_twice": rejected_twice} if rejected_twice else {}),
                                       **({"refilmed": refilmed} if refilmed else {}),
                                       **({"team_sheet": side_sheet_note} if side_sheet_note else {})},
                                       carry_from_revision=carry_from)
    if "application/json" in (request.headers.get("accept") or ""):
        return {"ok": True, "evenements": len(parsed), "feuille_joueuses": len(box_rows), "doublons": duplicates,
                "erreurs": errors[:50],
                "conflits": conflicts[:50], "ecarts_score": score_checks[:6],
                "instants_video_retires": video_checks[:6], "colonnes_non_lues": ignored_columns[:10],
                "ecarts_ligne_total": box_checks[:6],
                "points_a_verifier_feuille": box_warnings[:4],
                "fichiers_inverses": swap_names,
                **({"tableau_equipes": {"A": side_sheet["A"], "B": side_sheet["B"],
                                        "periodes": side_sheet.get("periodes") or {}}} if side_sheet is not None else {}),
                **({"tableau_equipes_note": side_sheet_note} if side_sheet_note else {}),
                **archive_info,
                "revision": coding.revision}
    return RedirectResponse(f"/matches/{match.id}/statistiques?import=1", status_code=303)


@router.post("/stats/import/preview")
async def stats_import_preview(request: Request, files: list[UploadFile] = File(None), match_id: str = Form(""),
                               team_name: str = Form(""), opponent: str = Form(""), colonne_temps: str = Form(""),
                               notre_equipe: str = Form(""), periodes_fichiers: list[str] = Form([]),
                               equipes_fichiers: list[str] = Form([]), sigles_fichiers: list[str] = Form([]),
                               db: Session = Depends(get_db)):
    """P3-726 : pré-lecture des fichiers de stats choisis, AVANT l'envoi du formulaire d'import.

    Renvoie ``{"temps_a_preciser": [noms]}`` : fichiers que l'import refuserait faute de sens déclaré pour leur colonne
    « Temps » / « Time » (ou « Min » + « Sec »), pour que la page ouvre ce réglage. Rien n'est enregistré ni deviné ;
    fichiers hors format, trop gros ou trop nombreux : ignorés (l'import les refusera avec son propre message).

    P3-727 : ``"equipe_a_preciser"`` : fichiers refusés faute d'équipe déclarée (aucune colonne équipe). Seulement si les
    noms des deux équipes sont connus (``match_id`` d'un match de l'utilisateur, ou ``team_name`` + ``opponent`` du
    formulaire Nouvelle analyse) : un fichier nommé comme une équipe est accepté par l'import, jamais signalé à tort.

    P2-731 : ``"periode_a_preciser"`` : tableaux de totaux PAR ÉQUIPE aux scores différents, sans période déclarée
    (``periodes_fichiers``), que l'import refuserait (« déclarer la période de chaque fichier ») ; seulement quand l'import
    les lirait comme tableaux d'équipes (tous les fichiers en sont, match sans action codée).
    P2-732 : même clé pour des feuilles de totaux PAR JOUEUSE qui se contredisent d'un fichier à l'autre (lignes que
    l'import ignorerait : « valeurs différentes »)."""
    from analytics.app_bridge import import_questions, team_aliases
    uid = request.session.get("user_id")
    if not uid or not db.get(User, uid):
        raise HTTPException(status_code=401, detail="Connexion requise.")
    names = (team_name.strip(), opponent.strip())
    coded = False
    remembered = {}
    if match_id.strip():
        from security import sql_id_in_range  # P2-730 : identifiant hors plage = introuvable (P1-584), pas une 500
        mid = int(match_id) if match_id.strip().isdecimal() else None
        match = db.get(Match, mid) if mid is not None and sql_id_in_range(mid) else None
        if not match or match.owner_id != uid:
            raise HTTPException(status_code=404)
        coding = _coding(db, match.id)
        names = _names(match, coding)
        coded = bool(coding and coding.event_count)  # P2-731 : avec des actions codées, un tableau d'équipes = contrôle
        remembered = _remembered_acronyms(db, match.id)  # P2-1320
    try:  # P2-730 : « Notre équipe » déjà choisi : même traduction Home / Away que l'import
        venue = parse_venue(notre_equipe)
    except ValueError:
        venue = ""
    aliases = team_aliases(*names, venue) if all(names) or venue else None
    try:  # P2-1319 : sigles déjà déclarés : lus comme à l'import (déclaration invalide : l'import dira pourquoi)
        from analytics.app_bridge import parse_declared_acronyms, with_declared_acronyms
        from analytics.app_bridge import cleared_acronyms
        remembered = {k: v for k, v in remembered.items() if k not in cleared_acronyms(sigles_fichiers)}  # P2-1320
        aliases = (with_declared_acronyms(aliases, {**remembered, **parse_declared_acronyms(sigles_fichiers)})
                   if aliases else aliases)
    except ValueError:
        pass
    try:  # P3-729 : sens de la colonne « Temps » déjà choisi : même lecture que l'import
        time_column = normalize_time_column(colonne_temps)
    except ValueError:
        time_column = None
    sources = []
    chosen, archives = [f for f in (files or []) if f is not None and (f.filename or "")], {}
    try:  # P2-807 : mêmes noms que l'import (la page propose une période par fichier de l'archive)
        chosen, _, archives = await run_in_threadpool(stats_archive.expand, chosen, STATS_FILE_EXTENSIONS,
                                                      MAX_IMPORT_FILES, MAX_IMPORT_BYTES)
    except ValueError:  # l'import dira pourquoi ; les autres fichiers restent pré-lus
        chosen = [f for f in chosen if not stats_archive.is_archive(f.filename)]
    for upload in chosen[:MAX_IMPORT_FILES]:
        name = Path(upload.filename or "fichier.csv").name
        if Path(name).suffix.lower() not in STATS_FILE_EXTENSIONS:
            continue
        raw = await upload.read(MAX_IMPORT_BYTES + 1)
        await upload.close()
        if raw and len(raw) <= MAX_IMPORT_BYTES:
            sources.append((name, raw))
    from analytics.structured import flatten_unread
    from analytics import bundle
    sources = await run_in_threadpool(flatten_unread, sources, aliases)
    from analytics import roster_sheet
    sources = (await run_in_threadpool(roster_sheet.collect, sources, aliases))[0]  # P1-952
    sources = await run_in_threadpool(bundle.prepare, sources, aliases, None, time_column)
    found = (await run_in_threadpool(import_questions, sources, aliases, all(names), time_column, True) if sources
             else {"temps": [], "equipe": [], "domicile": [], "sigle": []})
    # P2-730 : « domicile_a_preciser » : colonne équipe « Home / Away » ou « Blanc / Bleu » sans réglage « Notre équipe ».
    periods = []
    if len(sources) >= 2:
        try:
            declared = team_sheet_mod.parse_declared_periods(
                periodes_fichiers if isinstance(periodes_fichiers, (list, tuple)) else [])
        except ValueError:
            declared = {}
        if not coded:
            periods = await run_in_threadpool(_team_sheets_needing_period, sources, aliases, declared)
        if not periods:  # P2-732 : feuilles de totaux par joueuse qui se contredisent (une par période ?)
            from analytics.app_bridge import box_sheets_needing_period
            periods = await run_in_threadpool(box_sheets_needing_period, sources, aliases, declared)
    try:  # P2-1220 : fichier dont l'équipe est déjà choisie dans sa liste : plus de question
        from analytics.app_bridge import FileTeams, parse_declared_teams, team_for
        said_teams = FileTeams(parse_declared_teams(equipes_fichiers))
    except ValueError:
        said_teams = FileTeams({})
    # P2-1221 : onglet « classeur.xlsx › Feuil1 » déclaré seul ou via son classeur : plus de question
    found["equipe"] = [n for n in found["equipe"] if team_for(said_teams, n) is None]
    return JSONResponse({"temps_a_preciser": found["temps"], "equipe_a_preciser": found["equipe"],
                         "domicile_a_preciser": found["domicile"], "periode_a_preciser": periods,
                         **({"sigle_a_preciser": found["sigle"]} if found.get("sigle") else {}),  # P2-1319 : seulement si demandé
                         # P2-1320 : choix gardés d'un import précédent du match (montrés pour pouvoir les changer)
                         **({"sigles_gardes": {k.upper(): v for k, v in sorted(remembered.items())}} if remembered else {}),
                         **({"fichiers_archives": archives} if archives else {})})


def _team_sheets_needing_period(sources, aliases, declared):
    """P2-731 : noms des tableaux de totaux par équipe SANS période déclarée que l'import refuserait (scores différents
    entre eux : tableaux de périodes ?). Même lecture que l'import (``_read_team_sheet_source`` + ``team_sheet.merge``) ;
    rien n'est choisi : seule la question est posée."""
    read = [(name, _read_team_sheet_source(raw, aliases)) for name, raw in sources]
    # P2-798 : tableaux d'équipes importés À CÔTÉ de fichiers d'actions : l'import les lit aussi (P2-794) et accepte
    # désormais leur période déclarée -> même question (avant : jamais posée, l'import disait seulement après coup
    # « non enregistré — déclarer la période de chaque fichier »).
    others = [(n, raw) for (n, raw), (_, s) in zip(sources, read) if s is None]
    read = [(n, s) for n, s in read if s is not None]
    undeclared = [(n, s) for n, s in read if n not in declared]
    if not undeclared:
        return []  # tout est déclaré : un refus éventuel (période manquante) est dit par l'import lui-même
    named = [(n, s) for n, s in read if n in declared]
    if named:  # comme l'import : tableaux déclarés additionnés (P1–P4 exigées), puis réunis avec les autres
        summed, _ = team_sheet_mod.sum_periods([(n, declared[n], s) for n, s in named])
        if summed is None:
            return [n for n, _ in undeclared]  # périodes incomplètes : les fichiers sans période en sont peut-être
        undeclared = [("tableaux par période", summed)] + undeclared
    if len(undeclared) < 2:
        return []
    merged = team_sheet_mod.merge(undeclared)[0]
    if merged is not None:
        # P2-803 : tableaux au MÊME score à côté de fichiers d'actions : même contrôle que l'import (leur somme est le
        # score codé -> tableaux de période probables), pour poser la question AVANT l'envoi.
        if named or not others:
            return []
        try:
            events = merge_csv_files(others, aliases=aliases)[1]
        except Exception:
            return []
        if not _period_sheets_summing_to_coded(undeclared, merged, events):
            return []
    return [n for n, _ in undeclared if n in dict(read)]


@router.post("/stats/import/new")
async def create_match_from_stats_files(
    request: Request,
    background_tasks: BackgroundTasks,
    files: list[UploadFile] = File(None),
    video_file: list[UploadFile] = File(None),
    team_id: int | None = Form(None),
    team_name: str = Form(""),
    category: str = Form(""),
    opponent: str = Form(""),
    competition: str = Form(""),
    match_date: str = Form(""),
    duree_periode: str = Form(""),
    longueur_terrain: str = Form(""),
    notre_equipe: str = Form(""),
    video_url: str = Form(""),
    extra_video_urls: str = Form(""),
    equipe_fichiers: str = Form(""),
    colonne_temps: str = Form(""),
    fichiers_inverses: list[str] = Form([]),
    periodes_fichiers: list[str] = Form([]),
    periodes_absentes_zero: str = Form(""),
    equipes_fichiers: list[str] = Form([]),
    sigles_fichiers: list[str] = Form([]),
    db: Session = Depends(get_db),
):
    """Nouvelle analyse depuis un ou plusieurs fichiers de stats (CSV/Excel), sans vidéo importée.

    P2-219 : ``video_url`` / ``extra_video_urls`` (même formulaire que l'analyse par lien) : le lien YouTube saisi à côté
    des fichiers était ignoré en silence (match créé sans vidéo, pas de lecteur ni de « ▶ » sur les actions codées). Il
    est enregistré sur le match (parties comprises) AVANT l'import, pour que la colonne « partie » soit lue.

    ``duree_periode`` (minutes, jeunes 7/6…) et ``longueur_terrain`` (20–30 m) facultatifs : enregistrés AVANT
    l'import pour que les chronos soient validés sur la bonne durée et les zones calculées sur le bon terrain.

    Crée le match puis importe les fichiers comme ``/matches/{id}/codage/import`` ; si l'import échoue
    (aucune ligne valide, format refusé), le match créé est supprimé pour ne pas laisser de dossier vide.
    """
    from premium_ingest_routes import _clean, _resolve_team, _user
    user = _user(request, db)
    if not opponent.strip():
        raise HTTPException(400, detail="Adversaire requis.")
    if not [f for f in (files or []) if f is not None and (f.filename or "")]:
        raise HTTPException(400, detail="Sélectionne au moins un fichier de statistiques (CSV, Excel, XML ou JSON, ou une archive .zip).")
    if [f for f in (video_file or []) if f is not None and (f.filename or "").strip()]:
        # P1-809 : vidéo(s) choisie(s) dans le même formulaire puis « Créer le match depuis les statistiques » : la vidéo
        # était envoyée en entier puis perdue sans un mot (match « sans vidéo »). Même chemin que « Importer et
        # analyser » : vidéo gardée et analysée, fichiers de stats importés dans le même match.
        from premium_ingest_routes import premium_create_match
        return await run_in_threadpool(
            premium_create_match, request=request, background_tasks=background_tasks, team_id=team_id,
            team_name=team_name, category=category, opponent=opponent, competition=competition, match_date=match_date,
            video_url="", video_file=video_file, files=files, duree_periode=duree_periode,
            longueur_terrain=longueur_terrain, notre_equipe=notre_equipe, equipe_fichiers=equipe_fichiers,
            colonne_temps=colonne_temps, fichiers_inverses=fichiers_inverses, periodes_fichiers=periodes_fichiers,
            periodes_absentes_zero=periodes_absentes_zero, equipes_fichiers=equipes_fichiers,
            sigles_fichiers=sigles_fichiers, db=db)
    from analytics.events import parse_period_length
    from analytics.pool import parse_pool_length
    try:   # réglages vérifiés avant de créer quoi que ce soit
        parse_period_length(duree_periode)
        parse_pool_length(longueur_terrain)
        parse_venue(notre_equipe)
        normalize_file_team(equipe_fichiers)
        from analytics.app_bridge import parse_declared_teams
        parse_declared_teams(equipes_fichiers)  # P2-1220
        from analytics.app_bridge import parse_declared_acronyms
        parse_declared_acronyms(sigles_fichiers)  # P2-1319
        normalize_time_column(colonne_temps)
        team_sheet_mod.parse_declared_periods(periodes_fichiers if isinstance(periodes_fichiers, (list, tuple)) else [])
        _parse_absent_zero(periodes_absentes_zero)
    except ValueError as exc:
        raise HTTPException(400, detail=str(exc))
    url, parts = "", []
    if (video_url or "").strip():
        from analysis_input_routes_v3 import _youtube_parts_from_form
        from services.video import is_http_url, normalize_video_url, youtube_embed
        url = normalize_video_url(video_url)
        if not url or not is_http_url(url):
            raise HTTPException(400, detail="Lien vidéo invalide (http/https attendu) : corrige-le ou vide le champ.")
        from services.video import youtube_listing_reason
        if youtube_listing_reason(url):  # sonde 597 : liste de lecture / chaîne / recherche, aucune vidéo à capturer
            raise HTTPException(400, detail=youtube_listing_reason(url))
        # P2-1401 : plusieurs liens dans le champ principal (« Q1 : lien ; Q2 : lien ») : comme /analysis/url/create
        # (P2-407 / P2-1397) — avant, seul le 1er était gardé, les autres parties perdues sans un mot et les lignes
        # « partie 2 » du fichier de stats rejetées (« partie 2 inconnue »), buts compris.
        from services.video import youtube_links
        main_text = "\n".join(line for line in (video_url or "").splitlines() if youtube_links(line))
        parts = _youtube_parts_from_form(url, extra_video_urls, main_text if len(youtube_links(video_url)) > 1 else "")
        # liste refusée -> 400, rien n'est créé
    elif (extra_video_urls or "").strip():
        raise HTTPException(400, detail="Autres liens YouTube sans lien principal : renseigne le lien de la partie 1.")
    team = _resolve_team(db, user, team_id, team_name, category)
    if url:
        match = Match(owner_id=user.id, team_id=team.id, opponent=_clean(opponent), competition=_clean(competition),
                      match_date=_clean(match_date, 32), video_source="youtube" if youtube_embed(url) else "url",
                      video_url=url, video_path="", status="source_link_saved")
    else:
        match = Match(owner_id=user.id, team_id=team.id, opponent=_clean(opponent), competition=_clean(competition),
                      match_date=_clean(match_date, 32), video_source="none", video_url="", video_path="",
                      status="created_no_video")
    db.add(match)
    db.commit()
    db.refresh(match)
    if parts:
        db.add(MatchYoutubeParts(match_id=match.id, owner_id=user.id, parts_json=youtube_parts.dumps(parts)))
        db.commit()
    settings = {k: v for k, v in (("duree_periode", duree_periode), ("longueur_terrain", longueur_terrain)) if v.strip()}
    if settings:
        _save_period_settings(db, match, user.id, settings)
        _save_pool_length(db, match, user.id, settings)
        db.commit()
    categorie = "hommes" if (getattr(team, "category", "") or "").strip().lower() == "men" else "femmes"
    try:
        return await coding_import(match.id, request, files=files, mode="remplacer", equipe_a="", equipe_b="",
                                   categorie=categorie, notre_equipe=notre_equipe,
                                   equipe_fichiers=equipe_fichiers, colonne_temps=colonne_temps,
                                   fichiers_inverses=fichiers_inverses, periodes_fichiers=periodes_fichiers,
                                   periodes_absentes_zero=periodes_absentes_zero, equipes_fichiers=equipes_fichiers,
                                   sigles_fichiers=sigles_fichiers, db=db)
    except HTTPException:
        db.rollback()
        for model in (MatchStatCoding, MatchBoxScore, MatchStatSettings, MatchPoolSettings, MatchYoutubeParts,
                      MatchTeamSheet, MatchStatSheetForms, MatchBoxPeriodSheets, MatchTeamPeriodSheets,
                      MatchDeclaredAcronyms, MatchPendingPartInstants):
            row = db.scalar(select(model).where(model.match_id == match.id))
            if row:
                db.delete(row)
        db.delete(db.get(Match, match.id))
        db.commit()
        raise
