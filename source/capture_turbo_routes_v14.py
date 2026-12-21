"""V14 browser capture: fast, bounded and always-terminal finalization.

The preferred path reuses JPEG evidence decoded during playback. If those live
frames are missing, V14 performs only a sparse, explicitly budgeted video pass
instead of V10's larger verification scan. Any decoder/OCR/finalizer failure is
converted into a truthful evidence-limited terminal report. Processing reaching
100% means the lifecycle is finished; evidence confidence remains separate.

Since P3-1 (i), this module also contains the former V13 layer (code moved as
is): live JPEG frames are timestamped during playback and, when coverage is
sufficient, the final pass reuses them (``_core_fast_finalize_job``) instead of
rescanning the full WebM; sparse sessions fall back to V10's video finalizer.
The V13 finish handler is kept as ``_v13_finish`` and wrapped by V14's.

Since P3-1 (k), it also contains the former V12 layer (itself holding V11),
code moved as is: post-/finish fetch watchdog and History marker
(``_finalize_marker`` / ``_close_finalize_marker``), browser and server end
guards (``_end_guard_decision``). The V12 status handler is kept as
``_v12_status`` (the V11/V12 finish handlers, unused since V13, were removed); the V12 page and session handlers keep their
public names ``turbo_browser_capture_page`` / ``turbo_create_session``.

Since P3-1 (m), it also contains the former V10 layer (code moved as is): adaptive YouTube warmup, bounded final
verification budget (``_final_scan_budget``) and the video finalizer ``_fast_finalize_capture_job``. Its handlers are
kept as ``_v10_page`` / ``_v10_status`` / ``_v10_progress_frame``; V10's finish handler (unused since V13) was removed.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
import time

from fastapi import BackgroundTasks, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

import capture_turbo_routes_v7 as v7  # noqa: F401  (lu comme ``v7.x`` : points de remplacement des tests)
from analysis_product_routes import EVIDENCE_DIR, UPLOAD_DIR, _capture_session_dir, _owned_match
from capture_turbo_routes_v7 import turbo_append_chunk as _v7_append_chunk  # ex-V10 (P3-1 m)
from capture_turbo_routes_v7 import turbo_browser_capture_page as _v7_page
from capture_turbo_routes_v7 import turbo_create_session as _v7_create_session
from capture_turbo_routes import _FAST_CAPTURE_SENTINEL, _read_state, _write_state
from db import SessionLocal, get_db
from models import AnalysisJob, AutonomousAnalysis, Match, VisionAnalysis
from services.deep_analysis_sequences import materialize_deep_sequence_pack  # noqa: F401  (lu / remplacé par les tests)
from services.live_frame_match_analysis import live_frame_coverage, run_live_frame_analysis
from services.scoreboard_ocr import ocr_available

log = logging.getLogger("aquametric.browser_capture.v14")

V14_FINALIZATION_WATCHDOG_SECONDS = 35.0
V14_LIVE_VISUAL_SAMPLES = 56
V14_LIVE_OCR_SAMPLES = 4
V14_VIDEO_VISUAL_SAMPLES = 32
V14_VIDEO_OCR_SAMPLES = 4
V14_MOSAIC_VISUAL_SAMPLES = 84
V14_MOSAIC_OCR_SAMPLES = 8


# ---- Ex-couche V10 (P3-1 m, passage 213 : fusionnée ici, code déplacé tel quel) ----
# Préchauffage YouTube adaptatif, budget de vérification finale borné (``_final_scan_budget``) et finaliseur vidéo
# ``_fast_finalize_capture_job`` (repli quand les images live ne suffisent pas). Routes V10 renommées
# ``_v10_page`` / ``_v10_status`` / ``_v10_progress_frame`` (enveloppées par celles de V14) ; le /finish de V10,
# masqué depuis V13 et jamais appelé, est retiré.
log10 = logging.getLogger("aquametric.browser_capture.v10")


# --- Ex-couche V9 (P3-1, passage 151 : fusionnée ici, comportement inchangé) -----------------------------------
# - la progression IA en direct ne plafonne plus vers 85 % pendant la lecture des dernières secondes ;
# - la progression finale 90–99 % ne suit qu'une analyse en cours, jamais un job terminé d'une capture antérieure.

def _json_body(response) -> dict:
    try:
        import json
        return json.loads(bytes(response.body).decode("utf-8"))
    except Exception:
        return {}


def _v10_progress_frame(
    match_id: int,
    request: Request,
    session_id: str = Form(...),
    wall_second: float = Form(...),
    frame: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """Keep live progress moving continuously into the async handoff window."""
    response = v7.turbo_progress_frame(
        match_id=match_id,
        request=request,
        session_id=session_id,
        wall_second=wall_second,
        frame=frame,
        db=db,
    )
    payload = _json_body(response)
    progress = payload.get("progress") if isinstance(payload.get("progress"), dict) else None
    if not progress:
        return response

    read = max(0.0, min(100.0, float(progress.get("read_percent") or 0.0)))
    # The previous pre-analysis ceiling yielded ~85.1% at its 99% read cap.
    # This value is still backed only by decoded live frames and stays below the
    # 89% finalization handoff.
    moving = min(87.5, read * 0.884)
    progress["analysis_percent"] = max(float(progress.get("analysis_percent") or 0.0), round(moving, 1))
    if read >= 98.0:
        progress["phase"] = "dernières images live + préparation du dernier fragment"

    user, match = _owned_match(match_id, request, db)
    root = _capture_session_dir(user, match, session_id)
    state = _read_state(root)
    state.update(progress)
    _write_state(root, state)
    return JSONResponse({"ok": True, "progress": progress})


def _v10_status(
    match_id: int,
    request: Request,
    session_id: str,
    db: Session = Depends(get_db),
):
    """Return session progress without inheriting stale jobs from older runs."""
    user, match = _owned_match(match_id, request, db)
    root = _capture_session_dir(user, match, session_id)
    if not root.is_dir():
        return JSONResponse({"ok": False, "status": "finished_or_expired"})
    state = _read_state(root)
    status = str(state.get("status") or "")

    if status in {"queued_finalization", "finalizing"}:
        job = db.scalar(
            select(AnalysisJob)
            .where(AnalysisJob.match_id == match_id)
            .order_by(AnalysisJob.id.desc())
        )
        if job and str(job.status or "") == "running":
            raw = max(0, min(100, int(job.progress or 0)))
            mapped = min(99.0, 92.0 + raw * 0.07)
            state["analysis_percent"] = max(float(state.get("analysis_percent") or 0.0), round(mapped, 1))
            state["phase"] = job.message or state.get("phase") or "Vision/OCR final ciblé"
            state["final_job_progress"] = raw
    if status in {"complete", "partial"}:
        state.setdefault("redirect", f"/matches/{match_id}/analysis/result")
    return JSONResponse({"ok": True, "progress": state})



def _final_scan_budget(state: dict, start: float, total_duration: float, segments: int) -> tuple[int, int, str]:
    """Choose a small verification scan without pretending live samples are final stats.

    The browser already sends decoded JPEG frames throughout playback. When that
    pass is dense, the final video scan only needs to verify the full timeline and
    materialize the canonical VisionAnalysis. Sparse/fallback captures retain a
    larger budget.
    """
    span = max(0.0, float(total_duration or 0.0) - float(start or 0.0))
    progressive = max(
        int(state.get("progressive_samples") or 0),
        int(state.get("saved_live_frames") or 0),
    )
    if progressive >= 80 and segments >= 4:
        return 120, 24, "dense live coverage"
    if progressive >= 40:
        return 132, 28, "live coverage"
    if span and span <= 1800:
        return 136, 28, "short capture"
    return 144, 32, "fallback verification"


def _v10_page(match_id: int, request: Request, db: Session = Depends(get_db)):
    response = _v7_page(match_id=match_id, request=request, db=db)
    html = bytes(response.body).decode("utf-8")

    # Do not pay a fixed startup penalty on a healthy replay. Warm at x1 (not
    # x2), wait until every active YouTube player is ready and stable twice, then
    # rewind to each segment start when recording actually begins. The loop is
    # bounded to ~3 s for slow connections.
    html = html.replace(
        "playPlayers();await new Promise(r=>setTimeout(r,2800));pausePlayers();",
        "playPlayers();for(let i=0;i<parallelSegments;i++){try{if(ytReady[i]&&ytPlayers[i])ytPlayers[i].setPlaybackRate(1)}catch(_){}}let warmGood=0;for(let i=0;i<12;i++){await new Promise(r=>setTimeout(r,250));const allReady=ytReady.slice(0,parallelSegments).every(Boolean);if(allReady&&!embeddedQualityPoor())warmGood++;else warmGood=0;if(i>=3&&warmGood>=2)break;}pausePlayers();",
        1,
    )

    # A quality pause waits for recovery instead of resuming blindly after a
    # fixed delay. It checks embedded player quality, but is capped at 6.5 s so
    # a low-resolution source cannot freeze the analysis.
    html = html.replace(
        "clearTimeout(qualityRetryTimer);qualityRetryTimer=setTimeout(()=>resumeAfterQualityPause(),2200);",
        "clearTimeout(qualityRetryTimer);const retryQuality=()=>{const waited=Date.now()-qualityPauseStarted;if(embeddedQualityPoor()&&waited<6500){qualityRetryTimer=setTimeout(retryQuality,900);return}resumeAfterQualityPause()};qualityRetryTimer=setTimeout(retryQuality,1500);",
        1,
    )
    return HTMLResponse(html)


def _fast_finalize_capture_job(match_id: int, root_value: str, start: float, total_duration: float, rate: float, segments: int) -> None:
    """Finalize quickly while keeping V7's patch/test extension points intact."""
    root = Path(root_value)
    db = SessionLocal()
    try:
        match = db.get(Match, match_id)
        if not match or not root.is_dir():
            return
        source_path = root / "capture.webm"
        derived_dir = root / "derived"
        derived_dir.mkdir(parents=True, exist_ok=True)
        state = _read_state(root)
        visual_samples, ocr_samples, budget_reason = _final_scan_budget(state, start, total_duration, segments)
        state.update({
            "status": "finalizing",
            "analysis_percent": 90.0,
            "phase": "normalisation rapide de la capture",
            "final_visual_budget": visual_samples,
            "final_ocr_budget": ocr_samples,
            "final_budget_reason": budget_reason,
        })
        _write_state(root, state)

        # Call through the V7 module rather than frozen imports. Besides keeping
        # existing resilience hooks compatible, this centralizes media-analysis
        # behavior in the layer that owns it.
        analysis_source, media_info = v7.normalize_browser_capture(source_path, derived_dir, fast_analysis=True)
        state = _read_state(root)
        state.update({
            "analysis_percent": 92.0,
            "phase": f"Vision/OCR final ciblé · {visual_samples} images max · {ocr_samples} OCR max",
            "media_normalization": media_info.get("normalization", "unknown"),
        })
        _write_state(root, state)

        if segments >= 4 and total_duration > start + 30.0:
            result = v7.run_mosaic_analysis(
                db,
                match,
                analysis_source,
                source_start_second=start,
                source_duration_seconds=total_duration,
                playback_rate=rate,
                parallel_segments=segments,
                visual_samples=visual_samples,
                ocr_samples=ocr_samples,
            )
        else:
            encoded_offset = (_FAST_CAPTURE_SENTINEL + start) if rate >= 1.75 else start
            result = v7.run_rapid_analysis(
                db,
                match,
                analysis_source,
                derived_dir,
                include_audio=False,
                visual_samples=visual_samples,
                ocr_samples=ocr_samples,
                source_kind="browser_capture",
                persist_visual_artifacts=False,
                time_offset_seconds=encoded_offset,
            )

        match.status = "browser_capture_analyzed"
        db.commit()
        summary = result.get("summary", {}) or {}
        state = _read_state(root)
        state.update({
            "status": "complete",
            "analysis_percent": 100.0,
            "read_percent": 100.0,
            "phase": "rapport Vision prêt",
            "redirect": f"/matches/{match_id}/analysis/result",
            "visual_samples": int(summary.get("visual_samples") or 0),
            "scoreboard_observations": int(summary.get("scoreboard_observations") or 0),
            "parallel_segments": int(summary.get("parallel_segments") or segments),
        })
        _write_state(root, state)

        try:
            v7.materialize_deep_sequence_pack(
                db,
                match,
                UPLOAD_DIR,
                EVIDENCE_DIR,
                max_targets=48,
                max_clips=0,
                max_image_targets=0,
            )
        except Exception as exc:
            state = _read_state(root)
            state["warning"] = f"Rapport principal prêt; enrichissement de séquences partiel: {exc}"
            state["status"] = "partial"
            _write_state(root, state)
            match.status = "browser_capture_analyzed_partial"
            db.commit()
        finally:
            v7._cleanup_pixels_keep_state(root)
    except Exception as exc:
        log10.exception("V10 async browser capture finalization failed match=%s", match_id)
        try:
            state = _read_state(root)
            state.update({
                "status": "failed",
                "phase": "échec de la consolidation finale · capture conservée pour reprise",
                "analysis_percent": max(90.0, float(state.get("analysis_percent") or 0.0)),
                "error": str(exc),
                "retry_available": True,
            })
            _write_state(root, state)
        except Exception:
            pass
        try:
            match = db.get(Match, match_id)
            if match:
                match.status = "browser_capture_failed"
                db.commit()
        except Exception:
            db.rollback()
    finally:
        db.close()

# Keep the proven V12 page/session lifecycle (ex-V12 layer, defined below:
# ``turbo_browser_capture_page`` / ``turbo_create_session``) and V10 chunk upload.
# ``turbo_progress_frame`` (ex-V13) is defined below. V14 changes final publication only.
turbo_append_chunk = _v7_append_chunk


def _body(response) -> dict:
    try:
        return json.loads(bytes(response.body).decode("utf-8"))
    except Exception:
        return {}


# ---- Ex-V12 layer, with ex-V11 (moved as is) ----
log11 = logging.getLogger("aquametric.browser_capture.v11")


def _finalize_marker(db: Session, match_id: int) -> AnalysisJob:
    marker = db.scalar(
        select(AnalysisJob)
        .where(AnalysisJob.match_id == match_id, AnalysisJob.stage == "browser_capture_finalize_v11")
        .order_by(AnalysisJob.id.desc())
    )
    if marker and marker.status in {"queued", "running"}:
        marker.progress = max(89, int(marker.progress or 0))
        marker.status = "running"
        marker.message = "Capture reçue · consolidation Vision/OCR en cours"
        return marker
    marker = AnalysisJob(
        match_id=match_id,
        stage="browser_capture_finalize_v11",
        progress=89,
        status="running",
        message="Capture reçue · consolidation Vision/OCR en cours",
    )
    db.add(marker)
    return marker


def _close_finalize_marker(match_id: int, root_value: str) -> None:
    """Runs after V10's finalizer because BackgroundTasks preserves insertion order."""
    db = SessionLocal()
    try:
        marker = db.scalar(
            select(AnalysisJob)
            .where(AnalysisJob.match_id == match_id, AnalysisJob.stage == "browser_capture_finalize_v11")
            .order_by(AnalysisJob.id.desc())
        )
        if not marker:
            return
        state = _read_state(Path(root_value))
        status = str(state.get("status") or "")
        if status in {"complete", "partial"}:
            marker.progress = 100
            marker.status = "complete" if status == "complete" else "partial"
            marker.message = str(state.get("phase") or "Rapport Vision prêt")
            log11.info(
                "V11 browser capture report ready match=%s status=%s samples=%s scoreboard=%s",
                match_id,
                status,
                state.get("visual_samples"),
                state.get("scoreboard_observations"),
            )
        elif status == "failed":
            marker.progress = max(90, int(marker.progress or 0))
            marker.status = "failed"
            marker.message = str(state.get("error") or "Échec de la consolidation finale")
            log11.error("V11 browser capture report failed match=%s error=%s", match_id, marker.message)
        else:
            marker.progress = max(90, int(marker.progress or 0))
            marker.status = "failed"
            marker.message = "La tâche de consolidation s'est arrêtée avant la publication du rapport."
            log11.error("V11 browser capture finalizer ended without terminal state match=%s state=%s", match_id, status)
        db.commit()
    finally:
        db.close()


def _watchdog_script(match_id: int) -> str:
    """Fetch interceptor installed before the legacy Studio IIFE.

    This is intentionally independent from the generated Studio variables. If a
    future UI refactor changes recorder.onstop, every successful /finish response
    still starts authoritative status polling and redirects only after the server
    reports complete/partial.
    """
    return f"""
<script id="aquametric-v11-final-watchdog">
(() => {{
  if (window.__aqV11FinalWatchdogInstalled) return;
  window.__aqV11FinalWatchdogInstalled = true;
  const nativeFetch = window.fetch.bind(window);
  let watcherStarted = false;
  const finishNeedle = '/matches/{match_id}/analysis/browser-capture/finish';

  function setFinalUi(percent, text) {{
    const pct = Math.max(89, Math.min(100, Number(percent) || 89));
    ['analysisPct','analysisPctLive'].forEach(id => {{ const n=document.getElementById(id); if(n) n.textContent=Math.round(pct)+'%'; }});
    ['analysisBar','analysisBarLive'].forEach(id => {{ const n=document.getElementById(id); if(n) n.style.width=pct+'%'; }});
    ['status','statusStatic'].forEach(id => {{ const n=document.getElementById(id); if(n && text) n.textContent=text; }});
    const meta=document.getElementById('analysisMeta'); if(meta && text) meta.textContent=text;
  }}

  async function pollUntilPublished(payload) {{
    if (watcherStarted || !payload || !payload.accepted || !payload.status_url) return;
    watcherStarted = true;
    setFinalUi(payload.analysis_percent || 89, 'Capture terminée · publication du rapport en cours…');
    for (let attempt=0; attempt<300; attempt++) {{
      try {{
        const r = await nativeFetch(payload.status_url, {{cache:'no-store', credentials:'same-origin'}});
        const out = await r.json().catch(() => ({{}}));
        const p = out.progress || {{}};
        const state = String(p.status || '');
        const pct = Number(p.analysis_percent || payload.analysis_percent || 89);
        setFinalUi(pct, p.phase || 'Consolidation Vision/OCR en cours…');
        if (state === 'complete' || state === 'partial') {{
          setFinalUi(100, state === 'partial' ? 'Rapport publié · enrichissement partiel' : 'Rapport publié');
          window.location.replace(p.redirect || payload.redirect || '/matches/{match_id}/analysis/result');
          return;
        }}
        if (state === 'failed') {{
          setFinalUi(Math.max(90,pct), 'Échec de consolidation : ' + (p.error || 'capture conservée pour reprise'));
          watcherStarted = false;
          return;
        }}
      }} catch (_) {{ /* transient poll errors are retried */ }}
      await new Promise(resolve => setTimeout(resolve, 600));
    }}
    setFinalUi(90, 'La consolidation prend plus de temps que prévu. Le rapport reste en cours et la capture est conservée.');
    watcherStarted = false;
  }}

  window.fetch = async function(input, init) {{
    const response = await nativeFetch(input, init);
    try {{
      const url = typeof input === 'string' ? input : String((input && input.url) || '');
      if (url.includes(finishNeedle) && response.ok) {{
        const payload = await response.clone().json();
        if (payload && payload.accepted) void pollUntilPublished(payload);
      }}
    }} catch (_) {{}}
    return response;
  }};
}})();
</script>
"""


def _v11_page(match_id: int, request: Request, db: Session = Depends(get_db)):
    response = _v10_page(match_id=match_id, request=request, db=db)
    html = bytes(response.body).decode("utf-8")
    watchdog = _watchdog_script(match_id)
    # Install before all Studio scripts so it cannot lose the /finish response.
    if "</head>" in html:
        html = html.replace("</head>", watchdog + "\n</head>", 1)
    else:
        html = watchdog + html
    return HTMLResponse(html)


def _v11_status(
    match_id: int,
    request: Request,
    session_id: str,
    db: Session = Depends(get_db),
):
    response = _v10_status(match_id=match_id, request=request, session_id=session_id, db=db)
    payload = _body(response)
    progress = payload.get("progress") if isinstance(payload.get("progress"), dict) else None
    if not progress:
        return response
    marker = db.scalar(
        select(AnalysisJob)
        .where(AnalysisJob.match_id == match_id, AnalysisJob.stage == "browser_capture_finalize_v11")
        .order_by(AnalysisJob.id.desc())
    )
    if marker:
        progress["finalization_job_status"] = marker.status
        progress["finalization_job_progress"] = int(marker.progress or 0)
        if progress.get("status") in {"queued_finalization", "finalizing"}:
            progress["analysis_percent"] = max(
                float(progress.get("analysis_percent") or 0.0),
                min(99.0, float(marker.progress or 0.0)),
            )
            if marker.message:
                progress["phase"] = marker.message
    return JSONResponse({"ok": True, "progress": progress})


def _end_guard_decision(
    *,
    read_percent: float,
    stalled_seconds: float,
    elapsed_seconds: float,
    expected_seconds: float,
) -> tuple[bool, str]:
    """Return whether a running capture should hand off to finalization.

    This helper is intentionally deterministic and unit-testable.  It never
    treats a low-coverage timeout as complete.
    """
    read = max(0.0, min(100.0, float(read_percent or 0.0)))
    stalled = max(0.0, float(stalled_seconds or 0.0))
    elapsed = max(0.0, float(elapsed_seconds or 0.0))
    expected = max(0.0, float(expected_seconds or 0.0))
    if read >= 99.5:
        return True, "near_complete"
    if read >= 98.0 and stalled >= 7.0:
        return True, "near_end_stall"
    if expected > 0.0 and read >= 95.0 and elapsed >= expected + 45.0:
        return True, "deadline_guard"
    return False, ""


def _patch_end_guard(html: str) -> str:
    """Patch the already-rendered V11 Studio without depending on template order."""
    guard_js = r'''
  let v12ReadBest=0,v12ReadChangedAt=0,v12ForcedFinishReason='';
  function v12EndGuard(r){
    const read=Math.max(0,Math.min(100,Number(r)||0)),now=Date.now();
    if(!v12ReadChangedAt||read>v12ReadBest+0.08){v12ReadBest=read;v12ReadChangedAt=now;}
    const active=(typeof activeWallSeconds==='function')?activeWallSeconds():Math.max(0,(now-startedAt)/1000);
    const expected=(sourceDuration>sourceStart)?(sourceDuration-sourceStart)/(Math.max(1,playbackRate)*Math.max(1,parallelSegments)):0;
    if(read>=99.5){v12ForcedFinishReason='near_complete';return true;}
    if(read>=98&&v12ReadChangedAt&&now-v12ReadChangedAt>=7000){v12ForcedFinishReason='near_end_stall';return true;}
    if(expected>0&&read>=95&&active>=expected+45){v12ForcedFinishReason='deadline_guard';return true;}
    return false;
  }
  function v12FlushAndStop(reason){
    if(stopping||!recorder||!['recording','paused'].includes(recorder.state))return;
    v12ForcedFinishReason=reason||v12ForcedFinishReason||'server_end_guard';
    setStatus('Fin de lecture détectée · envoi du dernier fragment puis création du rapport…');
    try{if(recorder.state==='recording'&&typeof recorder.requestData==='function')recorder.requestData()}catch(_){}
    requestStop();
  }
'''
    anchor = "  function localReadPercent(){"
    if anchor in html and "function v12EndGuard(" not in html:
        html = html.replace(anchor, guard_js + "\n" + anchor, 1)

    # V7 adds adaptiveQualityGuard() but leaves the historical 99.8% condition.
    old_stop = "if(sourceDuration>sourceStart&&recorder&&recorder.state==='recording'&&r>=99.8&&!stopping)requestStop()"
    if old_stop in html:
        html = html.replace(old_stop, "if(v12EndGuard(r))v12FlushAndStop(v12ForcedFinishReason)", 1)
    else:
        old_stop = "if(sourceDuration>sourceStart&&recorder&&recorder.state==='recording'&&r>=99.8&&!stopping) requestStop()"
        html = html.replace(old_stop, "if(v12EndGuard(r))v12FlushAndStop(v12ForcedFinishReason)", 1)

    # Server-side status independently tells the browser to stop. requestStop is
    # a function declaration, so it is available here even though defined later.
    marker = "function applyServerProgress(p){"
    if marker in html and "p.force_finish" not in html:
        html = html.replace(
            marker,
            marker + "if(p.force_finish&&!stopping){v12FlushAndStop(p.force_finish_reason||'server_end_guard');}",
            1,
        )

    # Persist the real client read percentage/reason into the finish request.
    # The preceding scope fields changed several times across V5–V11, therefore
    # patch the unique finish return instead of depending on that older prefix.
    finish_return = "return jsonFetch('/matches/"
    if finish_return in html and "client_finish_reason" not in html:
        html = html.replace(
            finish_return,
            "f.append('client_read_percent',String(localReadPercent()));f.append('client_finish_reason',v12ForcedFinishReason||'normal');" + finish_return,
            1,
        )
    return html


def turbo_browser_capture_page(match_id: int, request: Request, db: Session = Depends(get_db)):
    response = _v11_page(match_id=match_id, request=request, db=db)
    html = bytes(response.body).decode("utf-8")
    return HTMLResponse(_patch_end_guard(html))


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
    db: Session = Depends(get_db),
):
    response = _v7_create_session(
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
    payload = _body(response)
    session_id = str(payload.get("session_id") or "")
    if not session_id:
        return response
    user, match = _owned_match(match_id, request, db)
    root = _capture_session_dir(user, match, session_id)
    state = _read_state(root)
    now = time.time()
    state.update({
        "v12_started_at": now,
        "v12_last_progress_at": now,
        "v12_last_read_percent": 0.0,
        "v12_end_guard": True,
    })
    _write_state(root, state)
    return JSONResponse({"ok": True, "session_id": session_id, **state})


def _v12_status(
    match_id: int,
    request: Request,
    session_id: str,
    db: Session = Depends(get_db),
):
    response = _v11_status(match_id=match_id, request=request, session_id=session_id, db=db)
    payload = _body(response)
    progress = payload.get("progress") if isinstance(payload.get("progress"), dict) else None
    if not progress:
        return response
    status = str(progress.get("status") or "")
    if status in {"complete", "partial", "failed", "queued_finalization", "finalizing"}:
        return response

    user, match = _owned_match(match_id, request, db)
    root = _capture_session_dir(user, match, session_id)
    if not root.is_dir():
        return response
    state = _read_state(root)
    now = time.time()
    read = max(0.0, min(100.0, float(progress.get("read_percent") or state.get("read_percent") or 0.0)))
    last_read = max(0.0, float(state.get("v12_last_read_percent") or 0.0))
    last_at = float(state.get("v12_last_progress_at") or state.get("v12_started_at") or now)
    if read > last_read + 0.08:
        last_read = read
        last_at = now
        state["v12_last_read_percent"] = read
        state["v12_last_progress_at"] = now
    started = float(state.get("v12_started_at") or now)
    expected = max(0.0, float(state.get("expected_capture_seconds") or 0.0))
    force, reason = _end_guard_decision(
        read_percent=read,
        stalled_seconds=now - last_at,
        elapsed_seconds=now - started,
        expected_seconds=expected,
    )
    if force:
        progress["force_finish"] = True
        progress["force_finish_reason"] = reason
        progress["phase"] = "fin de lecture confirmée · fermeture automatique de la capture"
        state["v12_force_finish"] = True
        state["v12_force_finish_reason"] = reason
        state["v12_force_finish_read_percent"] = round(read, 3)
    _write_state(root, state)
    return JSONResponse({"ok": True, "progress": progress})


# ---- Ex-V13 layer (moved as is) ----
log13 = logging.getLogger("aquametric.browser_capture.v13")

def turbo_progress_frame(
    match_id: int,
    request: Request,
    session_id: str = Form(...),
    wall_second: float = Form(...),
    frame: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """(Ex-V13.) Preserve V12 processing and record exact wall time for each retained JPEG."""
    user, match = _owned_match(match_id, request, db)
    root = _capture_session_dir(user, match, session_id)
    before = _read_state(root)
    before_count = int(before.get("saved_live_frames") or 0)

    # V12/V11 consumes the upload stream, so pass it through unchanged once.
    response = _v10_progress_frame(
        match_id=match_id,
        request=request,
        session_id=session_id,
        wall_second=wall_second,
        frame=frame,
        db=db,
    )
    payload = _body(response)
    state = _read_state(root)
    after_count = int(state.get("saved_live_frames") or 0)
    if after_count > before_count:
        timeline = list(state.get("v13_live_frame_timeline") or [])
        known = {int(row.get("index")) for row in timeline if isinstance(row, dict) and row.get("index") is not None}
        # _persist_live_frame currently writes at most one JPEG per frame request.
        for idx in range(before_count, after_count):
            if idx not in known:
                timeline.append({"index": idx, "wall_second": round(max(0.0, float(wall_second or 0.0)), 3)})
        state["v13_live_frame_timeline"] = v7.thin_live_frames(root, state, timeline)
        state["v13_fast_finalization_ready"] = bool(live_frame_coverage(root, state).get("eligible"))
        _write_state(root, state)
        payload["progress"] = state
    return JSONResponse({"ok": True, "progress": payload.get("progress") or state})


def _core_fast_finalize_job(
    match_id: int,
    root_value: str,
    start: float,
    total_duration: float,
    rate: float,
    segments: int,
) -> None:
    root = Path(root_value)
    db = SessionLocal()
    try:
        match = db.get(Match, match_id)
        if not match or not root.is_dir():
            return
        state = _read_state(root)
        coverage = live_frame_coverage(root, state)
        state.update({
            "status": "finalizing",
            "analysis_percent": 91.0,
            "read_percent": 100.0,
            "phase": "finalisation IA accélérée · réutilisation des images déjà analysées",
            "v13_live_frame_coverage": coverage,
        })
        _write_state(root, state)

        if not coverage.get("eligible"):
            log13.info(
                "V13 fallback to V10 match=%s records=%s coverage=%s",
                match_id,
                coverage.get("records"),
                coverage.get("coverage_ratio"),
            )
            # Sparse sessions keep the proven seekable-video fallback.
            db.close()
            _fast_finalize_capture_job(match_id, root_value, start, total_duration, rate, segments)
            return

        started = time.monotonic()
        result = run_live_frame_analysis(
            db,
            match,
            root,
            source_start_second=start,
            source_duration_seconds=total_duration,
            playback_rate=rate,
            parallel_segments=segments,
            visual_samples=96,
            ocr_samples=10,
        )
        elapsed = time.monotonic() - started
        summary = result.get("summary", {}) or {}
        state = _read_state(root)
        state.update({
            "status": "complete",
            "analysis_percent": 100.0,
            "read_percent": 100.0,
            "phase": "rapport Vision prêt · finalisation IA accélérée",
            "redirect": f"/matches/{match_id}/analysis/result",
            "visual_samples": int(summary.get("visual_samples") or 0),
            "scoreboard_observations": int(summary.get("scoreboard_observations") or 0),
            "parallel_segments": int(summary.get("parallel_segments") or segments),
            "finalization_engine": "live-frame-final-v1",
            "finalization_elapsed_seconds": round(elapsed, 2),
            "retained_live_frames": int(summary.get("retained_live_frames") or coverage.get("records") or 0),
        })
        _write_state(root, state)
        match.status = "browser_capture_analyzed"
        db.commit()
        log13.info(
            "V13 fast report ready match=%s elapsed=%.2fs frames=%s visual=%s ocr=%s",
            match_id,
            elapsed,
            state.get("retained_live_frames"),
            state.get("visual_samples"),
            state.get("scoreboard_observations"),
        )
    except Exception as exc:
        log13.exception("V13 fast browser finalization failed match=%s", match_id)
        try:
            state = _read_state(root)
            state.update({
                "status": "failed",
                "phase": "échec de la finalisation IA accélérée · capture conservée pour reprise",
                "analysis_percent": max(91.0, float(state.get("analysis_percent") or 0.0)),
                "error": str(exc),
                "retry_available": True,
            })
            _write_state(root, state)
        except Exception:
            pass
        try:
            match = db.get(Match, match_id)
            if match:
                match.status = "browser_capture_failed"
                db.commit()
        except Exception:
            db.rollback()
    finally:
        try:
            db.close()
        except Exception:
            pass


def _enrich_after_report(match_id: int, root_value: str) -> None:
    """Run secondary sequence materialization only after the report is publishable."""
    root = Path(root_value)
    db = SessionLocal()
    try:
        match = db.get(Match, match_id)
        if not match:
            return
        try:
            from services.capture_sequence_media import materialize_capture_sequences
            materialize_capture_sequences(db, match, root, EVIDENCE_DIR)
        except Exception as exc:
            log13.warning("V13 secondary enrichment partial match=%s error=%s", match_id, exc)
            state = _read_state(root)
            state.update(media_status="failed", media_updated_at=time.time())
            _write_state(root, state)
        # Keep the received source for clip generation/retry. It is private to
        # this owner and match and is never replaced by a remote URL download.
    finally:
        db.close()


def _v13_finish(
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
    if not root.is_dir():
        raise HTTPException(status_code=404, detail="Session de capture expirée ou introuvable : relancer la capture depuis la page du match.")

    state = _read_state(root)
    read = max(0.0, min(100.0, float(client_read_percent or 0.0)))
    reason = (client_finish_reason or "normal")[:80]
    state["client_finish_read_percent"] = round(read, 3)
    state["client_finish_reason"] = reason
    if reason != "normal" and read < 99.5:
        state["coverage_warning"] = (
            f"Fin automatique après {read:.1f}% de lecture calculée; "
            "le rapport conserve uniquement les preuves réellement décodées."
        )

    mode = scope_mode if scope_mode in {"auto", "single", "manual", "multiple"} else str(state.get("scope_mode") or "auto")
    chosen_start = max(0.0, float(analysis_scope_start_second or state.get("analysis_scope_start_second") or source_start_second or 0.0))
    chosen_end = max(0.0, float(analysis_scope_end_second or state.get("analysis_scope_end_second") or 0.0))
    if mode == "manual" and chosen_end > chosen_start:
        state.update({
            "scope_mode": "manual",
            "analysis_scope_start_second": chosen_start,
            "analysis_scope_end_second": chosen_end,
            "scope_confirmed": True,
        })
    elif mode in {"auto", "multiple"} and bool(state.get("multiple_match_candidates")):
        candidates = list(state.get("match_candidates") or [])
        first = float(candidates[0].get("first_second") or source_start_second or 0.0) if candidates else float(source_start_second or 0.0)
        last = float(candidates[-1].get("last_second") or source_duration_seconds or 0.0) if candidates else float(source_duration_seconds or 0.0)
        _write_state(root, state)
        return JSONResponse({
            "ok": True,
            "needs_match_selection": True,
            "message": "Plusieurs matchs plausibles ont été détectés. Choisis la plage avant consolidation.",
            "match_candidates": candidates,
            "suggested_start": max(0.0, first - 30.0),
            "suggested_end": max(first + 60.0, min(float(source_duration_seconds or last + 900.0), last + 900.0)),
        })
    _write_state(root, state)

    source_path = root / "capture.webm"
    if not source_path.exists():
        raise HTTPException(status_code=404, detail="Vidéo de capture absente pour cette session : relancer la capture depuis la page du match.")
    if source_path.stat().st_size < 64 * 1024:
        raise HTTPException(status_code=422, detail="Capture trop courte : aucune image vidéo exploitable reçue (vérifier que l’onglet de la vidéo est bien partagé et que la lecture a démarré).")

    if state.get("status") in {"queued_finalization", "finalizing"}:
        return JSONResponse({
            "ok": True,
            "accepted": True,
            "analysis_percent": max(91.0, float(state.get("analysis_percent") or 0.0)),
            "status_url": f"/matches/{match_id}/analysis/browser-capture/status?session_id={session_id}",
            "redirect": f"/matches/{match_id}/analysis/result",
        })

    start = max(0.0, float(state.get("source_start_second") or source_start_second or 0.0))
    total_duration = max(0.0, float(state.get("source_duration_seconds") or source_duration_seconds or 0.0))
    rate = max(1.0, min(4.0, float(state.get("playback_rate") or playback_rate or 1.0)))
    segments = v7._segments(state.get("parallel_segments") or parallel_segments)
    coverage = live_frame_coverage(root, state)
    state.update({
        "status": "queued_finalization",
        "phase": (
            "dernier fragment reçu · finalisation IA depuis les images live"
            if coverage.get("eligible")
            else "dernier fragment reçu · vérification finale vidéo"
        ),
        "analysis_percent": 91.0,
        "read_percent": 100.0,
        "v13_live_frame_coverage": coverage,
    })
    _write_state(root, state)
    match.status = "browser_capture_finalizing"
    marker = _finalize_marker(db, match_id)
    marker.progress = max(91, int(marker.progress or 0))
    marker.message = "Capture reçue · finalisation IA accélérée en cours"
    db.commit()

    background_tasks.add_task(
        _core_fast_finalize_job,
        match_id,
        str(root),
        start,
        total_duration,
        rate,
        segments,
    )
    background_tasks.add_task(_close_finalize_marker, match_id, str(root))
    background_tasks.add_task(_enrich_after_report, match_id, str(root))

    return JSONResponse({
        "ok": True,
        "accepted": True,
        "analysis_percent": 91.0,
        "status_url": f"/matches/{match_id}/analysis/browser-capture/status?session_id={session_id}",
        "redirect": f"/matches/{match_id}/analysis/result",
        "fast_finalization": bool(coverage.get("eligible")),
        "retained_live_frames": int(coverage.get("records") or 0),
    })


# ---- V14 layer ----
def _should_rescue(status: str, started_at: float, now: float | None = None) -> bool:
    if str(status or "") not in {"queued_finalization", "finalizing"}:
        return False
    started = float(started_at or 0.0)
    if started <= 0:
        return False
    current = float(time.time() if now is None else now)
    return current - started >= V14_FINALIZATION_WATCHDOG_SECONDS


def _terminal(state: dict) -> bool:
    return str(state.get("status") or "") in {"complete", "partial"} and float(state.get("analysis_percent") or 0.0) >= 100.0


def _publish_fallback_report(match_id: int, root_value: str, reason: str) -> dict:
    """Publish all real live evidence and leave unmeasured fields unmeasured."""
    root = Path(root_value)
    db = SessionLocal()
    try:
        match = db.get(Match, match_id)
        if not match or not root.is_dir():
            return {}
        state = _read_state(root)
        if _terminal(state):
            return state

        start = max(0.0, float(state.get("source_start_second") or 0.0))
        total = max(start, float(state.get("source_duration_seconds") or 0.0))
        duration = max(0.0, total - start)
        coverage = live_frame_coverage(root, state)
        progressive_samples = max(0, int(state.get("progressive_samples") or 0))
        retained_frames = max(0, int(coverage.get("records") or state.get("saved_live_frames") or 0))
        ocr_hits = max(0, int(state.get("progressive_ocr_hits") or 0))
        avg_pool = max(0.0, min(1.0, float(state.get("avg_live_pool_ratio") or 0.0)))
        client_read = max(0.0, min(100.0, float(state.get("client_finish_read_percent") or state.get("read_percent") or 0.0)))
        evidence_ratio = max(float(coverage.get("coverage_ratio") or 0.0), client_read / 100.0 if progressive_samples > 0 else 0.0)
        evidence_ratio = max(0.0, min(1.0, evidence_ratio))
        confidence = "MEDIUM" if progressive_samples >= 24 and evidence_ratio >= 0.75 else "LOW"
        latest_ocr = [str(x)[:160] for x in list(state.get("latest_live_ocr") or [])[:4]]
        limitations = [
            "Publication de secours V14: uniquement les preuves réellement traitées sont conservées.",
            "Les métriques non observées restent non mesurées; aucun score, événement ou joueur n'est inventé.",
            f"Motif de repli: {str(reason or 'budget_finalisation')[:180]}",
        ]

        vision = VisionAnalysis(
            match_id=match.id,
            status="partial",
            engine_version="live-frame-resilient-v14",
            source_kind="browser_capture_live_state",
            duration_seconds=duration,
            fps=0.0,
            width=0,
            height=0,
            sample_interval_seconds=(duration / progressive_samples) if progressive_samples > 0 and duration > 0 else 0.0,
            sample_count=progressive_samples,
            video_type="water_polo_capture",
            confidence=confidence,
            avg_pool_ratio=avg_pool,
            avg_motion_score=0.0,
            scene_cut_rate=0.0,
            active_seconds_estimate=0.0,
            active_windows_json="[]",
            interesting_moments_json="[]",
            scoreboard_candidates_json="[]",
            contact_sheet_file="",
            limitations_json=json.dumps(limitations, ensure_ascii=False),
        )
        db.add(vision)
        summary = {
            "pipeline": "live-frame-resilient-v14",
            "processing_completion_percent": 100.0,
            "report_quality": "evidence_limited",
            "evidence_confidence": confidence,
            "evidence_coverage_ratio": round(evidence_ratio, 4),
            "duration_minutes": round(duration / 60.0, 1) if duration > 0 else 0.0,
            "visual_samples": progressive_samples,
            "retained_live_frames": retained_frames,
            "scoreboard_observations": ocr_hits,
            "latest_scoreboard_text": latest_ocr,
            "source_time_offset_seconds": round(start, 3),
            "conclusion": "Rapport publié avec toutes les preuves disponibles; les champs non prouvés restent explicitement non mesurés.",
        }
        db.add(AutonomousAnalysis(
            match_id=match.id,
            status="partial",
            engine_version="live-frame-autonomy-resilient-v14",
            ocr_available=ocr_available(),
            observations_json="[]",
            periods_json="[]",
            summary_json=json.dumps(summary, ensure_ascii=False),
            limitations_json=json.dumps(limitations, ensure_ascii=False),
        ))
        match.status = "browser_capture_analyzed"
        db.commit()

        state.update({
            "status": "partial",
            "analysis_percent": 100.0,
            "read_percent": max(float(state.get("read_percent") or 0.0), client_read),
            "phase": "rapport prêt · traitement terminé à 100% avec niveau de preuve indiqué",
            "redirect": f"/matches/{match_id}/analysis/result",
            "finalization_engine": "live-frame-resilient-v14",
            "report_quality": "evidence_limited",
            "evidence_confidence": confidence,
            "evidence_coverage_ratio": round(evidence_ratio, 4),
            "retained_live_frames": retained_frames,
            "visual_samples": progressive_samples,
            "scoreboard_observations": ocr_hits,
            "fallback_reason": str(reason or "bounded_finalization")[:240],
            "retry_available": False,
        })
        _write_state(root, state)
        log.warning("V14 terminal fallback match=%s samples=%s reason=%s", match_id, progressive_samples, reason)
        return state
    except Exception:
        db.rollback()
        log.exception("V14 fallback publication failed match=%s", match_id)
        return {}
    finally:
        db.close()


def _bounded_video_pass(db, match: Match, root: Path, start: float, total_duration: float, rate: float, segments: int) -> dict:
    """Sparse seek-based fallback for captures without enough retained JPEGs."""
    source_path = root / "capture.webm"
    derived_dir = root / "derived_v14"
    derived_dir.mkdir(parents=True, exist_ok=True)
    mosaic = segments >= 4 and total_duration > start + 30.0
    visual_samples = V14_MOSAIC_VISUAL_SAMPLES if mosaic else V14_VIDEO_VISUAL_SAMPLES
    ocr_samples = V14_MOSAIC_OCR_SAMPLES if mosaic else V14_VIDEO_OCR_SAMPLES
    state = _read_state(root)
    state.update({
        "phase": f"fallback vidéo sparse V14 · {visual_samples} images max · {ocr_samples} OCR max",
        "analysis_percent": max(95.0, float(state.get("analysis_percent") or 0.0)),
        "v14_video_fallback": True,
        "final_visual_budget": visual_samples,
        "final_ocr_budget": ocr_samples,
    })
    _write_state(root, state)

    analysis_source, media_info = v7.normalize_browser_capture(source_path, derived_dir, fast_analysis=True)
    state = _read_state(root)
    if _terminal(state):
        return {"terminal_already": True}
    state["media_normalization"] = media_info.get("normalization", "unknown")
    _write_state(root, state)

    if mosaic:
        return v7.run_mosaic_analysis(
            db,
            match,
            analysis_source,
            source_start_second=start,
            source_duration_seconds=total_duration,
            playback_rate=rate,
            parallel_segments=segments,
            visual_samples=visual_samples,
            ocr_samples=ocr_samples,
        )
    encoded_offset = (_FAST_CAPTURE_SENTINEL + start) if rate >= 1.75 else start
    return v7.run_rapid_analysis(
        db,
        match,
        analysis_source,
        derived_dir,
        include_audio=False,
        visual_samples=visual_samples,
        ocr_samples=ocr_samples,
        source_kind="browser_capture",
        persist_visual_artifacts=False,
        time_offset_seconds=encoded_offset,
    )


def _core_finalize_job_v14(match_id: int, root_value: str, start: float, total_duration: float, rate: float, segments: int) -> None:
    root = Path(root_value)
    db = SessionLocal()
    started = time.monotonic()
    try:
        match = db.get(Match, match_id)
        if not match or not root.is_dir():
            return
        state = _read_state(root)
        coverage = live_frame_coverage(root, state)
        state.update({
            "status": "finalizing",
            "analysis_percent": 94.0,
            "read_percent": 100.0,
            "phase": "finalisation IA V14 · consolidation bornée",
            "v14_finalization_started_at": float(state.get("v14_finalization_started_at") or time.time()),
            "v14_live_frame_coverage": coverage,
        })
        _write_state(root, state)

        if coverage.get("eligible"):
            result = run_live_frame_analysis(
                db,
                match,
                root,
                source_start_second=start,
                source_duration_seconds=total_duration,
                playback_rate=rate,
                parallel_segments=segments,
                visual_samples=V14_LIVE_VISUAL_SAMPLES,
                ocr_samples=V14_LIVE_OCR_SAMPLES,
            )
            engine = "live-frame-final-v14"
            quality = "verified_live_evidence"
        else:
            result = _bounded_video_pass(db, match, root, start, total_duration, rate, segments)
            if result.get("terminal_already"):
                return
            engine = "sparse-video-final-v14"
            quality = "verified_sparse_video"

        summary = result.get("summary", {}) or {}
        db.commit()
        state = _read_state(root)
        if _terminal(state):
            return
        elapsed = time.monotonic() - started
        state.update({
            "status": "complete",
            "analysis_percent": 100.0,
            "read_percent": 100.0,
            "phase": "rapport Vision V14 prêt · traitement terminé à 100%",
            "redirect": f"/matches/{match_id}/analysis/result",
            "visual_samples": int(summary.get("visual_samples") or 0),
            "scoreboard_observations": int(summary.get("scoreboard_observations") or 0),
            "parallel_segments": int(summary.get("parallel_segments") or segments),
            "retained_live_frames": int(summary.get("retained_live_frames") or coverage.get("records") or 0),
            "finalization_engine": engine,
            "finalization_elapsed_seconds": round(elapsed, 2),
            "report_quality": quality,
            "retry_available": False,
        })
        _write_state(root, state)
        match.status = "browser_capture_analyzed"
        db.commit()
        log.info("V14 report ready match=%s engine=%s elapsed=%.2fs visual=%s", match_id, engine, elapsed, state.get("visual_samples"))
    except Exception as exc:
        log.exception("V14 bounded finalization failed; publishing evidence-limited report match=%s", match_id)
        try:
            db.rollback()
        except Exception:
            pass
        try:
            db.close()
        except Exception:
            pass
        _publish_fallback_report(match_id, root_value, f"bounded_pass_error: {exc}")
    finally:
        try:
            db.close()
        except Exception:
            pass


def turbo_capture_status(match_id: int, request: Request, session_id: str, db: Session = Depends(get_db)):
    response = _v12_status(match_id=match_id, request=request, session_id=session_id, db=db)
    payload = _body(response)
    progress = payload.get("progress") if isinstance(payload.get("progress"), dict) else None
    if not progress:
        return response
    status = str(progress.get("status") or "")
    started_at = float(progress.get("v14_finalization_started_at") or 0.0)
    if status == "failed" or _should_rescue(status, started_at):
        user, match = _owned_match(match_id, request, db)
        root = _capture_session_dir(user, match, session_id)
        reason = str(progress.get("error") or "watchdog finalisation > 35 s")
        rescued = _publish_fallback_report(match_id, str(root), reason)
        if rescued:
            try:
                _close_finalize_marker(match_id, str(root))
            except Exception:
                pass
            return JSONResponse({"ok": True, "progress": rescued})
    return response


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
    shadow_tasks = BackgroundTasks()
    response = _v13_finish(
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

    user, match = _owned_match(match_id, request, db)
    root = _capture_session_dir(user, match, session_id)
    state = _read_state(root)
    if state.get("v14_finalization_scheduled"):
        payload.update({"finalization_engine": "v14", "non_blocking": True})
        return JSONResponse(payload)

    start = max(0.0, float(state.get("source_start_second") or source_start_second or 0.0))
    total_duration = max(0.0, float(state.get("source_duration_seconds") or source_duration_seconds or 0.0))
    rate = max(1.0, min(4.0, float(state.get("playback_rate") or playback_rate or 1.0)))
    segments = v7._segments(state.get("parallel_segments") or parallel_segments)
    state.update({
        "v14_finalization_scheduled": True,
        "v14_finalization_started_at": time.time(),
        "phase": "capture reçue · finalisation IA V14 non bloquante",
        "analysis_percent": max(92.0, float(state.get("analysis_percent") or 0.0)),
    })
    _write_state(root, state)

    background_tasks.add_task(_core_finalize_job_v14, match_id, str(root), start, total_duration, rate, segments)
    background_tasks.add_task(_close_finalize_marker, match_id, str(root))
    background_tasks.add_task(_enrich_after_report, match_id, str(root))

    payload.update({
        "analysis_percent": max(92.0, float(payload.get("analysis_percent") or 0.0)),
        "finalization_engine": "v14",
        "non_blocking": True,
        "max_wait_before_rescue_seconds": V14_FINALIZATION_WATCHDOG_SECONDS,
    })
    return JSONResponse(payload)
