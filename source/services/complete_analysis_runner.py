from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import select

from models import AutonomousEventCandidate, VisionSample
from services.analysis_product import build_exact_evidence_pack
from services.autonomous_engine import confidence_label
from services.rating_labels import dec
from services.rapid_match_analysis import RapidAnalysisError, run_rapid_analysis


def _refine_score_change_focus(db, vision, autonomy) -> int:
    """Move score-change review focus to the best dense vision sample inside its OCR bracket."""
    if not vision or not autonomy:
        return 0
    samples = db.scalars(
        select(VisionSample)
        .where(VisionSample.analysis_id == vision.id)
        .order_by(VisionSample.second)
    ).all()
    candidates = db.scalars(
        select(AutonomousEventCandidate)
        .where(AutonomousEventCandidate.analysis_id == autonomy.id)
        .order_by(AutonomousEventCandidate.second)
    ).all()
    refined = 0
    for candidate in candidates:
        if not (
            candidate.event_type.startswith("goal_candidate")
            or candidate.event_type.startswith("score_change_window")
        ):
            continue
        try:
            evidence = json.loads(candidate.evidence_json or "{}")
        except Exception:
            evidence = {}
        if evidence.get("unfilmed_jump"):
            continue  # P1-1525 : fenêtre à cheval sur un saut de la vidéo : la meilleure image n'y date rien
        start = evidence.get("bracket_start_second")
        end = evidence.get("bracket_end_second")
        if start is None or end is None:
            continue
        inside = [s for s in samples if float(start) <= float(s.second or 0) <= float(end)]
        if not inside:
            continue
        best = max(inside, key=lambda s: (float(s.action_score or 0), float(s.active_score or 0)))
        score = max(float(best.action_score or 0), float(best.active_score or 0))
        previous_focus = float(candidate.second or 0)
        candidate.second = float(best.second or 0)
        candidate.confidence_score = min(0.9, float(candidate.confidence_score or 0) + min(0.05, score * 0.05))
        candidate.confidence_label = confidence_label(candidate.confidence_score)
        evidence.update({
            "visual_focus_second": round(float(best.second or 0), 2),
            "visual_activity_score": round(score, 3),
            "dense_visual_samples_in_bracket": len(inside),
            "previous_focus_second": round(previous_focus, 2),
            "time_precision": "best_of_dense_vision_samples_inside_score_bracket",
        })
        candidate.evidence_json = json.dumps(evidence, ensure_ascii=False)
        candidate.summary = (
            (candidate.summary or "").split(" Dense vision refinement:")[0].split(" Instant affiné par la vision :")[0]
            + f" Instant affiné par la vision : {dec(best.second or 0)} s"
            + f" ({len(inside)} {'image échantillonnée' if len(inside) < 2 else 'images échantillonnées'}"
            + " entre les deux lectures du score), à vérifier."
        )
        refined += 1
    if refined:
        db.commit()
    return refined


def run_complete_analysis(db, match, upload_dir: Path, evidence_dir: Path, *, include_audio: bool = True):
    """Run dense Vision/OCR only on a video file explicitly uploaded to AquaMetric.

    Third-party players such as YouTube remain reference-only: AquaMetric embeds the
    source and can keep timestamp/bookmark evidence, but it never downloads/copies
    those pixels on the server. This avoids bot/cookie extraction failures and keeps
    third-party evidence provenance explicit.
    """
    if match.video_source != "upload" or not match.video_path:
        if match.video_url:
            raise RapidAnalysisError(
                "Cette vidéo tierce est en mode référence sécurisé : lecteur intégré + timestamps/bookmarks, "
                "sans téléchargement serveur. Pour Vision/OCR, clips, images et mesures automatiques pixel, "
                "téléverse le fichier vidéo que tu possèdes."
            )
        raise RapidAnalysisError("Aucune vidéo téléversée exploitable n'est associée à ce match.")

    source_path = Path(upload_dir) / Path(match.video_path).name
    result = run_rapid_analysis(
        db,
        match,
        source_path,
        Path(evidence_dir),
        include_audio=include_audio,
        visual_samples=360,
        ocr_samples=96,
        source_kind="upload",
        persist_visual_artifacts=True,
    )
    refined = _refine_score_change_focus(db, result.get("vision"), result.get("autonomy"))
    if refined:
        result.setdefault("summary", {})["score_change_timestamps_refined"] = refined
    from services.video_action_runner import play_windows, run_video_actions
    # Moteur vidéo payant seulement sur les périodes de jeu repérées par la lecture locale du tableau ci-dessus.
    result["video_actions"] = run_video_actions(db, match, source_path, play_windows=play_windows(db, match))
    # P3-92 : les extraits « preuve exacte » (build_exact_evidence_pack avec EXACT_EVIDENCE) sont découpés APRÈS la
    # galerie profonde par le flux d'import (video_action_routes._upload_analysis), pour ne combler que ses trous au
    # lieu de redécouper les mêmes instants.
    return result


EXACT_EVIDENCE = dict(max_verified_events=32, max_candidates=28)
