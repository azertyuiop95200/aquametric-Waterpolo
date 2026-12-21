"""Base de la chaîne de capture navigateur : état de session, fragments et pré-analyse progressive.

P3-1 (passage 150) : la page, ``turbo_progress_frame`` et ``turbo_finish_capture`` de cette base (jamais appelés :
V5 réimplémente la réception d'image, V10 la finalisation, V5+ la page) sont retirés. Restent les helpers importés
par la chaîne (``_read_state`` / ``_write_state``, ``_pane``, ``_progressive_frame_analysis``…) et les routes de
session / fragment / statut réutilisées par V5.
"""
from __future__ import annotations

import json
import os
import secrets
from pathlib import Path

import cv2
import numpy as np
from fastapi import Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from db import get_db
from analysis_product_routes import (
    _capture_session_dir,
    _owned_match,
    _write_capture_chunk,
)
from services.scoreboard_ocr import ocr_image, parse_scoreboard_text, ocr_available
from services.vision_baseline import _pool_ratio


_FAST_CAPTURE_SENTINEL = 1_000_000.0
_MAX_PROGRESS_FRAME_BYTES = 3 * 1024 * 1024


def _state_path(root: Path) -> Path:
    return root / "progress.json"


def _read_state(root: Path) -> dict:
    path = _state_path(root)
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _write_state(root: Path, state: dict) -> None:
    # Fichier temporaire propre à chaque écriture (P1-353) : un ``progress.tmp`` commun faisait échouer un écrivain
    # concurrent (FileNotFoundError) dès que le remplacement par ``priority_analysis_routes`` n'était pas encore actif
    # (module importé avant lui, ou ``from capture_turbo_routes import _write_state`` déjà résolu).
    from services.capture_state_io import write_state_atomic
    write_state_atomic(Path(root), state)


def _expected_capture_seconds(state: dict) -> float:
    total = max(0.0, float(state.get("source_duration_seconds") or 0.0) - float(state.get("source_start_second") or 0.0))
    rate = max(1.0, float(state.get("playback_rate") or 1.0))
    segments = max(1, int(state.get("parallel_segments") or 1))
    return total / (rate * segments) if total > 0 else 0.0


def _pane(frame: np.ndarray, index: int, segments: int) -> np.ndarray:
    if segments <= 1:
        return frame
    h, w = frame.shape[:2]
    if segments == 2:
        half = w // 2
        return frame[:, :half] if index == 0 else frame[:, half:]
    half_w, half_h = w // 2, h // 2
    boxes = (
        (0, 0, half_w, half_h),
        (half_w, 0, w, half_h),
        (0, half_h, half_w, h),
        (half_w, half_h, w, h),
    )
    x1, y1, x2, y2 = boxes[index]
    return frame[y1:y2, x1:x2]


def _progressive_frame_analysis(root: Path, frame: np.ndarray, wall_second: float) -> dict:
    state = _read_state(root)
    if not state:
        return {}
    segments = 4 if int(state.get("parallel_segments") or 1) >= 4 else (2 if int(state.get("parallel_segments") or 1) >= 2 else 1)
    rate = max(1.0, float(state.get("playback_rate") or 1.0))
    source_total = max(0.0, float(state.get("source_duration_seconds") or 0.0) - float(state.get("source_start_second") or 0.0))
    panes = [_pane(frame, idx, segments) for idx in range(segments)]
    pool_values = []
    for pane in panes:
        if pane.size:
            small = pane
            if pane.shape[1] > 640:
                scale = 640.0 / pane.shape[1]
                small = cv2.resize(pane, (640, max(1, int(pane.shape[0] * scale))), interpolation=cv2.INTER_AREA)
            pool_values.append(_pool_ratio(small))

    state["progressive_samples"] = int(state.get("progressive_samples") or 0) + len(pool_values)
    if pool_values:
        previous = float(state.get("avg_live_pool_ratio") or 0.0)
        n = max(1, int(state.get("progressive_frame_batches") or 0))
        state["avg_live_pool_ratio"] = round((previous * n + float(np.mean(pool_values))) / (n + 1), 4)
        state["progressive_frame_batches"] = n + 1

    # OCR is intentionally throttled: one real scoreboard pre-pass about every 12 s.
    previous_ocr_wall = state.get("last_live_ocr_wall_second")
    last_ocr_wall = float(-999.0 if previous_ocr_wall is None else previous_ocr_wall)
    if wall_second - last_ocr_wall >= 12.0 and ocr_available():
        hits = 0
        texts = []
        for pane in panes:
            h = pane.shape[0]
            candidate_bands = (pane[: max(1, int(h * 0.24)), :], pane[max(0, int(h * 0.76)) :, :])
            best = None
            for band in candidate_bands:
                text, confidence = ocr_image(band)
                parsed = parse_scoreboard_text(text)
                useful = parsed["clock_seconds"] is not None or parsed["period"] is not None or parsed["home_score"] is not None
                if useful and (best is None or confidence > best[0]):
                    best = (confidence, parsed["normalized_text"])
            if best:
                hits += 1
                texts.append(best[1][:160])
        state["progressive_ocr_hits"] = int(state.get("progressive_ocr_hits") or 0) + hits
        state["last_live_ocr_wall_second"] = round(float(wall_second), 2)
        if texts:
            state["latest_live_ocr"] = texts[:4]

    covered = max(0.0, float(wall_second)) * rate * segments
    read_percent = min(99.0, (covered / source_total * 100.0) if source_total > 0 else 0.0)
    state["read_percent"] = max(float(state.get("read_percent") or 0.0), round(read_percent, 1))
    # This percentage is backed by actual processed live frames, not upload bytes.
    state["analysis_percent"] = max(float(state.get("analysis_percent") or 0.0), round(min(86.0, read_percent * 0.86), 1))
    state["phase"] = "lecture + pré-analyse IA en parallèle"
    state["wall_seconds"] = round(float(wall_second), 2)
    _write_state(root, state)
    return state


def turbo_create_session(
    match_id: int,
    request: Request,
    source_start_second: float = Form(0.0),
    source_duration_seconds: float = Form(0.0),
    playback_rate: float = Form(2.0),
    parallel_segments: int = Form(1),
    db: Session = Depends(get_db),
):
    user, match = _owned_match(match_id, request, db)
    if not match.video_url:
        raise HTTPException(status_code=400, detail="Ce mode de capture demande un lien vidéo (YouTube ou http/https).")
    session_id = secrets.token_hex(16)
    root = _capture_session_dir(user, match, session_id)
    root.mkdir(parents=True, exist_ok=False)
    (root / "next_index.txt").write_text("0", encoding="utf-8")
    state = {
        "status": "running",
        "phase": "autorisation obtenue · démarrage du flux",
        "source_start_second": max(0.0, float(source_start_second or 0.0)),
        "source_duration_seconds": max(0.0, float(source_duration_seconds or 0.0)),
        "playback_rate": max(1.0, min(4.0, float(playback_rate or 1.0))),
        "parallel_segments": 4 if int(parallel_segments or 1) >= 4 else (2 if int(parallel_segments or 1) >= 2 else 1),
        "read_percent": 0.0,
        "analysis_percent": 0.0,
        "progressive_samples": 0,
        "progressive_ocr_hits": 0,
        "bytes": 0,
        "chunks": 0,
    }
    state["expected_capture_seconds"] = round(_expected_capture_seconds(state), 2)
    _write_state(root, state)
    match.status = "browser_capture_running"
    db.commit()
    return JSONResponse({"ok": True, "session_id": session_id, **state})


def turbo_append_chunk(
    match_id: int,
    request: Request,
    session_id: str = Form(...),
    index: int = Form(...),
    chunk: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    user, match = _owned_match(match_id, request, db)
    root = _capture_session_dir(user, match, session_id)
    from services.capture_chunks import append_capture_chunk
    result = append_capture_chunk(root, int(index), chunk, _write_capture_chunk)
    state = _read_state(root)
    state["bytes"] = result["bytes"]
    state["chunks"] = result["next_index"]
    state["phase"] = state.get("phase") or "lecture + pré-analyse IA en parallèle"
    _write_state(root, state)
    return JSONResponse({**result, "progress": state})


def turbo_capture_status(match_id: int, request: Request, session_id: str, db: Session = Depends(get_db)):
    user, match = _owned_match(match_id, request, db)
    root = _capture_session_dir(user, match, session_id)
    if not root.is_dir():
        return JSONResponse({"ok": False, "status": "finished_or_expired"})
    return JSONResponse({"ok": True, "progress": _read_state(root)})
