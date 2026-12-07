"""Resilient browser-capture surface for real URL video analysis.

V4 deliberately does not preload a user-supplied player roster. Cap numbers and
player identity remain unknown until the video pipeline has visual evidence.
It also preserves a core Vision report when optional deep-sequence generation
fails after the main analysis has already completed.
"""
from __future__ import annotations

import logging
import shutil

from fastapi import Depends, Form, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from db import get_db
from analysis_product_routes import (
    EVIDENCE_DIR,
    UPLOAD_DIR,
    TEMPLATES,
    _capture_session_dir,
    _owned_match,
    _source_start_second,
)
from capture_turbo_routes import (
    _FAST_CAPTURE_SENTINEL,
    _read_state,
    _write_state,
    turbo_append_chunk,
    turbo_capture_status,
    turbo_create_session,
    turbo_progress_frame,
)
from services.browser_capture_media import normalize_browser_capture
from services.deep_analysis_sequences import materialize_deep_sequence_pack
from services.mosaic_match_analysis import run_mosaic_analysis
from services.rapid_match_analysis import RapidAnalysisError, run_rapid_analysis

log = logging.getLogger("aquametric.browser_capture")


def turbo_browser_capture_page(match_id: int, request: Request, db: Session = Depends(get_db)):
    user, match = _owned_match(match_id, request, db)
    if not match.video_url:
        raise HTTPException(status_code=400, detail="Ce mode de capture demande un lien vidéo (YouTube ou http/https).")
    scope_start = request.query_params.get("scope_start")
    try:
        scope_start_value = max(0.0, float(scope_start)) if scope_start not in (None, "") else _source_start_second(match.video_url)
    except (TypeError, ValueError):
        scope_start_value = _source_start_second(match.video_url)
    try:
        scope_end_value = max(0.0, float(request.query_params.get("scope_end") or 0.0))
    except (TypeError, ValueError):
        scope_end_value = 0.0
    return TEMPLATES.TemplateResponse(
        request,
        "browser_capture_v4.html",
        {
            "request": request,
            "user": user,
            "app_name": "AquaMetric",
            "match": match,
            "source_start_second": scope_start_value,
            "scope_end_second": scope_end_value,
            "scope_mode": (request.query_params.get("scope_mode") or "auto")[:24],
        },
    )


def turbo_finish_capture(
    match_id: int,
    request: Request,
    session_id: str = Form(...),
    source_start_second: float = Form(0.0),
    source_duration_seconds: float = Form(0.0),
    playback_rate: float = Form(1.0),
    parallel_segments: int = Form(1),
    db: Session = Depends(get_db),
):
    user, match = _owned_match(match_id, request, db)
    root = _capture_session_dir(user, match, session_id)
    source_path = root / "capture.webm"
    if not root.is_dir() or not source_path.exists():
        raise HTTPException(status_code=404, detail="Session de capture expirée ou introuvable : relancer la capture depuis la page du match.")
    if source_path.stat().st_size < 64 * 1024:
        shutil.rmtree(root, ignore_errors=True)
        match.status = "browser_capture_failed"
        db.commit()
        raise HTTPException(status_code=422, detail="Capture trop courte : aucune image vidéo exploitable reçue (vérifier que l’onglet de la vidéo est bien partagé et que la lecture a démarré).")

    state = _read_state(root)
    start = max(0.0, float(state.get("source_start_second") or source_start_second or 0.0))
    total_duration = max(0.0, float(state.get("source_duration_seconds") or source_duration_seconds or 0.0))
    rate = max(1.0, min(4.0, float(state.get("playback_rate") or playback_rate or 1.0)))
    segments = int(state.get("parallel_segments") or parallel_segments or 1)
    segments = 4 if segments >= 4 else (2 if segments >= 2 else 1)
    state.update({
        "phase": "normalisation de la capture navigateur",
        "analysis_percent": 88.0,
        "read_percent": 100.0,
        "status": "finalizing",
    })
    _write_state(root, state)

    derived_dir = root / "derived"
    derived_dir.mkdir(parents=True, exist_ok=True)
    core_complete = False
    cleanup_capture = False
    media_info = {}
    try:
        analysis_source, media_info = normalize_browser_capture(source_path, derived_dir)
        state = _read_state(root)
        state.update({
            "phase": "capture normalisée · analyse Vision/OCR complète",
            "media_normalization": media_info.get("normalization", "unknown"),
            "capture_media_duration_seconds": round(float(media_info.get("duration") or 0.0), 3),
            "capture_media_width": int(media_info.get("width") or 0),
            "capture_media_height": int(media_info.get("height") or 0),
        })
        _write_state(root, state)

        if segments >= 4 and total_duration > start + 30.0:
            result = run_mosaic_analysis(
                db,
                match,
                analysis_source,
                source_start_second=start,
                source_duration_seconds=total_duration,
                playback_rate=rate,
                parallel_segments=segments,
                visual_samples=360,
                ocr_samples=112,
            )
        else:
            encoded_offset = (_FAST_CAPTURE_SENTINEL + start) if rate >= 1.75 else start
            result = run_rapid_analysis(
                db,
                match,
                analysis_source,
                derived_dir,
                include_audio=False,
                visual_samples=320,
                ocr_samples=96,
                source_kind="browser_capture",
                persist_visual_artifacts=False,
                time_offset_seconds=encoded_offset,
            )

        core_complete = True
        match.status = "browser_capture_analyzed"
        db.commit()

        state = _read_state(root)
        state.update({"phase": "séquences et synthèse tactique", "analysis_percent": 96.0})
        _write_state(root, state)

        enrichment_warning = ""
        try:
            materialize_deep_sequence_pack(
                db,
                match,
                UPLOAD_DIR,
                EVIDENCE_DIR,
                max_targets=72,
                max_clips=0,
                max_image_targets=0,
            )
        except Exception as exc:
            enrichment_warning = f"Séquences avancées non finalisées: {exc}"
            match.status = "browser_capture_analyzed_partial"
            db.commit()

        summary = result.get("summary", {}) or {}
        state = _read_state(root)
        state.update({
            "phase": "rapport prêt" if not enrichment_warning else "rapport Vision prêt · enrichissement partiel",
            "analysis_percent": 100.0,
            "read_percent": 100.0,
            "status": "complete" if not enrichment_warning else "partial",
        })
        if enrichment_warning:
            state["warning"] = enrichment_warning
        _write_state(root, state)
        cleanup_capture = True
        return JSONResponse({
            "ok": True,
            "partial": bool(enrichment_warning),
            "warning": enrichment_warning,
            "visual_samples": int(summary.get("visual_samples") or 0),
            "scoreboard_observations": int(summary.get("scoreboard_observations") or 0),
            "candidates": len(result.get("candidates", []) or []),
            "parallel_segments": int(summary.get("parallel_segments") or segments),
            "playback_rate": float(summary.get("playback_rate") or rate),
            "capture_duration_minutes": float(summary.get("capture_duration_minutes") or 0.0),
            "source_time_offset_seconds": float(summary.get("source_time_offset_seconds") or start),
            "media_normalization": media_info.get("normalization", "unknown"),
            "redirect": f"/matches/{match.id}/analysis/result",
        })
    except RapidAnalysisError as exc:
        match.status = "browser_capture_failed"
        db.commit()
        state = _read_state(root)
        state.update({
            "phase": "échec de l’analyse Vision · capture conservée pour nouvelle consolidation",
            "status": "failed",
            "error": str(exc),
            "retry_available": True,
            "media_normalization": media_info.get("normalization", "unknown"),
        })
        _write_state(root, state)
        log.exception(
            "browser capture core analysis failed match=%s session=%s bytes=%s normalization=%s detail=%s",
            match.id, session_id, source_path.stat().st_size if source_path.exists() else 0,
            media_info.get("normalization", "unknown"), str(exc),
        )
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        if core_complete:
            match.status = "browser_capture_analyzed_partial"
            db.commit()
            cleanup_capture = True
            return JSONResponse({
                "ok": True,
                "partial": True,
                "warning": f"Rapport Vision conservé malgré une erreur secondaire: {exc}",
                "redirect": f"/matches/{match.id}/analysis/result",
            })
        match.status = "browser_capture_failed"
        db.commit()
        state = _read_state(root)
        state.update({
            "phase": "échec de l’analyse Vision · capture conservée pour nouvelle consolidation",
            "status": "failed",
            "error": str(exc),
            "retry_available": True,
        })
        _write_state(root, state)
        log.exception("unexpected browser capture failure match=%s session=%s", match.id, session_id)
        raise HTTPException(status_code=422, detail=f"Échec de l'analyse vidéo principale : {exc}") from exc
    finally:
        if cleanup_capture:
            shutil.rmtree(root, ignore_errors=True)
