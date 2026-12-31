"""V16 browser capture: publish first, enrich second.

The browser must never wait at 89-99% for ffmpeg/OpenCV/OCR finalisation. V16
turns evidence already processed during playback into a publishable terminal
report as soon as /finish is accepted. More expensive verification then runs in
BackgroundTasks and may upgrade the report, but it can no longer block the user.

A separate report-ready marker is authoritative. Late chunk/frame requests may
still race with progress.json, but they cannot make a finished session look
running again because /status restores the terminal marker immediately.
"""
from __future__ import annotations

from html import escape as _html_escape
import json
import math
import logging
import os
from pathlib import Path
import re
import threading
import time

from fastapi import BackgroundTasks, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from sqlalchemy.orm import Session

import cv2

import capture_turbo_routes_v14 as v14
import services.mosaic_match_analysis as mosaic_match_analysis
from analysis_product_routes import _capture_session_dir, _owned_match
from capture_turbo_routes import _FAST_CAPTURE_SENTINEL, _read_state, _write_state
from db import SessionLocal, get_db
from models import Match
from services.vision_baseline import VisionBaselineError
from services.live_frame_match_analysis import live_frame_coverage, run_live_frame_analysis

log = logging.getLogger("aquametric.browser_capture.v16")

_REPORT_MARKER = ".v16-report-ready.json"
# P0-857 : lectures du tableau APRÈS la publication du rapport. Une ancienne couche (priority_analysis_routes) ramenait 240 à
# 10 : une lecture toutes les 4 à 9 min de match, donc presque aucun but repéré depuis un lien YouTube (1 sur 8). Le rapport
# est déjà en ligne, ce travail passe par la file des analyses et reste borné à 180 s.
ENRICHMENT_LIVE_OCR_SAMPLES = 240
ENRICHMENT_VIDEO_OCR_SAMPLES = 96  # peu ou pas d'images gardées pendant la lecture : relecture de la capture (4 ou 8 avant)



# ---------------------------------------------------------------------------
# Ancienne couche V15 (fusionnée ici, code déplacé tel quel) : durée de la mosaïque
# déduite de la géométrie de capture, chien de garde durable après /finish,
# relance navigateur au lieu de l'échec historique « 2 minutes ».
# ---------------------------------------------------------------------------
log15 = logging.getLogger("aquametric.browser_capture.v15")

V15_FINALIZATION_WATCHDOG_SECONDS = v14.V14_FINALIZATION_WATCHDOG_SECONDS
_V15_START_MARKER = ".v15-finalization-start"
_LEGACY_TWO_MINUTE_FAILURE = (
    "throw new Error('La consolidation dépasse 2 minutes. La capture est conservée "
    "pour reprise, sans recommencer la lecture.');"
)


def _session_root_for_media(video_path: Path) -> Path | None:
    """Find the browser-capture session root for original or derived media."""
    path = Path(video_path)
    candidates = [path.parent, *path.parents]
    seen: set[str] = set()
    for candidate in candidates:
        key = str(candidate)
        if key in seen:
            continue
        seen.add(key)
        if (candidate / "progress.json").exists():
            return candidate
    return None


def _capture_duration_hint(video_path: Path) -> float:
    """Derive encoded mosaic duration from authoritative source geometry.

    Four chronological panes played at x2 encode a source span in approximately
    span / (rate * panes) seconds. Quality pauses pause MediaRecorder as well, so
    they do not need to be added to this hint.
    """
    root = _session_root_for_media(video_path)
    if root is None:
        return 0.0
    state = _read_state(root)
    start = max(0.0, float(state.get("source_start_second") or 0.0))
    end = max(start, float(state.get("source_duration_seconds") or 0.0))
    rate = max(1.0, min(4.0, float(state.get("playback_rate") or 1.0)))
    raw_segments = int(state.get("parallel_segments") or 1)
    segments = 4 if raw_segments >= 4 else (2 if raw_segments >= 2 else 1)
    span = max(0.0, end - start)
    return span / (rate * segments) if span > 0.0 else 0.0


# run_mosaic_analysis is imported by older compatibility layers as a function,
# but its globals still resolve _probe on this module. Patching only _probe keeps
# all normal successful probes unchanged and adds a fallback for the exact
# production failure where OpenCV frame-count metadata is missing.
if getattr(mosaic_match_analysis._probe, "_aquametric_v15", False):
    _ORIGINAL_MOSAIC_PROBE = getattr(
        mosaic_match_analysis._probe,
        "_aquametric_original_probe",
        mosaic_match_analysis._probe,
    )
else:
    _ORIGINAL_MOSAIC_PROBE = mosaic_match_analysis._probe


def _probe_with_capture_hint(video_path: Path):
    try:
        return _ORIGINAL_MOSAIC_PROBE(video_path)
    except VisionBaselineError as exc:
        if "duration could not be determined" not in str(exc).lower():
            raise
        duration_hint = _capture_duration_hint(Path(video_path))
        if duration_hint <= 0.0:
            raise

        cap = cv2.VideoCapture(str(video_path))
        if not cap.isOpened():
            cap.release()
            raise
        try:
            fps = max(0.0, float(cap.get(cv2.CAP_PROP_FPS) or 0.0))
            frames = max(0, int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0))
            width = max(0, int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0))
            height = max(0, int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0))
            ok, frame = cap.read()
            if not ok or frame is None or getattr(frame, "size", 0) <= 0:
                raise exc
        finally:
            cap.release()

        log15.warning(
            "V15 mosaic duration metadata missing; using capture geometry hint path=%s hint=%.2fs",
            video_path,
            duration_hint,
        )
        return fps, frames, width, height, duration_hint


_probe_with_capture_hint._aquametric_v15 = True
_probe_with_capture_hint._aquametric_original_probe = _ORIGINAL_MOSAIC_PROBE
mosaic_match_analysis._probe = _probe_with_capture_hint


def _marker_path(root: Path) -> Path:
    return Path(root) / _V15_START_MARKER


def _write_start_marker(root: Path, started_at: float | None = None) -> float:
    """Persist one watchdog clock outside progress.json snapshot updates."""
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    value = float(time.time() if started_at is None else started_at)
    target = _marker_path(root)
    tmp = root / f".{_V15_START_MARKER}.{os.getpid()}.{time.time_ns()}.tmp"
    try:
        tmp.write_text(f"{value:.6f}", encoding="utf-8")
        os.replace(tmp, target)
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
    return value


def _read_start_marker(root: Path) -> float:
    try:
        return max(0.0, float(_marker_path(root).read_text(encoding="utf-8").strip()))
    except Exception:
        return 0.0


def _clear_start_marker(root: Path) -> None:
    try:
        _marker_path(root).unlink(missing_ok=True)
    except OSError:
        pass


def _marker_should_rescue(root: Path, status: str, now: float | None = None) -> bool:
    if str(status or "") in {"complete", "partial"}:
        return False
    started = _read_start_marker(root)
    if started <= 0.0:
        return False
    current = float(time.time() if now is None else now)
    return current - started >= V15_FINALIZATION_WATCHDOG_SECONDS


def _patch_legacy_timeout(html: str, match_id: int) -> str:
    """Turn the inherited 2-minute false failure into authoritative retries."""
    if _LEGACY_TWO_MINUTE_FAILURE not in html:
        return html
    replacement = f"""
setStatus('Finalisation prolongée · vérification serveur maintenue, sans perdre la capture.');
for(let rescueAttempt=0;rescueAttempt<60;rescueAttempt++){{
  try{{
    const rescue=await jsonFetch(url);const p=rescue.progress||{{}};
    if(rescue.ok)applyServerProgress(p);
    const state=String(p.status||'');
    if(state==='complete'||state==='partial')return {{redirect:p.redirect||payload.redirect||'/matches/{match_id}/analysis/result',warning:p.warning||''}};
    if(state==='failed')throw new Error(p.error||'Échec de la consolidation finale.');
  }}catch(err){{if(rescueAttempt>=59)throw err;}}
  await new Promise(r=>setTimeout(r,1000));
}}
throw new Error('La finalisation serveur ne répond pas. La capture reste conservée et peut être reprise.');
""".strip()
    return html.replace(_LEGACY_TWO_MINUTE_FAILURE, replacement, 1)


def _v15_page(
    match_id: int,
    request: Request,
    db: Session = Depends(get_db),
):
    response = v14.turbo_browser_capture_page(match_id=match_id, request=request, db=db)
    html = bytes(response.body).decode("utf-8")
    return HTMLResponse(_patch_legacy_timeout(html, match_id), status_code=response.status_code)


# Keep V14's proven streaming path unchanged (V15 session = V14 session).
_v15_create_session = v14.turbo_create_session


def _v15_finish(
    match_id: int,
    request: Request,
    background_tasks: BackgroundTasks,
    session_id: str = Form(...),
    source_start_second: float = Form(0.0),
    source_duration_seconds: float = Form(0.0),
    playback_rate: float = Form(1.0),
    parallel_segments: int = Form(1),
    scope_mode: str = Form("auto"),
    analysis_scope_start_second: float = Form(0.0),
    analysis_scope_end_second: float = Form(0.0),
    client_read_percent: float = Form(100.0),
    client_finish_reason: str = Form("normal"),
    db: Session = Depends(get_db),
):
    user, match = _owned_match(match_id, request, db)
    root = _capture_session_dir(user, match, session_id)
    response = v14.turbo_finish_capture(
        match_id=match_id,
        request=request,
        background_tasks=background_tasks,
        session_id=session_id,
        source_start_second=source_start_second,
        source_duration_seconds=source_duration_seconds,
        playback_rate=playback_rate,
        parallel_segments=parallel_segments,
        scope_mode=scope_mode,
        analysis_scope_start_second=analysis_scope_start_second,
        analysis_scope_end_second=analysis_scope_end_second,
        client_read_percent=client_read_percent,
        client_finish_reason=client_finish_reason,
        db=db,
    )
    payload = _body(response)
    if payload.get("accepted") and root.is_dir():
        state = _read_state(root)
        started_at = float(state.get("v14_finalization_started_at") or time.time())
        _write_start_marker(root, started_at)
        log15.info("V15 durable finalization watchdog armed match=%s session=%s", match_id, session_id)
    return response


def _v15_status(
    match_id: int,
    request: Request,
    session_id: str,
    db: Session = Depends(get_db),
):
    response = v14.turbo_capture_status(
        match_id=match_id,
        request=request,
        session_id=session_id,
        db=db,
    )
    payload = _body(response)
    progress = payload.get("progress") if isinstance(payload.get("progress"), dict) else None
    if not progress:
        return response

    user, match = _owned_match(match_id, request, db)
    root = _capture_session_dir(user, match, session_id)
    status = str(progress.get("status") or "")
    if status in {"complete", "partial"}:
        _clear_start_marker(root)
        return response

    # The marker is written only after /finish was accepted, so any non-terminal
    # snapshot older than the watchdog budget is safe to rescue. This remains
    # true even if a stale concurrent progress.json writer temporarily restored
    # status='running' or removed v14_finalization_started_at.
    if root.is_dir() and _marker_should_rescue(root, status):
        reason = str(progress.get("error") or "watchdog V15 durable > 35 s")
        rescued = v14._publish_fallback_report(match_id, str(root), reason)
        if rescued:
            try:
                v14._close_finalize_marker(match_id, str(root))
            except Exception:
                pass
            _clear_start_marker(root)
            log15.warning("V15 watchdog published terminal report match=%s prior_status=%s", match_id, status)
            return JSONResponse({"ok": True, "progress": rescued})
    return response


# Keep V15's proven capture transport and progressive analysis.
turbo_append_chunk = v14.turbo_append_chunk
turbo_progress_frame = v14.turbo_progress_frame


def _body(response) -> dict:
    try:
        return json.loads(bytes(response.body).decode("utf-8"))
    except Exception:
        return {}


def _report_marker_path(root: Path) -> Path:
    return Path(root) / _REPORT_MARKER


def _write_report_marker(root: Path, state: dict) -> dict:
    """Publish an authoritative terminal marker outside mutable progress.json."""
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    payload = {
        "status": str(state.get("status") or "partial"),
        "analysis_percent": 100.0,
        "read_percent": max(100.0, float(state.get("read_percent") or 0.0)),
        "phase": str(state.get("phase") or "rapport disponible"),
        "redirect": str(state.get("redirect") or ""),
        "finalization_engine": str(state.get("finalization_engine") or "report-first-v16"),
        "report_quality": str(state.get("report_quality") or "published_progressive_evidence"),
        "report_ready": True,
        "retry_available": False,
        "enrichment_status": str(state.get("enrichment_status") or "queued"),
        "visual_samples": int(state.get("visual_samples") or 0),
        "scoreboard_observations": int(state.get("scoreboard_observations") or 0),
        "retained_live_frames": int(state.get("retained_live_frames") or 0),
        "published_at": float(state.get("v16_report_published_at") or state.get("published_at") or time.time()),
    }
    for key in (
        "enrichment_warning",
        "enrichment_elapsed_seconds",
        "media_normalization",
        "evidence_confidence",
        "evidence_coverage_ratio",
        "finalization_job_status",
        "finalization_job_progress",
    ):
        if key in state:
            payload[key] = state[key]
    target = _report_marker_path(root)
    tmp = root / f".{_REPORT_MARKER}.{os.getpid()}.{time.time_ns()}.tmp"
    try:
        tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, target)
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
    return payload


def _read_report_marker(root: Path) -> dict:
    try:
        payload = json.loads(_report_marker_path(Path(root)).read_text(encoding="utf-8"))
        return payload if isinstance(payload, dict) and payload.get("report_ready") else {}
    except Exception:
        return {}


def _terminal_from_marker(root: Path, current: dict | None = None) -> dict:
    marker = _read_report_marker(root)
    if not marker:
        return current or {}
    state = dict(current or {})
    state.update(marker)
    state["analysis_percent"] = 100.0
    state["report_ready"] = True
    if str(state.get("status") or "") not in {"complete", "partial"}:
        state["status"] = "partial"
    return state


def _publish_report_first(match_id: int, root: Path) -> dict:
    """Persist a truthful report using only evidence already obtained live."""
    existing = _read_report_marker(root)
    if existing:
        return _terminal_from_marker(root, _read_state(root))

    state = v14._publish_fallback_report(
        match_id,
        str(root),
        "V16 report-first checkpoint: publication before optional heavy verification",
    )
    if not state:
        return {}
    state.update({
        "status": "partial",
        "analysis_percent": 100.0,
        "read_percent": 100.0,
        "phase": "rapport disponible immédiatement · enrichissement IA en arrière-plan",
        "redirect": f"/matches/{match_id}/analysis/result",
        "finalization_engine": "report-first-v16",
        "report_quality": "published_progressive_evidence",
        "report_ready": True,
        "retry_available": False,
        "enrichment_status": "queued",
        "media_status": "queued",
        "v16_report_published_at": time.time(),
    })
    _write_state(root, state)
    try:
        _clear_start_marker(root)
    except Exception:
        pass
    try:
        v14._close_finalize_marker(match_id, str(root))
    except Exception:
        pass

    # Report publication, not the later verifier, closes the user-facing job.
    # A partial report is terminal but remains labelled partial so evidence
    # quality is never confused with processing completion.
    state = _read_state(root)
    # Capture d'une partie YouTube : retour sur la liste des parties (enchaînement vers la suivante, P2-23).
    anchor = "#youtubeParts" if state.get("youtube_part") else ""
    state.update({
        "status": "partial",
        "analysis_percent": 100.0,
        "read_percent": 100.0,
        "phase": "rapport disponible immédiatement · enrichissement IA en arrière-plan",
        "redirect": f"/matches/{match_id}/analysis/result{anchor}",
        "finalization_engine": "report-first-v16",
        "report_quality": "published_progressive_evidence",
        "report_ready": True,
        "retry_available": False,
        "enrichment_status": "queued",
        "media_status": "queued",
        "v16_report_published_at": float(state.get("v16_report_published_at") or time.time()),
        "finalization_job_status": "partial",
        "finalization_job_progress": 100,
    })
    _write_state(root, state)
    _write_report_marker(root, state)
    log.info(
        "V16 report-first published match=%s samples=%s retained=%s",
        match_id,
        state.get("visual_samples"),
        state.get("retained_live_frames"),
    )
    return state


def _record_part_analyses(db: Session, match_id: int, root: Path) -> None:
    """Session d'une partie YouTube (``youtube_part`` dans l'état) -> lien vers les dernières analyses du match.

    Appelé après la publication puis après l'enrichissement : le lien suit la dernière analyse produite par la
    session. Sans partie (capture classique), rien n'est écrit.
    """
    state = _read_state(root)
    part = state.get("youtube_part")
    if not part:
        return
    from sqlalchemy import select
    from match_stats_models import MatchCapturePart
    from models import AutonomousAnalysis, VisionAnalysis
    def latest(model, prior_key):
        # Seule une analyse créée APRÈS l'ouverture de la session lui est attribuée (ids croissants) : une
        # session qui n'a rien produit n'hérite jamais de l'analyse d'une autre partie.
        value = db.scalar(select(model.id).where(model.match_id == match_id).order_by(model.id.desc()))
        prior = int(state.get(prior_key) or 0)
        return value if value and value > prior else None
    row = db.scalar(select(MatchCapturePart).where(MatchCapturePart.session_id == root.name))
    if not row:
        number, offset = int(part), float(state.get("youtube_part_offset_s") or 0.0)
        # Liste des parties modifiée pendant la capture : la ligne suit la vidéo capturée (P1-125).
        from match_stats_routes import _youtube_parts
        from services.video import youtube_video_id
        from services.youtube_parts import offsets
        parts = _youtube_parts(db, match_id)
        captured = youtube_video_id(str(state.get("youtube_part_url") or ""))
        if parts and captured and not (number <= len(parts) and parts[number - 1].get("video_id") == captured):
            ids = [p.get("video_id") for p in parts]
            known = offsets(parts)
            if captured in ids:
                index = ids.index(captured)
                number, offset = index + 1, (known[index] if index < len(known) else -1.0)
            else:
                number, offset = 0, -1.0  # vidéo retirée de la liste entre-temps : capture détachée
        row = MatchCapturePart(match_id=match_id, session_id=root.name, part=number, offset_s=offset)
        db.add(row)
    # Ligne existante : partie et décalage ne sont plus réécrits depuis l'état de session (P1-125) — la liste
    # des parties a pu être modifiée entre-temps et la ligne recalée par ``_remap_capture_parts``.
    row.vision_id = latest(VisionAnalysis, "youtube_part_prior_vision_id")
    row.autonomous_id = latest(AutonomousAnalysis, "youtube_part_prior_autonomous_id")
    from datetime import datetime, timezone
    row.updated_at = datetime.now(timezone.utc)
    db.commit()


def _record_part_analyses_safely(match_id: int, root: Path) -> None:
    db = SessionLocal()
    try:
        _record_part_analyses(db, match_id, root)
    except Exception:
        db.rollback()
        log.exception("P2-18: lien partie/analyses non enregistré match=%s", match_id)
    finally:
        db.close()


def _verify_after_publish(
    match_id: int,
    root_value: str,
    start: float,
    total_duration: float,
    rate: float,
    segments: int,
) -> None:
    """Upgrade the already-published report without touching its availability."""
    root = Path(root_value)
    db = SessionLocal()
    started = time.monotonic()
    try:
        match = db.get(Match, match_id)
        if not match or not root.is_dir():
            return
        state = _terminal_from_marker(root, _read_state(root))
        coverage = live_frame_coverage(root, state)
        state.update({
            "status": str(state.get("status") or "partial"),
            "analysis_percent": 100.0,
            "report_ready": True,
            "enrichment_status": "running",
            "phase": "rapport disponible · vérification enrichie en arrière-plan",
        })
        _write_state(root, state)
        _write_report_marker(root, state)

        if coverage.get("eligible"):
            result = run_live_frame_analysis(
                db,
                match,
                root,
                source_start_second=start,
                source_duration_seconds=total_duration,
                playback_rate=rate,
                parallel_segments=segments,
                visual_samples=v14.V14_LIVE_VISUAL_SAMPLES,
                ocr_samples=ENRICHMENT_LIVE_OCR_SAMPLES,
            )
            engine = "live-frame-enriched-v16"
            quality = "verified_live_evidence"
        else:
            source_path = root / "capture.webm"
            derived_dir = root / "derived_v16"
            derived_dir.mkdir(parents=True, exist_ok=True)
            # Call through V7, the owner of browser-media analysis behavior, so
            # resilience hooks and regression extensions remain compatible.
            analysis_source, media_info = v14.v7.normalize_browser_capture(
                source_path,
                derived_dir,
                fast_analysis=True,
            )
            mosaic = segments >= 4 and total_duration > start + 30.0
            if mosaic:
                result = v14.v7.run_mosaic_analysis(
                    db,
                    match,
                    analysis_source,
                    source_start_second=start,
                    source_duration_seconds=total_duration,
                    playback_rate=rate,
                    parallel_segments=segments,
                    visual_samples=v14.V14_MOSAIC_VISUAL_SAMPLES,
                    ocr_samples=ENRICHMENT_VIDEO_OCR_SAMPLES,
                )
            else:
                encoded_offset = (_FAST_CAPTURE_SENTINEL + start) if rate >= 1.75 else start
                result = v14.v7.run_rapid_analysis(
                    db,
                    match,
                    analysis_source,
                    derived_dir,
                    include_audio=False,
                    visual_samples=v14.V14_VIDEO_VISUAL_SAMPLES,
                    ocr_samples=ENRICHMENT_VIDEO_OCR_SAMPLES,
                    source_kind="browser_capture",
                    persist_visual_artifacts=False,
                    time_offset_seconds=encoded_offset,
                )
            engine = "sparse-video-enriched-v16"
            quality = "verified_sparse_video"
            state = _terminal_from_marker(root, _read_state(root))
            state["media_normalization"] = media_info.get("normalization", "unknown")
            _write_state(root, state)

        db.commit()
        summary = result.get("summary", {}) or {}
        # Finishing the worker does not establish exhaustive sporting coverage.
        outcome = summary.get("analysis_outcome") or ("partial" if summary.get("scoreboard_observations") else "no_measurements")
        elapsed = time.monotonic() - started
        state = _terminal_from_marker(root, _read_state(root))
        state.update({
            "status": "partial",
            "analysis_percent": 100.0,
            "read_percent": 100.0,
            "report_ready": True,
            "phase": "analyse partielle disponible" if outcome == "partial" else "analyse sans mesures sportives",
            "redirect": f"/matches/{match_id}/analysis/result",
            "finalization_engine": engine,
            "report_quality": outcome,
            "enrichment_status": "complete",
            "enrichment_elapsed_seconds": round(elapsed, 2),
            "visual_samples": int(summary.get("visual_samples") or state.get("visual_samples") or 0),
            "scoreboard_observations": int(summary.get("scoreboard_observations") or 0),
            "retained_live_frames": int(summary.get("retained_live_frames") or coverage.get("records") or state.get("retained_live_frames") or 0),
        })
        _write_state(root, state)
        _write_report_marker(root, state)
        match.status = "browser_capture_analyzed_partial"
        db.commit()
        _record_part_analyses_safely(match_id, root)
        log.info("V16 enrichment complete match=%s engine=%s elapsed=%.2fs", match_id, engine, elapsed)
    except Exception as exc:
        try:
            db.rollback()
        except Exception:
            pass
        state = _terminal_from_marker(root, _read_state(root))
        if state:
            state.update({
                "status": "partial",
                "analysis_percent": 100.0,
                "report_ready": True,
                "phase": "rapport disponible · enrichissement secondaire indisponible",
                "enrichment_status": "failed",
                "enrichment_warning": str(exc)[:240],
            })
            _write_state(root, state)
            _write_report_marker(root, state)

        # A verifier is secondary once the V16 report marker exists. Some legacy
        # analysis functions mark the match failed before raising; restore the
        # published lifecycle state so history/library surfaces do not contradict
        # the report that is already available to the user.
        try:
            published_match = db.get(Match, match_id)
            if published_match:
                published_match.status = "browser_capture_analyzed"
                db.commit()
        except Exception:
            try:
                db.rollback()
            except Exception:
                pass
        log.exception("V16 enrichment failed after report publication match=%s", match_id)
    finally:
        db.close()


def _patch_report_first_ui(html: str, match_id: int) -> str:
    needle = "if(payload.accepted){const done=await waitForFinalReport(payload);"
    if needle not in html:
        return html
    immediate = (
        "if(payload.accepted&&payload.report_ready){clearInterval(statusTick);statusTick=null;"
        "analysisPercent=100;setBars(100,100,'Lecture complète','Rapport disponible · enrichissement en arrière-plan');"
        "setStatus('Analyse publiée. Ouverture immédiate du rapport…');"
        f"setTimeout(()=>location.href=payload.redirect||'/matches/{match_id}/analysis/result',120);return;}}"
        "if(payload.accepted){const done=await waitForFinalReport(payload);"
    )
    return html.replace(needle, immediate, 1)


def _youtube_part_choice(db: Session, match: Match, raw) -> dict | None:
    """``?partie=n`` d'un match en plusieurs liens YouTube (P2-18 a) -> {part, url, offset_s} ; None si absent.

    Partie inconnue = 404 ; décalage inconnu (une partie précédente n'a pas encore de durée relevée par le
    lecteur) = 409 : aucun instant global n'est deviné.
    """
    if raw in (None, "", 0, "0"):
        return None
    try:
        number = int(str(raw))
    except ValueError:
        raise HTTPException(status_code=400, detail="partie illisible (1, 2, 3…)")
    from match_stats_routes import _youtube_parts
    from services.youtube_parts import offsets
    parts = _youtube_parts(db, match.id)
    if number < 1 or number > len(parts):
        raise HTTPException(status_code=404, detail=f"partie {number} inconnue ({len(parts)} lien(s) YouTube enregistré(s))")
    known = offsets(parts)
    if number > len(known):
        raise HTTPException(status_code=409, detail=(
            f"Début de la partie {number} inconnu : ouvrez d'abord chaque partie précédente dans la page de codage, "
            "ou terminez sa capture, pour que le lecteur YouTube relève sa durée."))
    return {"part": number, "url": parts[number - 1]["url"], "offset_s": float(known[number - 1])}


def _patch_duration_field(html: str, extra: str = "") -> str:
    """Envoie la durée ENTIÈRE de la vidéo lue par le lecteur (``d``, P1-126), distincte de la plage analysée
    (``sourceDuration`` est bornée par une fin de portée manuelle) : c'est elle qui cale la chronologie."""
    needle = "const f=new FormData();f.append('source_start_second',String(sourceStart));"
    html = html.replace(needle, needle.replace("const f=new FormData();",
                        "const f=new FormData();" + extra +
                        "f.append('youtube_part_duration',String(window.__ytPartDuration||0));"), 1)
    return html.replace("if(d>sourceStart+30){", "if(d>0)window.__ytPartDuration=d;if(d>sourceStart+30){", 1)


def _single_youtube_link(db: Session, match: Match) -> bool:
    """P2-221 : match enregistré par UN lien YouTube (sans fichier importé ni liste de plusieurs liens)."""
    if getattr(match, "video_path", None):
        return False
    from match_stats_routes import _youtube_parts
    from services.video import youtube_video_id
    return len(_youtube_parts(db, match.id)) <= 1 and bool(youtube_video_id(getattr(match, "video_url", "") or ""))


def _note_single_link_duration(db: Session, match: Match, owner_id: int, duration) -> None:
    """P2-221 : durée du lien YouTube unique lue par le lecteur de la capture (comme « Coder le match »), notée
    seulement si elle était inconnue (jamais écrasée), sous forme de liste d'une seule partie."""
    try:
        from datetime import datetime, timezone
        from match_stats_models import MatchYoutubeParts
        from match_stats_routes import _youtube_row
        from services import youtube_parts
        from services.video import youtube_video_id
        seconds = youtube_parts.valid_duration(duration)
        if seconds is None or not _single_youtube_link(db, match):
            return
        row = _youtube_row(db, match.id)
        parts = youtube_parts.loads(row.parts_json) if row else []
        if parts and parts[0].get("duration_s"):
            return
        if not parts:
            parts = [{"url": match.video_url, "video_id": youtube_video_id(match.video_url), "duration_s": None}]
        parts[0]["duration_s"] = seconds
        if row is None:
            row = MatchYoutubeParts(match_id=match.id, owner_id=owner_id)
            db.add(row)
        row.parts_json = youtube_parts.dumps(parts)
        row.updated_at = datetime.now(timezone.utc)
        db.commit()
    except Exception:
        db.rollback()


def _patch_youtube_part(html: str, choice: dict) -> str:
    url_js = json.dumps(choice["url"]).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    html = re.sub(r'const rawVideoUrl\s*=\s*"(?:[^"\\]|\\.)*";', lambda _: f"const rawVideoUrl = {url_js};", html, count=1)
    html = re.sub(r'(id="openReplay"[^>]*?href=")[^"]*(")',
                  lambda m: m.group(1) + _html_escape(choice["url"], quote=True) + m.group(2), html, count=1)
    html = _patch_duration_field(html, f"f.append('youtube_part','{int(choice['part'])}');")
    banner = (f'<div id="youtubePartCapture" role="status" style="margin:10px 0;padding:10px 14px;border-radius:10px;'
              f'border:1px solid #f59e0b">Capture de la partie {int(choice["part"])} — début à '
              f'{int(choice["offset_s"]) // 60}:{int(choice["offset_s"]) % 60:02d} dans la chronologie du match.</div>')
    return html.replace("<main", banner + "<main", 1) if "<main" in html else html.replace("<body>", "<body>" + banner, 1)


def turbo_browser_capture_page(match_id: int, request: Request, db: Session = Depends(get_db)):
    _, match = _owned_match(match_id, request, db)
    try:
        choice = _youtube_part_choice(db, match, request.query_params.get("partie"))
    except HTTPException as exc:  # P2-1224 : navigateur = page lisible (pas de JSON brut, pas « dossier indisponible ») ; même statut
        if "text/html" not in (request.headers.get("accept") or ""):
            raise
        return _part_refused_page(match, exc)
    response = _v15_page(match_id=match_id, request=request, db=db)
    html = _patch_report_first_ui(bytes(response.body).decode("utf-8"), match_id)
    if choice:
        html = _patch_youtube_part(html, choice)
        if not request.query_params.get("scope_start"):
            html = _patch_part_start(html, choice["url"], match.video_url)
    elif _single_youtube_link(db, match):
        html = _patch_duration_field(html)
    else:
        html = _patch_multi_link_warning(db, match, html)
    return HTMLResponse(html, status_code=response.status_code)


def _part_refused_page(match: Match, exc: HTTPException) -> HTMLResponse:
    """P2-1224 : ``?partie=n`` refusée (partie inconnue, début non calé, numéro illisible) : le match existe, la page le dit
    et renvoie vers la liste des parties, au lieu d'un JSON brut (409) ou de « Dossier de match indisponible » (404)."""
    mid = int(match.id)
    detail = _html_escape(str(exc.detail or "Partie indisponible."))
    body = (f'<!doctype html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,'
            f'initial-scale=1"><title>Partie non capturable</title></head><body style="font-family:system-ui,sans-serif;'
            f'max-width:720px;margin:40px auto;padding:0 16px"><h1>Partie non capturable pour l’instant</h1>'
            f'<p id="youtubePartRefused">{detail}</p><p><a href="/matches/{mid}/analysis/result#youtubeParts">Revenir à la liste '
            f'des parties du match</a> · <a href="/matches/{mid}/codage">Coder le match</a></p></body></html>')
    return HTMLResponse(body, status_code=exc.status_code)


def _patch_multi_link_warning(db: Session, match: Match, html: str) -> str:
    """P2-1224 : capture SANS ``?partie=`` d'un match en plusieurs liens YouTube : elle ne lit que le lien principal et
    n'est rattachée à aucune partie (le rapport ne l'agrège pas) — prévenu avant de lancer, avec le lien par partie."""
    if getattr(match, "video_path", None):
        return html
    from match_stats_routes import _youtube_parts
    count = len(_youtube_parts(db, match.id))
    if count < 2:
        return html
    banner = (f'<div id="youtubeUnlinkedCapture" role="alert" style="margin:10px 0;padding:10px 14px;border-radius:10px;'
              f'border:1px solid #f59e0b">Ce match a {count} liens YouTube : cette capture ne lit que le lien principal et '
              f'n’est rattachée à aucune partie (rapport non recalé sur tout le match). '
              f'<a href="/matches/{int(match.id)}/analysis/browser-capture?partie=1">Capturer partie par partie (partie 1)</a>'
              f' · <a href="/matches/{int(match.id)}/analysis/result#youtubeParts">liste des parties</a></div>')
    return html.replace("<main", banner + "<main", 1) if "<main" in html else html.replace("<body>", "<body>" + banner, 1)


def _patch_part_start(html: str, part_url: str, match_url: str | None) -> str:
    """P1-126 : début de lecture d'une partie = instant de SON lien (``&t=``), pas celui du lien de la partie 1
    (``match.video_url``) que la page de base reprend — sinon la capture de la partie 2 sautait le début."""
    from analysis_product_routes import _source_start_second
    start, base = _source_start_second(part_url), _source_start_second(match_url)
    if abs(start - base) < 1e-6:
        return html
    html = re.sub(r'(<input id="sourceStart"[^>]*?value=")[^"]*(")', lambda m: f"{m.group(1)}{start:.1f}{m.group(2)}",
                  html, count=1)
    return re.sub(r"requestedScopeStart=[0-9.]+", f"requestedScopeStart={start:.3f}", html, count=1)


def _enrichment_running(sessions_root: Path, user, match) -> bool:
    for root in sessions_root.glob(f"u{int(user.id)}_m{int(match.id)}_*"):
        try:
            state = _read_state(root)
        except Exception:
            continue
        started = float(state.get("v12_started_at") or 0.0)
        # Une session orpheline (navigateur fermé) ne bloque pas plus de 2 h.
        if state.get("enrichment_status") == "running" and (not started or time.time() - started < 7200):
            return True
    return False


def _finite_form(value, default: float) -> float:
    """P1-291 : les champs ``float = Form(...)`` acceptent « inf », « Infinity », « nan » (Pydantic). Propagés dans
    la chaîne v4…v15, ils finissaient en ``Infinity`` dans l'état JSON de la session (réponse JSON refusée = erreur
    500) ou en lecture « 100 % » (``min(100, nan)`` vaut 100). Valeur non finie = valeur par défaut."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return float(default)
    return number if math.isfinite(number) else float(default)


def turbo_create_session(
    match_id: int,
    request: Request,
    source_start_second: float = Form(0.0),
    source_duration_seconds: float = Form(0.0),
    playback_rate: float = Form(2.0),
    parallel_segments: int = Form(1),
    scope_mode: str = Form("auto"),
    analysis_scope_start_second: float = Form(0.0),
    analysis_scope_end_second: float = Form(0.0),
    youtube_part_duration: float = Form(0.0),
    youtube_part: int = Form(0),
    db: Session = Depends(get_db),
):
    """Session de capture V15 ; la partie YouTube capturée et son décalage sont notés dans l'état de session."""
    user, match = _owned_match(match_id, request, db)
    source_start_second = _finite_form(source_start_second, 0.0)
    source_duration_seconds = _finite_form(source_duration_seconds, 0.0)
    playback_rate = _finite_form(playback_rate, 2.0)
    analysis_scope_start_second = _finite_form(analysis_scope_start_second, 0.0)
    analysis_scope_end_second = _finite_form(analysis_scope_end_second, 0.0)
    youtube_part_duration = _finite_form(youtube_part_duration, 0.0)
    choice = _youtube_part_choice(db, match, youtube_part)
    previous_status = str(match.status or "")  # P1-2270 : rendu au match si cette capture est refusée à la fin
    if choice and _enrichment_running(_capture_session_dir(user, match, "0" * 32).parent, user, match):
        # Les analyses d'une partie sont reliées par ordre de création : deux enrichissements simultanés
        # pourraient s'attribuer l'analyse de l'autre partie.
        raise HTTPException(status_code=409, detail=(
            "Une capture précédente de ce match est encore en cours d'enrichissement : attendez la fin de son "
            "analyse avant de capturer une autre partie."))
    response = _v15_create_session(
        match_id=match_id,
        request=request,
        source_start_second=source_start_second,
        source_duration_seconds=source_duration_seconds,
        playback_rate=playback_rate,
        parallel_segments=parallel_segments,
        scope_mode=scope_mode,
        analysis_scope_start_second=analysis_scope_start_second,
        analysis_scope_end_second=analysis_scope_end_second,
        db=db,
    )
    _note_previous_status(user, match, response, previous_status)
    if not choice:
        if youtube_part_duration and youtube_part_duration > 0 and getattr(response, "status_code", 200) < 400:
            _note_single_link_duration(db, match, user.id, youtube_part_duration)
        return response
    payload = _body(response)
    session_id = str(payload.get("session_id") or "")
    if not session_id:
        return response
    root = _capture_session_dir(user, match, session_id)
    state = _read_state(root)
    from sqlalchemy import func, select
    from models import AutonomousAnalysis, VisionAnalysis
    prior = lambda model: int(db.scalar(select(func.max(model.id)).where(model.match_id == match.id)) or 0)
    state.update({"youtube_part": choice["part"], "youtube_part_offset_s": choice["offset_s"],
                  "youtube_part_url": choice["url"],
                  "youtube_part_prior_vision_id": prior(VisionAnalysis),
                  "youtube_part_prior_autonomous_id": prior(AutonomousAnalysis)})
    _write_state(root, state)
    # P1-126 : seule la durée entière lue par le lecteur cale la partie suivante. ``source_duration_seconds``
    # est la FIN de la plage analysée (bornée par une portée manuelle) : utilisée seulement par une ancienne
    # page sans ce champ, et jamais si une portée manuelle a été demandée.
    if youtube_part_duration and youtube_part_duration > 0:
        _note_part_duration(db, match, choice["part"], youtube_part_duration)
    elif str(scope_mode or "auto").lower() != "manual" and not (analysis_scope_end_second or 0) > 0:
        _note_part_duration(db, match, choice["part"], source_duration_seconds)
    return JSONResponse({**payload, "youtube_part": choice["part"], "youtube_part_offset_s": choice["offset_s"]})


_CAPTURE_BUSY_STATUSES = {"browser_capture_running", "browser_capture_finalizing"}


def _note_previous_status(user, match: Match, response, previous_status: str) -> None:
    """P1-2270 : statut du match AVANT cette session de capture, noté dans l'état de session.

    La création d'une session met le match en « browser_capture_running ». Une fin de capture refusée (capture trop
    courte : mauvais onglet partagé, lecture non démarrée, arrêt immédiat ; vidéo de capture absente) laissait ce
    statut : la page résultat annonçait « Rapport en cours de publication … se réactualise automatiquement » sans
    fin, alors que le rapport d'une capture précédente était là. Le statut noté est rendu au match (voir
    ``_restore_status_after_refused_finish``)."""
    try:
        if getattr(response, "status_code", 200) >= 400:
            return
        session_id = str(_body(response).get("session_id") or "")
        if not session_id:
            return
        root = _capture_session_dir(user, match, session_id)
        state = _read_state(root)
        state["previous_match_status"] = previous_status
        _write_state(root, state)
    except Exception:
        log.debug("statut précédent non noté", exc_info=True)


def _restore_status_after_refused_finish(db: Session, match_id: int, request: Request, session_id: str) -> None:
    """P1-2270 : fin de capture refusée (rien n'est publié) : le match reprend le statut qu'il avait avant cette
    session (rapport d'une capture précédente, lien seul…) ; sans statut noté (ancienne session), « échec de
    capture » plutôt qu'une publication annoncée qui n'arrivera jamais. Une autre capture en cours (statut
    précédent déjà « en cours ») n'est pas touchée."""
    try:
        db.rollback()
        user, match = _owned_match(match_id, request, db)
        if match.status != "browser_capture_running":
            return
        root = _capture_session_dir(user, match, session_id)
        state = _read_state(root) if root.is_dir() else {}
        if str(state.get("previous_match_status") or "") in _CAPTURE_BUSY_STATUSES:
            return   # une autre capture tournait déjà quand cette session a été ouverte
        if "previous_match_status" in state:
            match.status = str(state.get("previous_match_status") or "") or None
        elif state:
            match.status = "browser_capture_failed"
        else:
            return
        db.commit()
    except Exception:
        db.rollback()
        log.debug("statut du match non rétabli après une fin de capture refusée", exc_info=True)


def _note_part_duration(db: Session, match: Match, part: int, duration) -> None:
    """Durée de la partie lue par le lecteur YouTube de la page de capture (``getDuration``, comme la page de
    codage) : notée seulement si elle était inconnue — une durée déjà relevée n'est jamais écrasée. Elle cale
    le début de la partie suivante, qui devient capturable sans passer par la page de codage."""
    try:
        from datetime import datetime, timezone
        from match_stats_routes import _youtube_row
        from services import youtube_parts
        seconds = youtube_parts.valid_duration(duration)
        row = _youtube_row(db, match.id)
        if seconds is None or row is None:
            return
        parts = youtube_parts.loads(row.parts_json)
        if not (1 <= part <= len(parts)) or parts[part - 1].get("duration_s"):
            return
        parts[part - 1]["duration_s"] = seconds
        row.parts_json = youtube_parts.dumps(parts)
        row.updated_at = datetime.now(timezone.utc)
        db.commit()
    except Exception:
        db.rollback()


def _finish_payload(match_id: int, session_id: str, progress: dict) -> dict:
    return {
        "ok": True,
        "accepted": True,
        "report_ready": True,
        "analysis_percent": 100.0,
        "status": progress.get("status", "partial"),
        "redirect": progress.get("redirect") or f"/matches/{match_id}/analysis/result",
        "status_url": f"/matches/{match_id}/analysis/browser-capture/status?session_id={session_id}",
        "finalization_engine": progress.get("finalization_engine") or "report-first-v16",
        "report_quality": progress.get("report_quality") or "published_progressive_evidence",
        "enrichment_status": progress.get("enrichment_status") or "queued",
        # Compatibility metadata; unlike earlier versions these are not waits.
        "non_blocking": True,
        "fast_finalization": True,
        "max_wait_before_rescue_seconds": 0.0,
    }


def turbo_finish_capture(
    match_id: int,
    request: Request,
    background_tasks: BackgroundTasks,
    session_id: str = Form(...),
    source_start_second: float = Form(0.0),
    source_duration_seconds: float = Form(0.0),
    playback_rate: float = Form(1.0),
    parallel_segments: int = Form(1),
    scope_mode: str = Form("auto"),
    analysis_scope_start_second: float = Form(0.0),
    analysis_scope_end_second: float = Form(0.0),
    client_read_percent: float = Form(100.0),
    client_finish_reason: str = Form("normal"),
    db: Session = Depends(get_db),
):
    # P2-345 : la fin de capture (publication dans la requête + tâches de fond) compte comme travail en cours sur le
    # match : sa suppression est refusée (409) tant qu'elle n'est pas terminée ; match en cours de suppression = 404.
    from services import match_activity
    token = match_activity.hold(match_id)
    if token is None:
        raise HTTPException(status_code=404, detail="Match introuvable.")
    try:
        return _finish_capture_held(
            match_id, request, background_tasks, session_id, source_start_second, source_duration_seconds,
            playback_rate, parallel_segments, scope_mode, analysis_scope_start_second, analysis_scope_end_second,
            client_read_percent, client_finish_reason, db,
        )
    except HTTPException as exc:
        if exc.status_code in (404, 422):  # P1-2270 : capture trop courte ou absente, rien n'est publié
            _restore_status_after_refused_finish(db, match_id, request, session_id)
        raise
    finally:
        match_activity.release(match_id, token)


def _finish_capture_held(
    match_id, request, background_tasks, session_id, source_start_second, source_duration_seconds, playback_rate,
    parallel_segments, scope_mode, analysis_scope_start_second, analysis_scope_end_second, client_read_percent,
    client_finish_reason, db,
):
    user, match = _owned_match(match_id, request, db)
    source_start_second = _finite_form(source_start_second, 0.0)
    source_duration_seconds = _finite_form(source_duration_seconds, 0.0)
    playback_rate = _finite_form(playback_rate, 1.0)
    analysis_scope_start_second = _finite_form(analysis_scope_start_second, 0.0)
    analysis_scope_end_second = _finite_form(analysis_scope_end_second, 0.0)
    client_read_percent = _finite_form(client_read_percent, 0.0)  # lecture inconnue ≠ lecture complète
    root = _capture_session_dir(user, match, session_id)
    # P1-353 : deux « Terminer » simultanés (double clic, nouvel envoi après coupure réseau) publiaient deux rapports
    # (deux VisionAnalysis / AutonomousAnalysis) et mettaient en file deux fois la vérification, les actions IA et
    # l'enrichissement. Un seul fin de capture par session : le second attend puis renvoie le rapport déjà publié.
    with _finish_lock(root):
        return _finish_capture_locked(
            match_id, request, background_tasks, db, root, session_id,
            source_start_second, source_duration_seconds, playback_rate, parallel_segments, scope_mode,
            analysis_scope_start_second, analysis_scope_end_second, client_read_percent, client_finish_reason,
        )


_FINISH_LOCKS: dict[str, threading.Lock] = {}
_FINISH_LOCKS_GUARD = threading.Lock()


def _finish_lock(root: Path) -> threading.Lock:
    key = str(Path(root).resolve())
    with _FINISH_LOCKS_GUARD:
        if len(_FINISH_LOCKS) > 512:   # borne mémoire : on oublie les verrous libres des sessions terminées
            for k in [k for k, lock in _FINISH_LOCKS.items() if not lock.locked()]:
                _FINISH_LOCKS.pop(k, None)
        return _FINISH_LOCKS.setdefault(key, threading.Lock())


def _finish_capture_locked(
    match_id, request, background_tasks, db, root, session_id,
    source_start_second, source_duration_seconds, playback_rate, parallel_segments, scope_mode,
    analysis_scope_start_second, analysis_scope_end_second, client_read_percent, client_finish_reason,
):
    existing = _read_report_marker(root) if root.is_dir() else {}
    if existing:
        progress = _terminal_from_marker(root, _read_state(root))
        return JSONResponse(_finish_payload(match_id, session_id, progress))

    # Reuse every V15 validation/scope check, but discard its heavy V14 tasks.
    shadow_tasks = BackgroundTasks()
    response = _v15_finish(
        match_id=match_id,
        request=request,
        background_tasks=shadow_tasks,
        session_id=session_id,
        source_start_second=source_start_second,
        source_duration_seconds=source_duration_seconds,
        playback_rate=playback_rate,
        parallel_segments=parallel_segments,
        scope_mode=scope_mode,
        analysis_scope_start_second=analysis_scope_start_second,
        analysis_scope_end_second=analysis_scope_end_second,
        client_read_percent=client_read_percent,
        client_finish_reason=client_finish_reason,
        db=db,
    )
    payload = _body(response)
    if not payload.get("accepted"):
        return response

    state = _read_state(root)
    start = max(0.0, float(state.get("source_start_second") or source_start_second or 0.0))
    total_duration = max(0.0, float(state.get("source_duration_seconds") or source_duration_seconds or 0.0))
    rate = max(1.0, min(4.0, float(state.get("playback_rate") or playback_rate or 1.0)))
    raw_segments = int(state.get("parallel_segments") or parallel_segments or 1)
    segments = 4 if raw_segments >= 4 else (2 if raw_segments >= 2 else 1)

    published = _publish_report_first(match_id, root)
    if not published:
        # Explicit failure is preferable to another invisible 89% wait.
        return JSONResponse(
            {"ok": False, "accepted": False, "error": "Le rapport initial n'a pas pu être publié."},
            status_code=500,
        )

    _record_part_analyses_safely(match_id, root)
    from services.match_activity import tracked
    background_tasks.add_task(tracked(match_id, complete_published_capture), match_id, str(root), start, total_duration,
                              rate, segments)
    return JSONResponse(_finish_payload(match_id, session_id, published))


def complete_published_capture(match_id: int, root_value: str, start: float, total_duration: float, rate: float,
                               segments: int) -> None:
    """Après la publication du rapport : vérification des images, actions IA, extraits. P1-851 : fiche sur le disque
    pendant tout le travail, repris si le serveur redémarre avant la fin (avant : lecture vérifiée du score perdue)."""
    from analysis_product_routes import UPLOAD_DIR
    from services.analysis_resume import tracked as sheet
    from services.capture_report_progress import in_analysis_slot
    from video_action_routes import run_capture_actions
    with sheet(UPLOAD_DIR, match_id, match_id, "capture", root=root_value, start=start, total_duration=total_duration,
               rate=rate, segments=segments):
        if _read_report_marker(Path(root_value)).get("enrichment_status", "queued") in {"queued", "running"}:  # pas déjà faite
            in_analysis_slot(root_value, _verify_after_publish)(match_id, root_value, start, total_duration, rate, segments)
        run_capture_actions(match_id, root_value)
        in_analysis_slot(root_value, v14._enrich_after_report)(match_id, root_value)


def turbo_capture_status(match_id: int, request: Request, session_id: str, db: Session = Depends(get_db)):
    user, match = _owned_match(match_id, request, db)
    root = _capture_session_dir(user, match, session_id)
    if root.is_dir():
        marker = _read_report_marker(root)
        if marker:
            # The marker is authoritative even if a late writer regressed progress.json.
            raw = _read_state(root)
            state = _terminal_from_marker(root, raw)
            if str(raw.get("status") or "") not in {"complete", "partial"} or float(raw.get("analysis_percent") or 0.0) < 100.0:
                _write_state(root, state)
            return JSONResponse({"ok": True, "progress": state})
    return _v15_status(match_id=match_id, request=request, session_id=session_id, db=db)
