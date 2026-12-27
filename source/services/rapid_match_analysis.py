"""Rapid, evidence-first analysis pipeline for match videos.

The fast pass samples video sparsely instead of decoding every frame. Automatic
Vision/OCR/audio outputs remain candidate evidence and are never silently promoted
to player or ball facts.
"""
from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
import copy
import json
import os

from models import (
    AnalysisJob, VisionAnalysis, VisionSample,
    AutonomousAnalysis, AutonomousEventCandidate,
)
from services.candidate_text import whistle_summary
from services.vision_baseline import scan_local_video, VisionBaselineError
from services.scoreboard_ocr import known_team_names, match_team_names, sample_scoreboard_observations, ocr_available
from services.scoreboard_refine import refine_video_observations
from services.rating_labels import dec
from services.accords import nb
from services.autonomous_engine import infer_periods, infer_candidates, build_auto_summary, AutoCandidate, confidence_label
from services.audio_whistle import detect_whistle_candidates, ffmpeg_available as audio_ffmpeg_available


class RapidAnalysisError(RuntimeError):
    pass


_TIME_KEYS = {
    "second", "start", "end", "start_second", "end_second",
    "bracket_start_second", "bracket_end_second", "visual_focus_second",
    "previous_focus_second",
}
_FAST_CAPTURE_SENTINEL = 1_000_000.0


def _map_times(value, offset: float, scale: float = 1.0):
    """Map capture-time fields back onto the original source timeline."""
    if not offset and scale == 1.0:
        return value
    if isinstance(value, list):
        return [_map_times(item, offset, scale) for item in value]
    if isinstance(value, tuple):
        return tuple(_map_times(item, offset, scale) for item in value)
    if isinstance(value, dict):
        mapped = {}
        for key, item in value.items():
            if key in _TIME_KEYS and isinstance(item, (int, float)):
                mapped[key] = float(item) * scale + offset
            else:
                mapped[key] = _map_times(item, offset, scale)
        return mapped
    return value


REFINE_PER_CHANGE = 5  # 56 s -> 4 s en 4 lectures, plus une image sans lecture


def _score_changes(observations: list[dict]) -> int:
    """Buts à situer : écarts où le score change, comptés double au plus si le total monte davantage (deux buts dans un
    même écart, P1-883)."""
    from services.scoreboard_refine import score_gaps
    gaps = len(score_gaps(list(observations)))
    totals = [int(r["home_score"]) + int(r["away_score"]) for r in observations
              if r.get("home_score") is not None and r.get("away_score") is not None]
    return max(gaps, min(2 * gaps, max(totals) - min(totals))) if totals else gaps


def _refine_budget(observations: list[dict] = ()) -> int:
    """P2-860 : 32 images au moins, 5 par changement de score, 120 au plus. Fixe (32), un match entier à 22 buts n'avait
    qu'une ou deux relectures par but : fenêtres de 14 à 28 s. ``AQUAMETRIC_OCR_REFINE_BUDGET`` force le nombre."""
    forced = os.getenv("AQUAMETRIC_OCR_REFINE_BUDGET", "").strip()
    if forced.isdigit():
        return min(120, int(forced))
    from services.scoreboard_refine import DEFAULT_BUDGET
    return max(DEFAULT_BUDGET, min(120, REFINE_PER_CHANGE * _score_changes(observations)))


REPLAY_CHECKS_PER_CHANGE = 7


def _replay_check_budget(observations: list[dict] = ()) -> int:
    """P0-871 : lectures de plus pour vérifier que la dernière lecture d'avant chaque but n'est pas la fin d'un ralenti.
    Souvent une seule par but (le chrono prouve le direct), sept au plus. Jamais plus que le nombre forcé pour l'affinage."""
    forced = os.getenv("AQUAMETRIC_OCR_REFINE_BUDGET", "").strip()
    wanted = min(150, REPLAY_CHECKS_PER_CHANGE * _score_changes(observations))
    return min(wanted, int(forced)) if forced.isdigit() else wanted


def run_rapid_analysis(
    db,
    match,
    source_path: Path,
    evidence_dir: Path,
    *,
    include_audio: bool = False,
    visual_samples: int = 180,
    ocr_samples: int = 48,
    source_kind: str = "upload",
    persist_visual_artifacts: bool = True,
    time_offset_seconds: float = 0.0,
):
    source_path = Path(source_path)
    if not source_path.exists():
        raise RapidAnalysisError("Fichier vidéo source introuvable.")
    try:
        encoded_offset = max(0.0, float(time_offset_seconds or 0.0))
    except (TypeError, ValueError):
        encoded_offset = 0.0

    # Browser-capture v2 can encode a 2× ingest in the otherwise backwards-
    # compatible source_start_second field. Real source timestamps never reach
    # one million seconds, so this transport marker is unambiguous here.
    if source_kind == "browser_capture" and encoded_offset >= _FAST_CAPTURE_SENTINEL:
        time_scale = 2.0
        time_offset = encoded_offset - _FAST_CAPTURE_SENTINEL
    else:
        time_scale = 1.0
        time_offset = encoded_offset

    job = AnalysisJob(
        match_id=match.id,
        stage="rapid_long_video",
        progress=5,
        status="running",
        message="Analyse rapide lancée : échantillonnage visuel → lecture du tableau de score → moments candidats à vérifier.",
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    try:
        result = scan_local_video(source_path, Path(evidence_dir), target_samples=max(48, min(360, int(visual_samples))))
    except VisionBaselineError as exc:
        job.status = "failed"
        from services.analysis_failure import unreadable_video_message
        job.message = unreadable_video_message(exc) or str(exc)  # P1-344
        match.status = "rapid_analysis_failed"
        db.commit()
        raise RapidAnalysisError(str(exc)) from exc

    source_duration_seconds = float(result.duration_seconds) * time_scale
    active_windows = _map_times(copy.deepcopy(result.active_windows), time_offset, time_scale)
    interesting_moments = _map_times(copy.deepcopy(result.interesting_moments), time_offset, time_scale)

    vision = VisionAnalysis(
        match_id=match.id,
        status="complete",
        engine_version="rapid-visual-v1",
        source_kind=(source_kind or "upload")[:32],
        duration_seconds=source_duration_seconds,
        fps=result.fps,
        width=result.width,
        height=result.height,
        sample_interval_seconds=float(result.sample_interval_seconds) * time_scale,
        sample_count=len(result.samples),
        video_type=result.video_type,
        confidence=result.video_type_confidence,
        avg_pool_ratio=result.avg_pool_ratio,
        avg_motion_score=result.avg_motion_score,
        scene_cut_rate=result.scene_cut_rate,
        active_seconds_estimate=float(result.active_seconds_estimate) * time_scale,
        active_windows_json=json.dumps(active_windows),
        interesting_moments_json=json.dumps(interesting_moments),
        scoreboard_candidates_json=json.dumps([asdict(c) for c in result.scoreboard_candidates]),
        # Third-party sources may be decoded transiently for derived measurements,
        # but AquaMetric does not persist or expose their contact-sheet imagery.
        contact_sheet_file=result.contact_sheet_file if persist_visual_artifacts else "",
        limitations_json=json.dumps(result.limitations, ensure_ascii=False),
    )
    db.add(vision)
    db.flush()
    for sample in result.samples:
        db.add(VisionSample(
            analysis_id=vision.id,
            second=float(sample.second) * time_scale + time_offset,
            pool_ratio=sample.pool_ratio,
            motion_score=sample.motion_score,
            scene_change=sample.scene_change,
            active_score=sample.active_score,
            action_score=sample.action_score,
        ))

    job.progress = 58
    job.message = (f"Passage visuel terminé : {len(result.samples)} images échantillonnées sur "
                   f"{dec(source_duration_seconds / 60)} min de vidéo ; lecture du tableau de score en cours.")
    db.commit()

    from services.media import release_memory
    release_memory()  # P1-831 : ~50 images échantillonnées (80 Mo) rendues avant l'OCR et le découpage des extraits
    rois = [asdict(c) for c in result.scoreboard_candidates]
    # P1-576 : noms des équipes du match pour lever les ambiguïtés de lecture du bandeau (libellé intercalé).
    with known_team_names(*match_team_names(match)):
        observations = [
            obs.to_dict()
            for obs in sample_scoreboard_observations(
                source_path,
                rois,
                result.duration_seconds,
                max_samples=max(12, min(96, int(ocr_samples))),
            )
        ]
        first_pass_count = len(observations)
        # P1-882 : capture lue en ×2 : tout le calcul du score se fait en secondes de MATCH. Avant, le chrono semblait
        # avancer deux fois trop vite (ralentis reconnus à tort, lectures de contrôle au mauvais instant) et le texte des
        # buts citait des secondes de capture.
        observations = _map_times(observations, time_offset, time_scale)
        # P2-541 : relecture dense (dichotomie) du bandeau dans les écarts où le score change : fenêtres de but de
        # quelques secondes au lieu de ~25–50 s, et deux buts entre deux lectures séparés. Lectures réelles uniquement.
        observations = refine_video_observations(
            source_path, rois, observations, budget=_refine_budget(observations), replay_budget=_replay_check_budget(observations),
            time_offset=time_offset, time_scale=time_scale)
    refined_count = len(observations) - first_pass_count
    release_memory()
    periods = infer_periods(observations, result.duration_seconds * time_scale + time_offset)
    try:  # P2-1528 : durée de période réglée (jamais le défaut 8:00 non confirmé) : morceau non filmé affirmé
        from services.analysis_product import _explicit_period_s
        set_period_s = _explicit_period_s(db, match, observations)
    except Exception:  # noqa: BLE001 — une précision facultative ne casse jamais l'analyse
        set_period_s = None
    candidates = infer_candidates(observations, interesting_moments, period_s=set_period_s)

    whistle_rows = []
    audio_state = "skipped_fast_mode"
    if include_audio:
        if audio_ffmpeg_available():
            whistle_rows = detect_whistle_candidates(source_path)
            audio_state = "complete"
            for whistle in whistle_rows:
                conf = min(0.78, max(0.35, whistle.score * 0.82))
                candidates.append(AutoCandidate(
                    whistle.second * time_scale + time_offset,
                    "whistle_candidate",
                    conf,
                    confidence_label(conf),
                    whistle_summary(whistle.peak_hz),
                    {
                        "signal": "audio_spectrum",
                        "peak_hz": whistle.peak_hz,
                        "audio_score": whistle.score,
                        "duration_hint": whistle.duration_hint,
                    },
                ))
        else:
            audio_state = "ffmpeg_unavailable"
    candidates.sort(key=lambda item: item.second)

    summary = build_auto_summary(observations, periods, candidates)
    summary.update({
        "pipeline": "rapid-long-video-v1",
        "source_kind": source_kind,
        "duration_minutes": round(source_duration_seconds / 60.0, 1),
        "capture_duration_minutes": round(float(result.duration_seconds) / 60.0, 1),
        "source_time_offset_seconds": round(time_offset, 3),
        "source_time_scale": round(time_scale, 3),
        "visual_samples": len(result.samples),
        "ocr_samples_cap": max(12, min(96, int(ocr_samples))),
        "scoreboard_observations": len(observations),
        "scoreboard_refined_observations": refined_count,
        "whistle_candidates": len(whistle_rows),
        "audio_scan": audio_state,
        "speed_strategy": "2x browser ingest + source-timeline remap" if time_scale != 1.0 else "sparse visual sampling + bounded scoreboard OCR; no frame-by-frame full decode",
    })
    limitations = [
        "Automatic output is candidate evidence until cross-validated; it never replaces official truth.",
        "The fast pass does not yet visually resolve every player number/face or track the ball continuously.",
        "Player-level passes, shot attribution, possessions, exclusions and tactical shapes require verified tagging or dedicated models.",
        "A cap number is not a player identity: opposing teams and even players on the same friendly-match roster may share a number; individual attribution requires side + visual track/player resolution.",
        "All unavailable match statistics stay visibly unavailable instead of being filled with synthetic values.",
    ]
    if source_kind != "upload":
        limitations.append("Third-party source pixels are transient: derived measurements are stored, source frames/clips/contact sheets are not persisted.")
    if time_scale != 1.0:
        limitations.append("Browser ingest used 2× playback; timestamps and durations shown by AquaMetric are remapped to the original replay timeline.")
    autonomy = AutonomousAnalysis(
        match_id=match.id,
        status="complete",
        engine_version="rapid-autonomy-v1",
        ocr_available=ocr_available(),
        observations_json=json.dumps(observations, ensure_ascii=False),
        periods_json=json.dumps(periods, ensure_ascii=False),
        summary_json=json.dumps(summary, ensure_ascii=False),
        limitations_json=json.dumps(limitations, ensure_ascii=False),
    )
    db.add(autonomy)
    db.flush()
    for candidate in candidates:
        db.add(AutonomousEventCandidate(
            analysis_id=autonomy.id,
            match_id=match.id,
            second=candidate.second,
            event_type=candidate.event_type,
            confidence_score=candidate.confidence,
            confidence_label=candidate.confidence_label,
            summary=candidate.summary,
            evidence_json=json.dumps(candidate.evidence, ensure_ascii=False),
            source="rapid-autonomy-v1",
        ))

    job.progress = 100
    job.status = "rapid_analysis_complete"
    job.message = (
        f"Analyse rapide terminée : {nb(len(result.samples), 'échantillon visuel', 'échantillons visuels')}, "
        f"{nb(len(observations), 'lecture', 'lectures')} du tableau de score, "
        f"{nb(len(candidates), 'moment candidat', 'moments candidats')} à vérifier. "
        "Les statistiques joueuses restent alimentées uniquement par des événements prouvés/validés."
    )
    match.status = "rapid_analysis_complete"
    db.commit()
    return {
        "job": job,
        "vision": vision,
        "autonomy": autonomy,
        "summary": summary,
        "candidates": candidates,
    }
