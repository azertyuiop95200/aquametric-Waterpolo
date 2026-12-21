"""V7 browser-capture pipeline: no 85/88% UI freeze and adaptive quality control.

Key changes:
- final Vision/OCR consolidation runs after the HTTP finish response, so the UI
  keeps polling real progress instead of blocking on one long request;
- final rescanning is intentionally sparse because live frames/OCR already run
  during capture;
- browser playback is pre-buffered and can pause/resume together with the
  MediaRecorder when the embedded YouTube stream is buffering or persistently
  blurry, preserving source-time mapping and avoiding duplicated seconds;
- live JPEG frames are retained only during the analysis session as a fallback
  evidence source and deleted once the core report is ready.

P3-1 (passage 150) : le ``turbo_finish_capture`` de cette couche est retiré — jamais appelé, la route
/finish réellement servie est V16 -> ... -> V10 (finalisation autonome).
P3-1 (passages 151–152) : les couches V6 puis V5 sont fusionnées ici (code déplacé tel quel) ; V7 enveloppe
directement la base ``capture_turbo_routes``.
"""
from __future__ import annotations

from services.rating_labels import category_label  # P3-73
import io
import json
import logging
import math
import re
import shutil
import unicodedata
from html import escape as _escape
from pathlib import Path

import cv2
import numpy as np
from fastapi import Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.datastructures import UploadFile as StarletteUploadFile

from analysis_product_routes import TEMPLATES, _capture_session_dir, _owned_match, _source_start_second
from capture_turbo_routes import _read_state, _write_state
from capture_turbo_routes import (
    _MAX_PROGRESS_FRAME_BYTES,
    _pane,
    _progressive_frame_analysis,
)
from capture_turbo_routes import turbo_append_chunk as _append_chunk
from capture_turbo_routes import turbo_capture_status as _capture_status
from capture_turbo_routes import turbo_create_session as _create_session
from services.scoreboard_ocr import ocr_image, ocr_available
from db import get_db
from models import AnalysisJob
# Lues comme attributs ``v7.<nom>`` par V10 / V14 / V16 (et remplacées par les tests) : à garder ici tant que la
# chaîne n'est pas aplatie, même si V7 ne les appelle plus elle-même (P3-1, passage 150).
from services.browser_capture_media import normalize_browser_capture  # noqa: F401
from services.deep_analysis_sequences import materialize_deep_sequence_pack  # noqa: F401
from services.mosaic_match_analysis import run_mosaic_analysis  # noqa: F401
from services.rapid_match_analysis import run_rapid_analysis  # noqa: F401

log = logging.getLogger("aquametric.browser_capture.v7")


# --- Ex-couche V5 (P3-1, passage 152 : fusionnée ici, code déplacé tel quel) ---------------------------------------
# Pixels réels avant toute progression IA, bandeaux OCR (plusieurs matchs dans une vidéo), choix de plage.
# ``_v5_page`` / ``_v5_status`` / ``_v5_frame`` = anciennes routes V5, enveloppées plus bas (V6 puis V7).

def _number(value, default=0.0) -> float:
    try:
        return float(value if value not in (None, "") else default)
    except (TypeError, ValueError):
        return float(default)


def _fold(value: str) -> str:
    value = unicodedata.normalize("NFKD", value or "")
    value = "".join(ch for ch in value if not unicodedata.combining(ch)).lower()
    return re.sub(r"[^a-z0-9]+", " ", value).strip()


def _team_tokens(value: str) -> set[str]:
    stop = {"water", "polo", "club", "wp", "sc", "cn", "team", "feminin", "feminine", "masculin"}
    return {token for token in _fold(value).split() if len(token) >= 3 and token not in stop}


def _banner_signature(text: str) -> str:
    stop = {
        "period", "periode", "quarter", "match", "water", "polo", "live", "score",
        "plus", "videos", "video", "youtube", "samedi", "dimanche", "septembre",
    }
    words = [w for w in _fold(text).split() if len(w) >= 3 and not w.isdigit() and w not in stop]
    return " ".join(sorted(dict.fromkeys(words)))[:140]


def _source_second_for_pane(state: dict, wall_second: float, pane_index: int, segments: int) -> float:
    start = max(0.0, _number(state.get("source_start_second")))
    end = max(start, _number(state.get("source_duration_seconds")))
    rate = max(1.0, _number(state.get("playback_rate"), 1.0))
    if end <= start:
        return start + max(0.0, wall_second) * rate
    span = (end - start) / max(1, segments)
    return min(end, start + pane_index * span + max(0.0, wall_second) * rate)


def _observe_match_banners(root, image: np.ndarray, wall_second: float, match) -> dict:
    state = _read_state(root)
    if not state:
        return state
    last = _number(state.get("last_banner_ocr_wall_second"), -999.0)
    if wall_second - last < 15.0 or not ocr_available():
        return state
    segments = 4 if int(state.get("parallel_segments") or 1) >= 4 else (2 if int(state.get("parallel_segments") or 1) >= 2 else 1)
    team_a = _team_tokens(getattr(match.team, "name", ""))
    team_b = _team_tokens(getattr(match, "opponent", ""))
    candidates = list(state.get("match_candidates") or [])
    raw_samples = list(state.get("banner_text_samples") or [])

    for idx in range(segments):
        pane = _pane(image, idx, segments)
        if pane.size == 0:
            continue
        h = pane.shape[0]
        bands = [pane[: max(1, int(h * 0.30)), :], pane[max(0, int(h * 0.70)) :, :]]
        best = None
        for band in bands:
            text, confidence = ocr_image(band)
            clean = " ".join((text or "").split())
            if len(clean) < 4:
                continue
            if best is None or float(confidence) > best[0]:
                best = (float(confidence), clean)
        if not best or best[0] < 0.12:
            continue
        confidence, text = best
        second = round(_source_second_for_pane(state, wall_second, idx, segments), 2)
        folded = _fold(text)
        signature = _banner_signature(text)
        hit_a = bool(team_a and any(token in folded for token in team_a))
        hit_b = bool(team_b and any(token in folded for token in team_b))
        target = bool(hit_a and hit_b)
        raw_samples.append({"second": second, "pane": idx + 1, "text": text[:180], "confidence": round(confidence, 3), "target": target})
        if target:
            state["target_match_banner_seen"] = True
        if not signature or len(signature) < 5:
            continue
        existing = next((c for c in candidates if c.get("signature") == signature), None)
        if existing:
            existing["first_second"] = min(float(existing.get("first_second") or second), second)
            existing["last_second"] = max(float(existing.get("last_second") or second), second)
            existing["confidence"] = max(float(existing.get("confidence") or 0.0), confidence)
            existing["target"] = bool(existing.get("target") or target)
            if confidence >= float(existing.get("confidence") or 0.0):
                existing["label"] = text[:110]
        else:
            candidates.append({
                "signature": signature,
                "label": text[:110],
                "first_second": second,
                "last_second": second,
                "confidence": round(confidence, 3),
                "target": target,
            })

    # Keep only substantial, chronologically useful observations. This is a
    # prompt-to-choose mechanism, not an assertion that OCR identified official teams.
    candidates = sorted(candidates, key=lambda c: float(c.get("first_second") or 0.0))[:12]
    state["match_candidates"] = candidates
    state["banner_text_samples"] = raw_samples[-48:]
    state["last_banner_ocr_wall_second"] = round(float(wall_second), 2)
    state["multiple_match_candidates"] = len(candidates) >= 2
    _write_state(root, state)
    return state


def _finite_scope_second(raw, default: float) -> float:
    """P1-289 : instant de portée lu dans l'adresse (``scope_start`` / ``scope_end``).

    « inf », « 1e999 » ou « nan » donnaient ``requestedScopeStart=inf`` dans le script de la page (identifiant JS
    inconnu → tout le script de capture planté). Valeur non finie ou illisible = valeur par défaut.
    """
    try:
        value = float(raw or default)
    except (TypeError, ValueError):
        return float(default)
    if not math.isfinite(value):
        return float(default)
    return max(0.0, value)


_SCOPE_LABELS = {"auto": "automatique", "single": "un seul match dans la vidéo", "manual": "plage horaire précise", "multiple": "plusieurs matchs, plage à choisir"}  # P3-75


def _v5_page(match_id: int, request: Request, db: Session = Depends(get_db)):
    user, match = _owned_match(match_id, request, db)
    if not match.video_url:
        raise HTTPException(status_code=400, detail="Ce mode de capture demande un lien vidéo (YouTube ou http/https).")
    mode = (request.query_params.get("scope_mode") or "auto").strip().lower()
    if mode not in {"auto", "single", "manual", "multiple"}:
        # P1-290 : valeur de l'adresse recopiée telle quelle dans le HTML (« Portée: … ») et dans le script
        # (``json.dumps`` n'échappe pas ``</script>``) = injection de script par lien piégé. Liste fermée.
        mode = "auto"
    scope_start = _finite_scope_second(request.query_params.get("scope_start"), _source_start_second(match.video_url))
    scope_end = _finite_scope_second(request.query_params.get("scope_end"), 0.0)

    html = TEMPLATES.env.get_template("browser_capture_v4.html").render(
        request=request,
        user=user,
        app_name="AquaMetric",
        match=match,
        source_start_second=scope_start,
        scope_end_second=scope_end,
        scope_mode=mode,
    )
    scope_panel = f'''<div class="capture-permission" id="matchScopeState"><b>Match ciblé</b><div>{_escape(str(match.team.name or ''))} vs {_escape(str(match.opponent or ''))} · {_escape(category_label(getattr(match.team, 'category', '')) if getattr(match.team, 'category', '') else 'catégorie non précisée')}. Portée : {_SCOPE_LABELS[mode]}.</div><div style="margin-top:8px">Si la vidéo contient plusieurs rencontres, AquaMetric compare les bandeaux OCR et demande une plage avant de mélanger deux matchs.</div></div>'''
    html = html.replace(
        '<div class="capture-warning"><b>Rapport prioritaire :</b>',
        '<div class="capture-permission" id="videoProofState"><b>Vidéo réelle</b><div>En attente d’une image vidéo décodée côté serveur.</div></div>\n    ' + scope_panel + '\n    <div class="capture-warning"><b>Rapport prioritaire :</b>',
        1,
    )
    html = html.replace(
        "Vision/OCR démarre dès les premières images capturées.",
        "Analyse IA à 0 % tant qu’aucune image vidéo réelle n’a été décodée côté serveur.",
        1,
    )
    # Scope values are explicit JS state. A manual end caps the YouTube duration so
    # Turbo reads only the selected match instead of the rest of a multi-match video.
    html = html.replace(
        "let mode='turbo',playbackRate=2,parallelSegments=4,sourceStart=Math.max(0,Number(sourceStartInput.value||0)),sourceDuration=0;",
        f"let mode='turbo',playbackRate=2,parallelSegments=4,sourceStart=Math.max(0,Number(sourceStartInput.value||0)),sourceDuration=0;let requestedScopeMode={json.dumps(mode)},requestedScopeStart={scope_start:.3f},requestedScopeEnd={scope_end:.3f};",
        1,
    )
    html = html.replace(
        "if(d>sourceStart+30){sourceDuration=d;durationState.textContent=`durée détectée ${fmt(d)}`;",
        "if(d>sourceStart+30){sourceDuration=(requestedScopeEnd>sourceStart&&requestedScopeEnd<=d)?requestedScopeEnd:d;durationState.textContent=`durée détectée ${fmt(d)} · plage analysée ${fmt(sourceStart)} → ${fmt(sourceDuration)}`;",
        1,
    )
    html = html.replace(
        "f.append('parallel_segments',String(parallelSegments));const p=await jsonFetch('/matches/{{match.id}}/analysis/browser-capture/session'",
        "f.append('parallel_segments',String(parallelSegments));f.append('scope_mode',requestedScopeMode);f.append('analysis_scope_start_second',String(requestedScopeStart||sourceStart));f.append('analysis_scope_end_second',String(requestedScopeEnd||0));const p=await jsonFetch('/matches/{{match.id}}/analysis/browser-capture/session'",
        1,
    )
    html = html.replace(
        "f.append('parallel_segments',String(parallelSegments));return jsonFetch('/matches/{{match.id}}/analysis/browser-capture/finish'",
        "f.append('parallel_segments',String(parallelSegments));f.append('scope_mode',requestedScopeMode);f.append('analysis_scope_start_second',String(requestedScopeStart||sourceStart));f.append('analysis_scope_end_second',String(requestedScopeEnd||0));return jsonFetch('/matches/{{match.id}}/analysis/browser-capture/finish'",
        1,
    )
    html = html.replace(
        "function applyServerProgress(p){if(Number.isFinite(Number(p.analysis_percent)))",
        "function applyServerProgress(p){if(p.video_confirmed){const proof=document.getElementById('videoProofState');if(proof){proof.innerHTML='<b>Vidéo réelle reçue par l’IA ✓</b><div>Une image issue du flux capturé a été décodée côté serveur.</div>';proof.style.borderLeftColor='#4ade80'}}const scope=document.getElementById('matchScopeState');if(scope&&Array.isArray(p.match_candidates)&&p.match_candidates.length){const labels=p.match_candidates.slice(0,4).map(c=>`${fmt(c.first_second||0)} · ${c.label||'bandeau détecté'}`);scope.innerHTML='<b>Bandeaux / matchs détectés</b><div>'+labels.join('<br>')+(p.multiple_match_candidates?'<br><b>Plusieurs rencontres possibles : une plage sera demandée avant consolidation si nécessaire.</b>':'')+'</div>';}if(Number.isFinite(Number(p.analysis_percent)))",
        1,
    )
    # Do not launch final consolidation while a live JPEG OCR request is still in flight.
    html = html.replace(
        "async function finishAnalysis(){await uploadChain;if(uploadError)throw uploadError;",
        "async function finishAnalysis(){await uploadChain;for(let i=0;i<150&&frameBusy;i++)await new Promise(r=>setTimeout(r,100));if(uploadError)throw uploadError;",
        1,
    )
    # A 200 response can request match selection instead of falsely declaring 100%.
    html = html.replace(
        "const payload=await finishAnalysis();analysisPercent=100;",
        "const payload=await finishAnalysis();if(payload.needs_match_selection){leaveStudio();analysisPercent=Math.min(88,analysisPercent);setBars(100,analysisPercent,'Lecture terminée','Plusieurs matchs détectés · choisis la plage à analyser');showMatchScopeChooser(payload);return;}analysisPercent=100;",
        1,
    )
    chooser_js = '''
  function showMatchScopeChooser(payload){
    const box=document.getElementById('matchScopeState');if(!box)return;
    const rows=(payload.match_candidates||[]).map(c=>`<div style="margin:5px 0"><b>${fmt(c.first_second||0)}</b> · ${(c.label||'Bandeau détecté').replace(/[<>]/g,'')}</div>`).join('');
    box.innerHTML=`<b>Plusieurs matchs possibles — choisis le match à analyser</b>${rows}<div class="capture-time" style="margin-top:10px"><label>Début <input id="scopeRetryStart" type="number" min="0" step="0.1" value="${payload.suggested_start||sourceStart}"></label><label>Fin <input id="scopeRetryEnd" type="number" min="0" step="0.1" value="${payload.suggested_end||sourceDuration}"></label><button id="scopeRetryBtn" class="btn primary" type="button">Analyser cette plage</button></div><div id="scopeRetryStatus" style="margin-top:8px"></div>`;
    document.getElementById('scopeRetryBtn').onclick=async()=>{const start=Math.max(0,Number(document.getElementById('scopeRetryStart').value||0)),end=Math.max(0,Number(document.getElementById('scopeRetryEnd').value||0));if(!(end>start)){document.getElementById('scopeRetryStatus').textContent='Indique une fin supérieure au début.';return}requestedScopeMode='manual';requestedScopeStart=start;requestedScopeEnd=end;document.getElementById('scopeRetryStatus').textContent='Consolidation du match choisi…';try{const f=new FormData();f.append('session_id',sessionId);f.append('source_start_second',String(sourceStart));f.append('source_duration_seconds',String(sourceDuration));f.append('playback_rate',String(playbackRate));f.append('parallel_segments',String(parallelSegments));f.append('scope_mode','manual');f.append('analysis_scope_start_second',String(start));f.append('analysis_scope_end_second',String(end));const out=await jsonFetch('/matches/{{match.id}}/analysis/browser-capture/finish',{method:'POST',body:f});location.href=out.redirect||'/matches/{{match.id}}/analysis/result'}catch(err){document.getElementById('scopeRetryStatus').textContent='Échec : '+(err.message||err)}};
  }
'''
    html = html.replace("  function requestStop(){", chooser_js + "\n  function requestStop(){", 1)
    html = html.replace(
        "Capture active · ${parallelSegments} segment${parallelSegments>1?'s':''} · x${playbackRate}. Pré-analyse Vision/OCR démarrée.",
        "Capture active · ${parallelSegments} segment${parallelSegments>1?'s':''} · x${playbackRate}. En attente de la première image vidéo confirmée côté serveur…",
        1,
    )
    return HTMLResponse(html)


def turbo_create_session(  # ré-exportée vers V10
    match_id: int,
    request: Request,
    source_start_second: float = Form(0.0),
    source_duration_seconds: float = Form(0.0),
    playback_rate: float = Form(2.0),
    parallel_segments: int = Form(1),
    scope_mode: str = Form("auto"),
    analysis_scope_start_second: float = Form(0.0),
    analysis_scope_end_second: float = Form(0.0),
    db: Session = Depends(get_db),
):
    response = _create_session(
        match_id=match_id,
        request=request,
        source_start_second=source_start_second,
        source_duration_seconds=source_duration_seconds,
        playback_rate=playback_rate,
        parallel_segments=parallel_segments,
        db=db,
    )
    payload = _json_body(response)
    session_id = str(payload.get("session_id") or "")
    if not session_id:
        return response
    user, match = _owned_match(match_id, request, db)
    root = _capture_session_dir(user, match, session_id)
    state = _read_state(root)
    state.update({
        "video_confirmed": False,
        "decoded_frame_batches": 0,
        "first_decoded_wall_second": None,
        "video_confirmation": "en attente d'une image vidéo décodée côté serveur",
        "phase": "capture autorisée · attente de la première image vidéo réelle",
        "analysis_percent": 0.0,
        "scope_mode": scope_mode if scope_mode in {"auto", "single", "manual", "multiple"} else "auto",
        "analysis_scope_start_second": max(0.0, float(analysis_scope_start_second or source_start_second or 0.0)),
        "analysis_scope_end_second": max(0.0, float(analysis_scope_end_second or 0.0)),
        "target_team_name": match.team.name,
        "target_opponent_name": match.opponent,
        "match_candidates": [],
        "banner_text_samples": [],
        "multiple_match_candidates": False,
        "target_match_banner_seen": False,
    })
    _write_state(root, state)
    return JSONResponse({"ok": True, "session_id": session_id, **state})


def turbo_append_chunk(  # ré-exportée vers V10
    match_id: int,
    request: Request,
    session_id: str = Form(...),
    index: int = Form(...),
    chunk: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    return _append_chunk(match_id=match_id, request=request, session_id=session_id, index=index, chunk=chunk, db=db)


def _v5_frame(
    match_id: int,
    request: Request,
    session_id: str = Form(...),
    wall_second: float = Form(...),
    frame: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    user, match = _owned_match(match_id, request, db)
    root = _capture_session_dir(user, match, session_id)
    if not root.is_dir():
        raise HTTPException(status_code=404, detail="Session de capture expirée ou introuvable : relancer la capture depuis la page du match.")
    data = frame.file.read(_MAX_PROGRESS_FRAME_BYTES + 1)
    frame.file.close()
    if len(data) > _MAX_PROGRESS_FRAME_BYTES:
        raise HTTPException(status_code=413, detail="Image de progression trop volumineuse.")
    image = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise HTTPException(status_code=400, detail="Image de progression illisible : la capture continue, réessayer si le problème persiste.")
    wall = max(0.0, float(wall_second or 0.0))
    state = _progressive_frame_analysis(root, image, wall)
    state = _observe_match_banners(root, image, wall, match) or state
    batches = max(int(state.get("decoded_frame_batches") or 0) + 1, int(state.get("progressive_frame_batches") or 0))
    state["video_confirmed"] = True
    state["decoded_frame_batches"] = batches
    if state.get("first_decoded_wall_second") is None:
        state["first_decoded_wall_second"] = round(wall, 2)
    state["video_confirmation"] = "Vidéo réelle reçue par l’IA ✓"
    state["phase"] = "Vidéo réelle reçue par l’IA ✓ · lecture + pré-analyse IA en parallèle"
    state["analysis_percent"] = max(1.0, float(state.get("analysis_percent") or 0.0))
    _write_state(root, state)
    return JSONResponse({"ok": True, "progress": state})


def _v5_status(match_id: int, request: Request, session_id: str, db: Session = Depends(get_db)):
    return _capture_status(match_id=match_id, request=request, session_id=session_id, db=db)


# --- Ex-couche V6 (P3-1, passage 151 : fusionnée ici, code déplacé tel quel) ---------------------------------------
# Périmètre « match entier » sûr pour la chronologie, garde de fin de segment, progression finale honnête.
# ``_v6_page`` / ``_v6_status`` = anciennes routes V6, enveloppées plus bas par celles de V7.

def _patch_full_match_scope(html: str, *, mode: str, embedded_start: float) -> str:
    """Auto/single/multiple means analyse the whole video, not the URL t= marker.

    A YouTube ``t=`` value is a viewing cursor, not proof that the match starts
    there. Only manual scope is allowed to trim the beginning of the analysis.
    """
    if mode == "manual":
        return html

    html = re.sub(
        r'(<input id="sourceStart"[^>]*value=")[^"]+("[^>]*>)',
        r'\g<1>0.0\g<2>',
        html,
        count=1,
    )
    html = re.sub(r"requestedScopeStart=-?\d+(?:\.\d+)?", "requestedScopeStart=0.000", html, count=1)
    html = re.sub(r"requestedScopeEnd=-?\d+(?:\.\d+)?", "requestedScopeEnd=0.000", html, count=1)

    scope_notice = (
        "Analyse automatique depuis 0:00 : le t=/start= du lien YouTube sert seulement de curseur d’ouverture "
        "et ne coupe jamais le début du match."
    )
    if embedded_start > 0:
        scope_notice += f" Curseur YouTube ignoré pour l’analyse : {embedded_start:.1f} s → départ réel 0.0 s."
    scope_notice += (
        " Si la vidéo contient plusieurs rencontres, AquaMetric compare les bandeaux OCR avant toute consolidation."
    )
    html = html.replace(
        "Si la vidéo contient plusieurs rencontres, AquaMetric compare les bandeaux OCR et demande une plage avant de mélanger deux matchs.",
        scope_notice,
        1,
    )
    if embedded_start > 0:
        html = html.replace("<b>Match ciblé</b>", "<b>Match ciblé · vidéo complète</b>", 1)
    return html


def _patch_segment_end_guard(html: str) -> str:
    """Stop every player at its own segment boundary.

    In turbo mode the four YouTube players start at different quarters of the
    source. Without an explicit per-player stop, a player can continue into the
    next quarter after that quarter is already being read by another tile. That
    duplicates source seconds, wastes capture time, and pollutes visual/OCR
    evidence. Poll at 100 ms and clamp each tile to its exact end.
    """
    old = (
        "function pollPlayers(){for(let i=0;i<parallelSegments;i++){try{"
        "if(ytReady[i]&&ytPlayers[i]&&ytPlayers[i].getCurrentTime)"
        "currentTimes[i]=Number(ytPlayers[i].getCurrentTime())||currentTimes[i]"
        "}catch(_){}}}"
    )
    new = (
        "function pollPlayers(){for(let i=0;i<parallelSegments;i++){try{"
        "if(ytReady[i]&&ytPlayers[i]&&ytPlayers[i].getCurrentTime){"
        "const now=Number(ytPlayers[i].getCurrentTime())||currentTimes[i];"
        "const end=Number(segmentEnds[i]||0);currentTimes[i]=now;"
        "if(end>segmentStarts[i]&&now>=end-0.08){"
        "ytPlayers[i].pauseVideo();currentTimes[i]=end;"
        "if(labels[i]&&!labels[i].dataset.done){labels[i].dataset.done='1';labels[i].textContent+=` · terminé ${fmt(end)}`;}"
        "}}}catch(_){}}}"
    )
    if old in html:
        html = html.replace(old, new, 1)
    html = html.replace("playerTick=setInterval(pollPlayers,400)", "playerTick=setInterval(pollPlayers,100)", 1)
    # A new run must not inherit the visual 'done' marker from a previous run.
    html = html.replace(
        "labels[index].textContent=`Segment ${index+1} · ${fmt(start)}`;",
        "labels[index].dataset.done='';labels[index].textContent=`Segment ${index+1} · ${fmt(start)}`;",
        1,
    )
    return html


def _patch_final_progress_polling(html: str) -> str:
    """Keep /status polling alive while the synchronous /finish job is running.

    V6 already exposes AnalysisJob progress in the 88–99% range. The old client
    stopped polling immediately before /finish, so the UI could look frozen at
    85–88% while the server was actually working. Keep polling until /finish
    resolves, then clear the timer.
    """
    html = html.replace(
        "recorder.onstop=async()=>{clearInterval(tick);clearInterval(statusTick);clearInterval(frameTick);clearInterval(playerTick);",
        "recorder.onstop=async()=>{clearInterval(tick);clearInterval(frameTick);clearInterval(playerTick);",
        1,
    )
    html = html.replace(
        "const payload=await finishAnalysis();if(payload.needs_match_selection){",
        "const payload=await finishAnalysis();clearInterval(statusTick);statusTick=null;if(payload.needs_match_selection){",
        1,
    )
    html = html.replace(
        "}catch(err){leaveStudio();setStatus(`Échec de l’analyse Vision : ${err.message||err}`)}};",
        "}catch(err){clearInterval(statusTick);statusTick=null;leaveStudio();setStatus(`Échec de l’analyse Vision : ${err.message||err}`)}};",
        1,
    )
    html = html.replace(
        "setBars(100,analysisPercent,'Lecture terminée','Consolidation finale Vision/OCR + tactique…');",
        "setBars(100,analysisPercent,'Lecture terminée','Finalisation serveur en cours · progression 88–99 % suivie en direct…');",
        1,
    )
    return html


def _v6_page(match_id: int, request: Request, db: Session = Depends(get_db)):
    response = _v5_page(match_id=match_id, request=request, db=db)
    html = bytes(response.body).decode("utf-8")
    user, match = _owned_match(match_id, request, db)
    del user
    mode = (request.query_params.get("scope_mode") or "auto").strip().lower()
    if mode not in {"auto", "single", "manual", "multiple"}:
        mode = "auto"
    embedded_start = max(0.0, float(_source_start_second(match.video_url) or 0.0))
    html = _patch_full_match_scope(html, mode=mode, embedded_start=embedded_start)
    html = _patch_segment_end_guard(html)
    html = _patch_final_progress_polling(html)

    patch = f'''
<script>
(() => {{
  document.addEventListener('click', (event) => {{
    const target = event.target && event.target.closest ? event.target.closest('#scopeRetryBtn') : null;
    if(!target) return;
    event.preventDefault(); event.stopImmediatePropagation();
    const start = Math.max(0, Number((document.getElementById('scopeRetryStart')||{{}}).value || 0));
    const end = Math.max(0, Number((document.getElementById('scopeRetryEnd')||{{}}).value || 0));
    const status = document.getElementById('scopeRetryStatus');
    if(!(end > start)) {{ if(status) status.textContent='Indique une fin supérieure au début.'; return; }}
    if(status) status.textContent='Plage choisie. Préparation d’une capture ciblée du seul match…';
    const q = new URLSearchParams({{scope_mode:'manual', scope_start:String(start), scope_end:String(end)}});
    location.href = '/matches/{match_id}/analysis/browser-capture?' + q.toString();
  }}, true);
}})();
</script>
'''
    html = html.replace("Plusieurs matchs possibles — choisis le match à analyser", "Plusieurs matchs possibles — choisis la plage du match à analyser")
    html = html.replace("</body>", patch + "</body>") if "</body>" in html else html + patch
    return HTMLResponse(html)


def _v6_status(match_id: int, request: Request, session_id: str, db: Session = Depends(get_db)):
    response = _v5_status(match_id=match_id, request=request, session_id=session_id, db=db)
    payload = _json_body(response)
    progress = payload.get("progress") if isinstance(payload.get("progress"), dict) else None
    if not progress:
        return response

    # During /finish, run_mosaic_analysis maintains a real AnalysisJob. Surface
    # that backend progress in the 88–99% consolidation window instead of leaving
    # the browser apparently frozen at 85–88%.
    if float(progress.get("analysis_percent") or 0.0) >= 88.0 or progress.get("status") == "finalizing":
        job = db.scalar(
            select(AnalysisJob)
            .where(AnalysisJob.match_id == match_id)
            .order_by(AnalysisJob.id.desc())
        )
        if job and job.status in {"running", "complete", "completed"}:
            raw = max(0, min(100, int(job.progress or 0)))
            mapped = min(99.0, 88.0 + raw * 0.11)
            progress["analysis_percent"] = max(float(progress.get("analysis_percent") or 0.0), round(mapped, 1))
            progress["phase"] = job.message or progress.get("phase") or "consolidation Vision/OCR"
            progress["final_job_progress"] = raw
    return JSONResponse({"ok": True, "progress": progress})



def _json_body(response) -> dict:
    try:
        return json.loads(bytes(response.body).decode("utf-8"))
    except Exception:
        return {}


def _segments(value) -> int:
    value = int(value or 1)
    return 4 if value >= 4 else (2 if value >= 2 else 1)


def _quality_metrics(image: np.ndarray, segments: int) -> dict:
    """Conservative blur detector used only to recommend a playback pause.

    A water-polo frame can naturally contain large smooth water areas, so a low
    Laplacian score alone is not enough. The recommendation becomes true only
    after repeated low-detail frames and is ignored for an external tab that
    AquaMetric cannot pause safely.
    """
    h, w = image.shape[:2]
    panes = []
    if segments <= 1:
        panes = [image]
    elif segments == 2:
        half = w // 2
        panes = [image[:, :half], image[:, half:]]
    else:
        hw, hh = w // 2, h // 2
        panes = [image[:hh, :hw], image[:hh, hw:], image[hh:, :hw], image[hh:, hw:]]

    sharpness = []
    edges = []
    for pane in panes:
        if pane.size == 0:
            continue
        small = pane
        if pane.shape[1] > 720:
            scale = 720.0 / pane.shape[1]
            small = cv2.resize(pane, (720, max(1, int(pane.shape[0] * scale))), interpolation=cv2.INTER_AREA)
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        sharpness.append(float(cv2.Laplacian(gray, cv2.CV_64F).var()))
        edge_map = cv2.Canny(gray, 55, 150)
        edges.append(float(np.mean(edge_map > 0)))

    avg_sharp = float(np.mean(sharpness)) if sharpness else 0.0
    avg_edges = float(np.mean(edges)) if edges else 0.0
    # The score is descriptive, not a fabricated source-resolution claim.
    score = max(0.0, min(100.0, avg_sharp * 1.65 + avg_edges * 650.0))
    quality_ok = bool(avg_sharp >= 16.0 or avg_edges >= 0.020)
    return {
        "quality_score": round(score, 1),
        "quality_sharpness": round(avg_sharp, 2),
        "quality_edge_density": round(avg_edges, 4),
        "quality_ok": quality_ok,
    }


# P1-855 : au plus ce nombre d'images gardées. Atteint : une image sur deux est effacée et l'écart demandé double, donc
# les images couvrent TOUJOURS toute la lecture, quelle que soit sa durée.
MAX_LIVE_FRAMES = 720
LIVE_FRAME_GAP_S = 2.5


def _persist_live_frame(root: Path, data: bytes, state: dict, wall_second: float) -> None:
    last = float(state.get("last_saved_live_frame_second") or -999.0)
    count = int(state.get("saved_live_frames") or 0)  # numéro de la prochaine image, jamais réutilisé
    if wall_second - last < float(state.get("live_frame_gap_seconds") or LIVE_FRAME_GAP_S):
        return
    folder = root / "live_frames"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"frame-{count:04d}.jpg").write_bytes(data)
    state["saved_live_frames"] = count + 1
    state["last_saved_live_frame_second"] = round(float(wall_second), 2)


def thin_live_frames(root: Path, state: dict, timeline: list[dict]) -> list[dict]:
    """P1-855 : une image sur deux effacée quand la réserve est pleine (avant : plus AUCUNE image après la 240e, soit
    12 min de lecture ; en lecture x1, tout le match après la 12e minute était absent du rapport)."""
    if len(timeline) <= MAX_LIVE_FRAMES:
        return timeline
    kept = timeline[::2]
    for row in timeline[1::2]:
        try:
            (root / "live_frames" / f"frame-{int(row['index']):04d}.jpg").unlink(missing_ok=True)
        except OSError:
            pass
    state["live_frame_gap_seconds"] = 2 * float(state.get("live_frame_gap_seconds") or LIVE_FRAME_GAP_S)
    return kept


def turbo_progress_frame(
    match_id: int,
    request: Request,
    session_id: str = Form(...),
    wall_second: float = Form(...),
    frame: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    user, match = _owned_match(match_id, request, db)
    root = _capture_session_dir(user, match, session_id)
    if not root.is_dir():
        raise HTTPException(status_code=404, detail="Session de capture expirée ou introuvable : relancer la capture depuis la page du match.")

    data = frame.file.read(3 * 1024 * 1024 + 1)
    frame.file.close()
    if len(data) > 3 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Image de progression trop volumineuse.")
    image = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise HTTPException(status_code=400, detail="Image de progression illisible : la capture continue, réessayer si le problème persiste.")

    # Let V6/V5 perform the real progressive Vision/OCR work, using a fresh
    # in-memory UploadFile because the original request stream was consumed here.
    replay = StarletteUploadFile(file=io.BytesIO(data), filename="progress.jpg")
    response = _v5_frame(
        match_id=match_id,
        request=request,
        session_id=session_id,
        wall_second=wall_second,
        frame=replay,
        db=db,
    )
    payload = _json_body(response)
    state = _read_state(root)
    metrics = _quality_metrics(image, _segments(state.get("parallel_segments")))
    state.update(metrics)
    bad = int(state.get("quality_bad_streak") or 0)
    good = int(state.get("quality_good_streak") or 0)
    if metrics["quality_ok"]:
        bad = 0
        good += 1
    else:
        bad += 1
        good = 0
    state["quality_bad_streak"] = bad
    state["quality_good_streak"] = good
    state["quality_pause_recommended"] = bad >= 2
    state["quality_message"] = (
        "qualité visuelle stable"
        if metrics["quality_ok"]
        else "image peu détaillée · pause tampon recommandée si le lecteur est contrôlable"
    )
    _persist_live_frame(root, data, state, max(0.0, float(wall_second or 0.0)))
    _write_state(root, state)
    payload["progress"] = state
    return JSONResponse({"ok": True, "progress": state})


def _patch_quality_and_async_ui(html: str) -> str:
    html = html.replace(
        "<div class=\"capture-warning\"><b>Rapport prioritaire :</b>",
        "<div class=\"capture-good\"><b>Qualité adaptative :</b> AquaMetric précharge le replay. Si un lecteur intégré bufferise ou si deux contrôles visuels successifs sont trop dégradés, lecture et enregistrement se mettent en pause ensemble puis reprennent, sans décaler la chronologie.</div><div class=\"capture-warning\"><b>Rapport prioritaire :</b>",
        1,
    )
    html = html.replace(
        "let stream=null,recorder=null,sessionId='',startedAt=0,tick=null,statusTick=null,frameTick=null,playerTick=null,chunkIndex=0,uploadedBytes=0,uploadError=null,uploadChain=Promise.resolve(),frameBusy=false,stopping=false,analysisPercent=0,externalFallback=false;",
        "let stream=null,recorder=null,sessionId='',startedAt=0,tick=null,statusTick=null,frameTick=null,playerTick=null,chunkIndex=0,uploadedBytes=0,uploadError=null,uploadChain=Promise.resolve(),frameBusy=false,stopping=false,analysisPercent=0,externalFallback=false;let qualityPaused=false,qualityPauseStarted=0,qualityPausedMs=0,qualityRetryTimer=null,lastQualityPauseAt=0;",
        1,
    )

    quality_js = r'''
  function activeWallSeconds(){
    if(!startedAt)return 0;const now=Date.now();const openPause=qualityPaused&&qualityPauseStarted?now-qualityPauseStarted:0;
    return Math.max(0,(now-startedAt-qualityPausedMs-openPause)/1000);
  }
  function resumePlayers(){
    for(let i=0;i<parallelSegments;i++){try{if(!ytReady[i]||!ytPlayers[i])continue;const end=Number(segmentEnds[i]||0),now=Number(ytPlayers[i].getCurrentTime?ytPlayers[i].getCurrentTime():currentTimes[i])||currentTimes[i];if(end>segmentStarts[i]&&now>=end-0.08)continue;ytPlayers[i].mute();ytPlayers[i].setPlaybackRate(playbackRate);ytPlayers[i].playVideo()}catch(_){}}
  }
  function embeddedQualityPoor(){
    if(externalFallback)return false;let checked=0;
    for(let i=0;i<parallelSegments;i++){try{if(!ytReady[i]||!ytPlayers[i])continue;const end=Number(segmentEnds[i]||0),now=Number(ytPlayers[i].getCurrentTime?ytPlayers[i].getCurrentTime():currentTimes[i])||0;if(end>segmentStarts[i]&&now>=end-0.08)continue;checked++;const state=Number(ytPlayers[i].getPlayerState?ytPlayers[i].getPlayerState():-1),q=String(ytPlayers[i].getPlaybackQuality?ytPlayers[i].getPlaybackQuality():'');if(state===3||q==='small')return true}catch(_){}}
    return false;
  }
  function resumeAfterQualityPause(){
    if(!qualityPaused||stopping)return;qualityPausedMs+=Math.max(0,Date.now()-qualityPauseStarted);qualityPauseStarted=0;qualityPaused=false;stallPaused=false;
    try{if(recorder&&recorder.state==='paused')recorder.resume()}catch(_){}
    resumePlayers();setStatus('Qualité/tampon rétabli · reprise de la lecture et de la capture.');
  }
  function enterQualityPause(reason){
    if(externalFallback||qualityPaused||stopping||!recorder||Date.now()-lastQualityPauseAt<1600)return;lastQualityPauseAt=Date.now();qualityPaused=true;qualityPauseStarted=Date.now();pausePlayers();
    try{if(recorder.state==='recording')recorder.pause()}catch(_){}
    setStatus(`Pause qualité automatique · ${reason}. La chronologie est gelée avec l’enregistrement.`);
    clearTimeout(qualityRetryTimer);qualityRetryTimer=setTimeout(()=>resumeAfterQualityPause(),2200);
  }
  // P1-296 : un lecteur intégré peut se figer ou être remplacé SANS passer par l'état « buffering »
  // (publicité insérée, image bloquée, micro-coupures). L'instant source de chaque image étant
  // début du segment + temps actif × vitesse (même formule que le serveur, `_source_second_for_pane`), tout
  // ce qui suit serait décalé. Le temps lu de chaque lecteur est donc comparé à cet instant attendu : un écart
  // > DRIFT_MAX_S (y compris le retard de démarrage et une publicité d'avant-match), ou une durée de vidéo plus
  // courte que celle du match (publicité), fige la chronologie : enregistrement et autres lecteurs en pause, le lecteur fautif
  // continue (la publicité se termine) ; reprise quand il a rejoint l'instant attendu, où il est replacé
  // (quelques dixièmes à ~1,2 s de contenu sautées plutôt qu'un décalage permanent). Au-delà de 90 s :
  // reprise forcée, signalée « à vérifier ».
  let stallDur=[],stallGiveUp=[],stallPaused=false,stallIdx=[],stallPauseCount=0;
  const DRIFT_MAX_S=1.2,STALL_MAX_MS=90000,STALL_START_GRACE_S=3;
  function stallRate(){return Number(playbackRate)||1}
  function playerSecond(i){try{return Number(ytPlayers[i].getCurrentTime?ytPlayers[i].getCurrentTime():currentTimes[i])||0}catch(_){return 0}}
  function playerState(i){try{return Number(ytPlayers[i].getPlayerState?ytPlayers[i].getPlayerState():-1)}catch(_){return -1}}
  function playerDuration(i){try{return Number(ytPlayers[i].getDuration?ytPlayers[i].getDuration():0)||0}catch(_){return 0}}
  function playerAtEnd(i){const end=Number(segmentEnds[i]||0),now=playerSecond(i);return playerState(i)===0||(end>segmentStarts[i]&&now>=end-0.08)}
  function expectedSecond(i){return Number(segmentStarts[i]||0)+activeWallSeconds()*stallRate()}
  // la vidéo du match dure au moins jusqu'à la fin de la portée analysée : plus courte = autre vidéo (publicité)
  function matchDuration(i){const sd=(typeof sourceDuration!=='undefined')?Number(sourceDuration)||0:0;return Math.max(sd,stallDur[i]||0)}
  function otherVideo(i){const d=playerDuration(i),ref=matchDuration(i);return ref>0&&d>0&&d<ref-2}
  function noteDuration(i){const d=playerDuration(i);if(d>(stallDur[i]||0))stallDur[i]=d}
  function embeddedPlayersStalled(){
    if(externalFallback||qualityPaused||stopping||!recorder||recorder.state!=='recording'||activeWallSeconds()<STALL_START_GRACE_S)return [];
    const out=[];
    for(let i=0;i<parallelSegments;i++){
      if(!ytReady[i]||!ytPlayers[i]||stallGiveUp[i]||playerAtEnd(i))continue;
      noteDuration(i);if(playerState(i)===3)continue;
      if(otherVideo(i)||Math.abs(playerSecond(i)-expectedSecond(i))>DRIFT_MAX_S)out.push(i);
    }
    return out;
  }
  function enterStallPause(stalled){
    if(externalFallback||qualityPaused||stopping||!recorder||!stalled.length)return;
    qualityPaused=true;stallPaused=true;stallPauseCount++;qualityPauseStarted=Date.now();lastQualityPauseAt=Date.now();stallIdx=stalled.slice();
    for(let i=0;i<parallelSegments;i++){if(stallIdx.indexOf(i)>=0)continue;try{if(ytReady[i]&&ytPlayers[i])ytPlayers[i].pauseVideo()}catch(_){}}
    try{if(recorder.state==='recording')recorder.pause()}catch(_){}
    setStatus(`Lecteur YouTube figé ou décalé (publicité, image bloquée) · segment${stallIdx.length>1?'s':''} ${stallIdx.map(i=>i+1).join(', ')}. Enregistrement et chronologie gelés jusqu’à la reprise de la vidéo.`);
    clearTimeout(qualityRetryTimer);qualityRetryTimer=setTimeout(checkStallResume,500);
  }
  function checkStallResume(){
    if(!stallPaused||!qualityPaused||stopping)return;
    const waited=Date.now()-qualityPauseStarted;let allBack=true;
    stallIdx.forEach(i=>{if(playerAtEnd(i))return;noteDuration(i);const st=playerState(i);
      if(otherVideo(i)||playerSecond(i)<expectedSecond(i)-0.3){allBack=false;try{if(st===2||st===5||st===-1){ytPlayers[i].mute();ytPlayers[i].playVideo()}}catch(_){}}});
    if(!allBack&&waited<STALL_MAX_MS){qualityRetryTimer=setTimeout(checkStallResume,500);return}
    stallIdx.forEach(i=>{if(playerAtEnd(i))return;if(!allBack){stallGiveUp[i]=true;return}const target=expectedSecond(i);try{if(Math.abs(playerSecond(i)-target)>0.25)ytPlayers[i].seekTo(target,true)}catch(_){}});
    const msg=allBack?'Lecteur YouTube reparti · reprise de l’enregistrement sans décalage.':'Lecteur YouTube toujours figé après 90 s · reprise forcée, contrôle abandonné pour ce segment : les instants qui suivent peuvent être décalés, à vérifier.';
    resumeAfterQualityPause();setStatus(msg);
  }
  function adaptiveQualityGuard(){if(externalFallback||qualityPaused||stopping)return;if(embeddedQualityPoor()){enterQualityPause('buffering ou définition YouTube trop basse');return}const stalled=embeddedPlayersStalled();if(stalled.length)enterStallPause(stalled)}
  async function waitForFinalReport(payload){
    analysisPercent=Math.max(90,analysisPercent);setBars(100,analysisPercent,'Lecture terminée','Consolidation rapide en arrière-plan · le navigateur reste réactif…');
    const url=payload.status_url||`/matches/{{match.id}}/analysis/browser-capture/status?session_id=${encodeURIComponent(sessionId)}`;
    for(let i=0;i<180;i++){
      const out=await jsonFetch(url);const p=out.progress||{};if(out.ok)applyServerProgress(p);
      const state=String(p.status||'');if(state==='complete'||state==='partial')return {redirect:p.redirect||payload.redirect||'/matches/{{match.id}}/analysis/result',warning:p.warning||''};
      if(state==='failed')throw new Error(p.error||'Échec de la consolidation finale.');
      await new Promise(r=>setTimeout(r,700));
    }
    throw new Error('La consolidation dépasse 2 minutes. La capture est conservée pour reprise, sans recommencer la lecture.');
  }
'''
    html = html.replace("  function localReadPercent(){", quality_js + "\n  function localReadPercent(){", 1)

    html = html.replace(
        "f.append('wall_second',String(Math.max(0,(Date.now()-startedAt)/1000)));",
        "f.append('wall_second',String(activeWallSeconds()));",
        1,
    )
    html = html.replace(
        "function applyServerProgress(p){",
        "function applyServerProgress(p){if(p.quality_pause_recommended&&!externalFallback&&!qualityPaused&&!stopping)enterQualityPause('deux contrôles visuels successifs trop flous');",
        1,
    )
    html = html.replace(
        "function tickUi(){pollPlayers();const r=localReadPercent();",
        "function tickUi(){pollPlayers();adaptiveQualityGuard();const r=localReadPercent();",
        1,
    )
    # Pre-buffer the embedded YouTube players before MediaRecorder starts. This
    # improves initial quality without recording duplicate/still frames.
    html = html.replace(
        "preview.srcObject=stream;await preview.play().catch(()=>{});await createSession();",
        "preview.srcObject=stream;await preview.play().catch(()=>{});await createSession();if(!externalFallback){setStatus('Préchargement vidéo · AquaMetric attend le tampon avant d’enregistrer…');playPlayers();await new Promise(r=>setTimeout(r,1800));pausePlayers();}",
        1,
    )
    html = html.replace("recorder.start(5000)", "recorder.start(3000)", 1)
    html = html.replace(
        "function requestStop(){if(stopping)return;stopping=true;pausePlayers();if(recorder&&recorder.state==='recording'){stopBtn.disabled=true;stopLiveBtn.disabled=true;setStatus('Lecture terminée. Finalisation de l’analyse…');recorder.stop()}}",
        "function requestStop(){if(stopping)return;stopping=true;clearTimeout(qualityRetryTimer);if(qualityPaused&&qualityPauseStarted){qualityPausedMs+=Math.max(0,Date.now()-qualityPauseStarted);qualityPauseStarted=0;qualityPaused=false;}pausePlayers();if(recorder&&(recorder.state==='recording'||recorder.state==='paused')){stopBtn.disabled=true;stopLiveBtn.disabled=true;analysisPercent=Math.max(87,analysisPercent);setBars(100,analysisPercent,'Lecture terminée','Envoi du dernier fragment · finalisation immédiate ensuite…');setStatus('Lecture terminée. Envoi du dernier fragment puis consolidation rapide…');try{if(recorder.state==='paused')recorder.resume()}catch(_){}setTimeout(()=>{try{if(recorder&&recorder.state!=='inactive')recorder.stop()}catch(_){}},60)}}",
        1,
    )
    html = html.replace(
        "async function finishAnalysis(){await uploadChain;for(let i=0;i<150&&frameBusy;i++)await new Promise(r=>setTimeout(r,100));if(uploadError)throw uploadError;analysisPercent=Math.max(analysisPercent,88);",
        "async function finishAnalysis(){await uploadChain;for(let i=0;i<20&&frameBusy;i++)await new Promise(r=>setTimeout(r,100));if(uploadError)throw uploadError;analysisPercent=Math.max(analysisPercent,89);",
        1,
    )
    html = html.replace(
        "setBars(100,analysisPercent,'Lecture terminée','Finalisation serveur en cours · progression 88–99 % suivie en direct…');",
        "setBars(100,analysisPercent,'Lecture terminée','Consolidation rapide lancée · progression suivie en direct…');",
        1,
    )
    html = html.replace(
        "const payload=await finishAnalysis();clearInterval(statusTick);statusTick=null;if(payload.needs_match_selection){",
        "const payload=await finishAnalysis();if(payload.accepted){const done=await waitForFinalReport(payload);clearInterval(statusTick);statusTick=null;analysisPercent=100;setBars(100,100,'Lecture complète',done.warning?'Rapport Vision prêt · enrichissement partiel':'Rapport prêt');setStatus(done.warning?`Rapport produit. ${done.warning} Redirection…`:'Analyse terminée. Redirection vers le rapport…');setTimeout(()=>location.href=done.redirect||'/matches/{{match.id}}/analysis/result',350);return;}clearInterval(statusTick);statusTick=null;if(payload.needs_match_selection){",
        1,
    )
    html = html.replace(
        "recorder.onstop=async()=>{clearInterval(tick);clearInterval(frameTick);clearInterval(playerTick);",
        "recorder.onstop=async()=>{clearTimeout(qualityRetryTimer);clearInterval(tick);clearInterval(frameTick);clearInterval(playerTick);",
        1,
    )
    return html


def _patch_match_id_prebuffer_and_pause_cap(html: str, match_id: int) -> str:
    """Ex-couche V8 (fusionnée ici) : résout l'identifiant du match dans les URL
    injectées après le rendu Jinja, allonge le tampon initial des lecteurs YouTube
    et plafonne les pauses qualité automatiques (une source durablement floue ne
    doit pas empêcher l'analyse de se terminer)."""
    html = html.replace("{{match.id}}", str(match_id))
    html = html.replace("setTimeout(r,1800)", "setTimeout(r,2800)", 1)
    html = html.replace(
        "let qualityPaused=false,qualityPauseStarted=0,qualityPausedMs=0,qualityRetryTimer=null,lastQualityPauseAt=0;",
        "let qualityPaused=false,qualityPauseStarted=0,qualityPausedMs=0,qualityRetryTimer=null,lastQualityPauseAt=0,qualityPauseCount=0;",
        1,
    )
    html = html.replace(
        "if(externalFallback||qualityPaused||stopping||!recorder||Date.now()-lastQualityPauseAt<1600)return;lastQualityPauseAt=Date.now();qualityPaused=true;",
        "if(externalFallback||qualityPaused||stopping||!recorder||qualityPauseCount>=6||Date.now()-lastQualityPauseAt<1600)return;lastQualityPauseAt=Date.now();qualityPauseCount++;qualityPaused=true;",
        1,
    )
    return html


def turbo_browser_capture_page(match_id: int, request: Request, db: Session = Depends(get_db)):
    response = _v6_page(match_id=match_id, request=request, db=db)
    html = bytes(response.body).decode("utf-8")
    html = _patch_quality_and_async_ui(html)
    return HTMLResponse(_patch_match_id_prebuffer_and_pause_cap(html, match_id))


def turbo_capture_status(match_id: int, request: Request, session_id: str, db: Session = Depends(get_db)):
    response = _v6_status(match_id=match_id, request=request, session_id=session_id, db=db)
    payload = _json_body(response)
    progress = payload.get("progress") if isinstance(payload.get("progress"), dict) else None
    if progress and progress.get("status") in {"complete", "partial"}:
        progress.setdefault("redirect", f"/matches/{match_id}/analysis/result")
    return JSONResponse({"ok": bool(payload.get("ok")), "progress": progress or payload.get("progress", {}), **({"status": payload.get("status")} if payload.get("status") else {})})


def _cleanup_pixels_keep_state(root: Path) -> None:
    (root / "capture.webm").unlink(missing_ok=True)
    shutil.rmtree(root / "derived", ignore_errors=True)
    shutil.rmtree(root / "live_frames", ignore_errors=True)
    (root / "next_index.txt").unlink(missing_ok=True)
