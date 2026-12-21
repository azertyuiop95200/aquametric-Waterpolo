"""Fast analysis for a browser capture containing parallel YouTube segments.

The browser plays chronological quarters of the same replay in a mosaic. This
module samples the mosaic once, crops each pane, and maps every measurement back
to the original source timeline. OCR is focused around visually interesting
moments and bounded by a real time budget so finalisation cannot spend minutes
rescanning low-value frames.
"""
from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
import copy
import json
import math
import time

import cv2
import numpy as np

from models import AnalysisJob, VisionAnalysis, VisionSample, AutonomousAnalysis, AutonomousEventCandidate
from services.autonomous_engine import infer_periods, infer_candidates, build_auto_summary
from services.scoreboard_ocr import ScoreboardObservation, known_team_names, match_team_names, ocr_image, parse_scoreboard_text, ocr_available, _roi
from services.vision_baseline import (
    FrameSignal,
    VisionBaselineError,
    _classify_video_type,
    _group_windows,
    _histogram,
    _interesting_moments,
    _motion,
    _pool_ratio,
    _scene_change,
    _scoreboard_candidates,
)
from services.rating_labels import dec
from services.accords import nb
from services.rapid_match_analysis import RapidAnalysisError, _map_times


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


def _signal(frame: np.ndarray, second: float, prev_gray, prev_hist):
    analysis = frame
    if analysis.shape[1] > 960:
        scale = 960.0 / analysis.shape[1]
        analysis = cv2.resize(analysis, (960, max(1, int(analysis.shape[0] * scale))), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(analysis, cv2.COLOR_BGR2GRAY)
    hist = _histogram(analysis)
    pool = _pool_ratio(analysis)
    motion = _motion(prev_gray, gray)
    scene = _scene_change(prev_hist, hist)
    water_component = max(0.0, min(1.0, (pool - 0.12) / 0.58))
    active = max(0.0, min(1.0, 0.58 * water_component + 0.32 * motion + 0.10 * (1.0 - scene)))
    action = max(0.0, min(1.0, 0.46 * motion + 0.34 * active + 0.20 * scene))
    row = FrameSignal(round(second, 3), round(pool, 4), round(motion, 4), round(scene, 4), round(active, 4), round(action, 4))
    return row, gray, hist, analysis


def _probe(video_path: Path):
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise VisionBaselineError("OpenCV cannot open the parallel browser capture.")
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
    frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
    duration = (frames / fps) if fps > 0 and frames > 0 else 0.0
    cap.release()
    if duration <= 0:
        raise VisionBaselineError("Parallel capture duration could not be determined.")
    return fps, frames, width, height, duration


def _read_at(cap, second: float):
    cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, float(second)) * 1000.0)
    ok, frame = cap.read()
    return frame if ok else None


def spread_order(targets: list) -> list:
    """P1-856 : du plus grossier au plus fin (1re, milieu, quarts, huitièmes…) au lieu de l'ordre du match. Le temps de
    lecture est limité : épuisé, il laissait jusque-là toute la FIN du match sans lecture du tableau (petit serveur) ;
    il manque maintenant une lecture sur deux partout, et chaque période reste lue."""
    size = 1
    while size < len(targets):
        size *= 2
    out, step = list(targets[:1]), size
    while step > 1:
        out += targets[step // 2::step]
        step //= 2
    return out


def _ocr_target_seconds(source_duration: float, max_samples: int, focus_seconds=None) -> list[float]:
    """Return a dense-but-bounded OCR plan biased toward likely actions.

    A uniform pass is retained for score/period continuity, then extra probes are
    spent around high-action visual moments where goals, exclusions and restarts
    are most likely to change the scoreboard. This gives more useful observations
    with far fewer Tesseract calls than a 100+ frame uniform sweep.
    """
    duration = max(1.0, float(source_duration or 0.0))
    cap = max(16, min(int(max_samples or 0), 64))
    uniform_count = max(12, min(24, cap // 2))
    end = max(0.0, duration - 0.25)
    raw = [float(x) for x in np.linspace(0.0, end, uniform_count)]  # d'abord : jamais sacrifiées au plafond

    for delta in (0.0, -2.0, 2.0, -0.75, 0.75):  # chaque moment a son image avant les images voisines
        for focus in list(focus_seconds or [])[:16]:
            center = max(0.0, min(end, float(focus or 0.0)))
            raw.append(max(0.0, min(end, center + delta)))

    # Closely spaced OCR frames rarely add information and are the main cause of unnecessarily long finalisation.
    # P1-856 : plafond appliqué par priorité, pas dans l'ordre du match (la fin du match était coupée).
    selected: list[float] = []
    for second in raw:
        if any(abs(second - existing) < 0.65 for existing in selected):
            continue
        selected.append(second)
        if len(selected) >= cap:
            break
    return sorted(selected)


REFINE_MIN_SAMPLES = 24  # premier passage volontairement minimal (4 à 8 lectures) : jamais ralenti par la relecture
REFINE_SECONDS = 60.0  # relecture autour des buts et des changements de période (repli vidéo d'une capture)


def _ocr_observations(
    video_path: Path,
    rois,
    *,
    capture_duration: float,
    source_start: float,
    source_duration: float,
    playback_rate: float,
    segments: int,
    max_samples: int,
    focus_seconds=None,
):
    if not ocr_available() or not rois:
        return [], {"targets": 0, "elapsed_seconds": 0.0, "budget_exhausted": False}
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return [], {"targets": 0, "elapsed_seconds": 0.0, "budget_exhausted": False}

    targets = _ocr_target_seconds(source_duration, max_samples, focus_seconds)
    if int(max_samples) >= REFINE_MIN_SAMPLES:
        # P1-883 : 24 lectures régulières au plus, soit une toutes les ~3 min sur un match : plusieurs buts par écart.
        for second in np.linspace(0.0, max(0.0, source_duration - 0.25), min(96, int(max_samples))):
            if all(abs(float(second) - other) >= 8.0 for other in targets):
                targets.append(float(second))
        targets.sort()
    # Hard wall-clock budget: finalisation must finish even when Tesseract is slow.
    budget_seconds = max(18.0, min(36.0, len(targets) * 0.48))
    started = time.monotonic()
    deadline = started + budget_seconds
    observations = []
    exhausted = False
    segment_span = source_duration / segments

    def read_at(rel_second: float):
        """Tableau lu à un instant du match, dans la vue qui le montre ; ``None`` sans lecture utile ou temps épuisé."""
        nonlocal exhausted
        if time.monotonic() >= deadline:
            exhausted = True
            return None
        seg = min(segments - 1, max(0, int(rel_second / max(segment_span, 0.001))))
        seg_rel = rel_second - seg * segment_span
        capture_second = min(max(0.0, capture_duration - 0.2), seg_rel / playback_rate)
        frame = _read_at(cap, capture_second)
        if frame is None:
            return None
        pane = _pane(frame, seg, segments)
        best = None
        for roi_info in rois[:2]:
            if time.monotonic() >= deadline:
                exhausted = True
                break
            rect = tuple(float(getattr(roi_info, key)) for key in ("x", "y", "w", "h"))
            text, confidence = ocr_image(_roi(pane, rect))
            parsed = parse_scoreboard_text(text)
            useful = parsed["clock_seconds"] is not None or parsed["period"] is not None or parsed["home_score"] is not None
            if not useful:
                continue
            obs = ScoreboardObservation(
                second=round(float(rel_second), 2),
                roi_name=str(getattr(roi_info, "name", "candidate")),
                raw_text=text,
                normalized_text=parsed["normalized_text"],
                ocr_confidence=round(confidence, 3),
                period=parsed["period"],
                clock_seconds=parsed["clock_seconds"],
                numbers=parsed["numbers"],
                home_score=parsed["home_score"],
                away_score=parsed["away_score"],
                is_replay=bool(parsed.get("is_replay")),
                is_break=bool(parsed.get("is_break")),
                is_final=bool(parsed.get("is_final")),
            )
            if best is None or obs.ocr_confidence > best.ocr_confidence:
                best = obs
            if confidence >= 0.45 and parsed["clock_seconds"] is not None:
                break
        return best.to_dict() if best else None

    try:
        for rel_second in spread_order(targets):
            if time.monotonic() >= deadline:
                exhausted = True
                break
            best = read_at(float(rel_second))
            if best:
                observations.append(best)
        observations.sort(key=lambda row: float(row["second"]))
        first_pass, first_exhausted = len(observations), exhausted
        if int(max_samples) >= REFINE_MIN_SAMPLES:
            # P1-883 : aucune relecture autour des buts dans ce repli : fenêtres aussi larges que l'écart entre deux
            # lectures (~55 s sur un match entier). Même relecture que pour un fichier importé, avec son propre temps borné.
            from services.rapid_match_analysis import _refine_budget, _replay_check_budget
            from services.scoreboard_refine import refine_observations, refine_period_changes
            deadline = time.monotonic() + REFINE_SECONDS
            budget = _refine_budget(observations)
            observations = refine_observations(
                observations, read_at, budget=budget, replay_budget=_replay_check_budget(observations))
            observations = refine_period_changes(observations, read_at, budget=min(18, budget))
        return observations, {
            "refined_readings": len(observations) - first_pass,
            "targets": len(targets),
            "elapsed_seconds": round(time.monotonic() - started, 2),
            "budget_seconds": round(budget_seconds, 2),
            "budget_exhausted": first_exhausted,
        }
    finally:
        cap.release()


def run_mosaic_analysis(
    db,
    match,
    source_path: Path,
    *,
    source_start_second: float,
    source_duration_seconds: float,
    playback_rate: float = 2.0,
    parallel_segments: int = 4,
    visual_samples: int = 360,
    ocr_samples: int = 96,
):
    source_path = Path(source_path)
    if not source_path.exists():
        raise RapidAnalysisError("Source de la capture parallèle introuvable.")
    segments = 4 if int(parallel_segments or 1) >= 4 else (2 if int(parallel_segments or 1) >= 2 else 1)
    rate = max(1.0, min(4.0, float(playback_rate or 1.0)))
    source_start = max(0.0, float(source_start_second or 0.0))
    total_duration = max(source_start + 1.0, float(source_duration_seconds or 0.0))
    source_duration = max(1.0, total_duration - source_start)

    job = AnalysisJob(
        match_id=match.id,
        stage="parallel_mosaic_analysis",
        progress=5,
        status="running",
        message=f"Analyse accélérée : {segments} segments chronologiques lus à ×{format(rate, 'g').replace('.', ',')}.",
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    try:
        fps, frame_count, width, height, capture_duration = _probe(source_path)
        cap = cv2.VideoCapture(str(source_path))
        sample_instants = max(24, min(96, math.ceil(int(visual_samples) / segments)))
        times = np.linspace(0.0, max(0.0, capture_duration - 0.25), sample_instants)
        segment_span = source_duration / segments
        signals = []
        raw_frames = []
        prev_gray = [None] * segments
        prev_hist = [None] * segments
        for capture_second in times:
            frame = _read_at(cap, float(capture_second))
            if frame is None:
                continue
            for seg in range(segments):
                rel_second = seg * segment_span + float(capture_second) * rate
                if rel_second >= min(source_duration, (seg + 1) * segment_span):
                    continue
                pane = _pane(frame, seg, segments)
                row, gray, hist, normalized = _signal(pane, rel_second, prev_gray[seg], prev_hist[seg])
                signals.append(row)
                prev_gray[seg], prev_hist[seg] = gray, hist
                if len(raw_frames) < 48:
                    raw_frames.append(normalized.copy())
        cap.release()
        if not signals:
            raise VisionBaselineError("No readable frames were sampled from the parallel capture.")
        signals.sort(key=lambda row: row.second)
        interval = source_duration / max(1, len(signals))
        windows_rel = _group_windows(signals, interval, duration=source_duration)
        moments_rel = _interesting_moments(signals, limit=28, separation=4.0)
        rois = _scoreboard_candidates(raw_frames)

        job.progress = 52
        job.message = f"Passage visuel terminé : {len(signals)} images échantillonnées ; lecture ciblée du tableau de score en cours."
        db.commit()

        focus_seconds = [float(moment.get("second", 0.0) or 0.0) for moment in moments_rel]
        with known_team_names(*match_team_names(match)):  # P1-576
            observations_rel, ocr_meta = _ocr_observations(
                source_path,
                rois,
                capture_duration=capture_duration,
                source_start=source_start,
                source_duration=source_duration,
                playback_rate=rate,
                segments=segments,
                max_samples=ocr_samples,
                focus_seconds=focus_seconds,
            )
        periods_rel = infer_periods(observations_rel, source_duration)
        candidates_rel = infer_candidates(observations_rel, moments_rel)

        job.progress = 78
        job.message = (
            f"Lecture ciblée du tableau terminée : {len(observations_rel)} lectures utiles sur "
            f"{ocr_meta.get('targets', 0)} images visées."
        )
        db.commit()

        windows = _map_times(copy.deepcopy(windows_rel), source_start, 1.0)
        moments = _map_times(copy.deepcopy(moments_rel), source_start, 1.0)
        observations = _map_times(copy.deepcopy(observations_rel), source_start, 1.0)
        periods = _map_times(copy.deepcopy(periods_rel), source_start, 1.0)
        candidates = []
        for candidate in candidates_rel:
            candidate.second = float(candidate.second) + source_start
            candidate.evidence = _map_times(copy.deepcopy(candidate.evidence), source_start, 1.0)
            candidates.append(candidate)

        avg_pool = float(np.mean([row.pool_ratio for row in signals]))
        avg_motion = float(np.mean([row.motion_score for row in signals]))
        scene_cut_rate = float(np.mean([1.0 if row.scene_change >= 0.35 else 0.0 for row in signals]))
        active_seconds = min(source_duration, float(sum(float(w.get("duration", 0.0)) for w in windows_rel)))
        video_type, type_conf = _classify_video_type(source_duration, scene_cut_rate, active_seconds)

        vision = VisionAnalysis(
            match_id=match.id,
            status="complete",
            engine_version="parallel-mosaic-vision-v2",
            source_kind="browser_capture",
            duration_seconds=source_duration,
            fps=fps,
            width=max(1, width // 2) if segments >= 4 else width,
            height=max(1, height // 2) if segments >= 4 else height,
            sample_interval_seconds=interval,
            sample_count=len(signals),
            video_type=video_type,
            confidence=type_conf,
            avg_pool_ratio=avg_pool,
            avg_motion_score=avg_motion,
            scene_cut_rate=scene_cut_rate,
            active_seconds_estimate=active_seconds,
            active_windows_json=json.dumps(windows),
            interesting_moments_json=json.dumps(moments),
            scoreboard_candidates_json=json.dumps([asdict(c) for c in rois]),
            contact_sheet_file="",
            limitations_json=json.dumps([
                "Parallel browser capture: chronological source segments were analysed from one mosaic.",
                "Focused OCR uses uniform continuity probes plus extra samples around visual action peaks.",
                "Automatic output remains candidate evidence until cross-validated.",
                "Player identity requires side + visual track; duplicated cap numbers are never merged automatically.",
            ], ensure_ascii=False),
        )
        db.add(vision)
        db.flush()
        for row in signals:
            db.add(VisionSample(
                analysis_id=vision.id,
                second=float(row.second) + source_start,
                pool_ratio=row.pool_ratio,
                motion_score=row.motion_score,
                scene_change=row.scene_change,
                active_score=row.active_score,
                action_score=row.action_score,
            ))

        summary = build_auto_summary(observations, periods, candidates)
        summary.update({
            "pipeline": "parallel-mosaic-v2-focused-ocr",
            "source_kind": "browser_capture",
            "source_time_offset_seconds": round(source_start, 3),
            "source_time_scale": round(rate, 3),
            "parallel_segments": segments,
            "duration_minutes": round(source_duration / 60.0, 1),
            "capture_duration_minutes": round(capture_duration / 60.0, 1),
            "visual_samples": len(signals),
            "scoreboard_observations": len(observations),
            "ocr_samples_requested": int(ocr_samples),
            "ocr_targets_used": int(ocr_meta.get("targets") or 0),
            "ocr_elapsed_seconds": float(ocr_meta.get("elapsed_seconds") or 0.0),
            "ocr_budget_seconds": float(ocr_meta.get("budget_seconds") or 0.0),
            "ocr_budget_exhausted": bool(ocr_meta.get("budget_exhausted")),
            "measurement_strategy": "dense visual sampling + focused scoreboard OCR + confidence-labelled candidate extraction",
            "speed_strategy": f"{segments} parallel chronological segments × {rate:g} playback; focused OCR with hard time budget",
        })
        autonomy = AutonomousAnalysis(
            match_id=match.id,
            status="complete",
            engine_version="parallel-mosaic-autonomy-v2",
            ocr_available=ocr_available(),
            observations_json=json.dumps(observations, ensure_ascii=False),
            periods_json=json.dumps(periods, ensure_ascii=False),
            summary_json=json.dumps(summary, ensure_ascii=False),
            limitations_json=json.dumps([
                "Turbo mode accelerates acquisition by analysing chronological segments in parallel.",
                "Score, periods and event candidates remain confidence-labelled evidence, not fabricated official truth.",
                "Fields unsupported by sufficient visual evidence stay unmeasured instead of being silently set to zero.",
            ], ensure_ascii=False),
        )
        db.add(autonomy)
        db.flush()
        for candidate in candidates:
            db.add(AutonomousEventCandidate(
                analysis_id=autonomy.id,
                match_id=match.id,
                second=float(candidate.second),
                event_type=candidate.event_type,
                confidence_score=candidate.confidence,
                confidence_label=candidate.confidence_label,
                summary=candidate.summary,
                evidence_json=json.dumps(candidate.evidence, ensure_ascii=False),
                source="parallel-mosaic-v2",
            ))

        job.progress = 100
        job.status = "rapid_analysis_complete"
        job.message = (
            f"Analyse accélérée terminée : {nb(len(signals), 'échantillon visuel', 'échantillons visuels')}, "
            f"{nb(len(observations), 'lecture', 'lectures')} du tableau de score, "
            f"{nb(len(candidates), 'moment candidat', 'moments candidats')} à vérifier sur {dec(source_duration / 60)} min de vidéo."
        )
        match.status = "browser_capture_analyzed"
        db.commit()
        return {"job": job, "vision": vision, "autonomy": autonomy, "summary": summary, "candidates": candidates}
    except Exception as exc:
        job.status = "failed"
        from services.analysis_failure import unreadable_video_message
        job.message = unreadable_video_message(exc) or str(exc)  # P1-344
        match.status = "browser_capture_failed"
        db.commit()
        if isinstance(exc, RapidAnalysisError):
            raise
        raise RapidAnalysisError(str(exc)) from exc
