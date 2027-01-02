from __future__ import annotations

import csv
import io
import json
import os
import re
import zipfile
from pathlib import Path

from sqlalchemy import func, select

from models import (
    AutonomousAnalysis,
    AutonomousEventCandidate,
    MediaArtifact,
    VisionAnalysis,
    VisionSample,
)
from services.candidate_text import fr_summary
from services.media import MediaGenerationError, create_clip, create_screenshot
from services.rating_labels import dec
from services.tactical_engine import analyze_match_tactics
from services.vision_baseline import MIN_MOTION_FOR_MOMENT
from services.video_moment import match_youtube_parts, remote_links, segment_embed


PRIORITY = {
    "verified": 0,
    "automatic": 1,
    "tactical": 2,
    "vision_peak": 3,
    "active_window": 4,
}

INTERESTING_EVENTS = {
    "goal", "assist", "key_pass", "action_created", "shot_on_target", "shot_off_target",
    "shot_blocked", "save", "block", "turnover", "bad_pass", "interception", "recovery",
    "exclusion_earned", "exclusion_committed", "penalty_earned", "penalty_committed",
    "duel_won", "duel_lost", "counterattack_start", "defensive_recovery_start",
    "fast_recovery", "late_recovery", "power_play_start", "penalty_kill_start",
}


def _safe_json(raw, fallback):
    try:
        value = json.loads(raw or "")
        return value if isinstance(value, type(fallback)) else fallback
    except Exception:
        return fallback


def _latest(db, model, match_id: int):
    return db.scalar(
        select(model)
        .where(model.match_id == match_id)
        .order_by(model.created_at.desc(), model.id.desc())
    )


def part_analyses(db, match, model, latest) -> list[tuple]:
    """P1-2521 : match en plusieurs liens YouTube capturés partie par partie (la dernière analyse est celle d'une
    capture de partie) : ``[(analyse, début de la partie dans la chronologie du match, n° de partie)]`` — la plus
    récente de chaque partie, comme le rapport agrégé. Avant, seule la dernière capture était lue et ses instants (ceux
    de la vidéo de sa partie) pris pour des instants du match : galerie et ``sequence_manifest.csv`` sans les buts
    candidats des autres parties, lien « replay source » vers la MAUVAISE vidéo (partie 1 au lieu de la partie 2).
    Hors de ce cas : ``[(latest, 0.0, None)]`` (instants inchangés)."""
    if latest is None:
        return []
    plain = [(latest, 0.0, None)]
    if getattr(match, "video_path", None):
        return plain
    try:
        from match_stats_models import MatchCapturePart
        from match_stats_routes import _youtube_parts
        from services.youtube_parts import capture_offset
        parts = _youtube_parts(db, match.id)
        if len(parts) < 2:
            return plain
        rows = db.scalars(select(MatchCapturePart).where(MatchCapturePart.match_id == match.id)
                          .order_by(MatchCapturePart.id)).all()
    except Exception:
        return plain
    attr = "vision_id" if model is VisionAnalysis else "autonomous_id"
    if not any(getattr(r, attr) == latest.id for r in rows):
        return plain
    per_part = {}
    for r in rows:  # la plus récente de chaque partie gagne
        offset = capture_offset(parts, int(r.part or 0), r.offset_s)
        if getattr(r, attr) and offset is not None:
            per_part[int(r.part)] = (getattr(r, attr), float(offset))
    out = []
    for part, (analysis_id, offset) in sorted(per_part.items()):
        analysis = db.get(model, analysis_id)
        if analysis is not None and analysis.match_id == match.id:
            out.append((analysis, offset, part))
    return out or plain


def _aggregate_candidate_keys(db, match) -> list[tuple[float, str]] | None:
    """P1-2521 : (instant, type) des candidats du rapport agrégé des parties YouTube (doublons d'un passage revu retirés,
    ``youtube_parts._drop_overlap_duplicates``) ; None si le rapport n'est pas agrégé ou illisible (rien n'est filtré)."""
    try:
        from services.analysis_product import cached_snapshot
        snapshot = cached_snapshot(db, match) or {}
    except Exception:
        return None
    if not snapshot.get("youtube_capture_parts"):
        return None
    out = []
    for c in (snapshot.get("automatic") or {}).get("candidates") or []:
        try:
            out.append((float(c.get("second")), str(c.get("event_type") or "")))
        except (AttributeError, TypeError, ValueError):
            continue
    return out


def _in_part(target: dict, offset: float, part) -> dict:
    """P1-2521 : cible d'une capture de partie recalée sur la chronologie du match (instant local gardé)."""
    if part is None:
        return target
    local = target["second"]
    target.update(second=round(local + offset, 2), start_second=round(target["start_second"] + offset, 2),
                  end_second=round(target["end_second"] + offset, 2), youtube_part=part, local_second=local,
                  key=f"{target['key']}:p{part}")
    return target


def _label(value: str) -> str:
    """Libellé français d'un type d'événement (P3-65 : « Unclassified Action Candidate » affiché en anglais)."""
    from services.event_labels import event_label
    return event_label(value) if value else "Séquence"


def _candidate_title(value: str) -> str:
    """« Candidat · But » ; libellé disant déjà « à vérifier » : pas de préfixe redondant (comme analysis_product._title)."""
    label = _label(value)
    return label if "vérifier" in label else f"Candidat · {label}"


def _phase_label(value: str) -> str:
    from services.event_labels import phase_label
    return phase_label(value) if value else "Séquence"


def _confidence_value(value, default: float = 1.0) -> float:
    """Normalize numeric and historical text confidence values without crashing."""
    if value is None or value == "":
        return default
    try:
        return max(0.0, min(1.0, float(value)))
    except (TypeError, ValueError):
        label = str(value).strip().upper()
        return {
            "CONFIRMED": 1.0,
            "VERIFIED": 1.0,
            "HIGH": 0.9,
            "HAUTE": 0.9,
            "MEDIUM": 0.72,
            "MOYENNE": 0.72,
            "LOW": 0.45,
            "FAIBLE": 0.45,
            "ESTIMATED": 0.55,
            "CANDIDATE": 0.5,
        }.get(label, default)


def _confidence_label(value: float) -> str:
    if value >= 0.86:
        return "HAUTE"
    if value >= 0.68:
        return "MOYENNE"
    return "FAIBLE"


def _window(second: float, before: float = 4.0, after: float = 6.0):
    second = max(0.0, float(second or 0))
    return max(0.0, second - before), second + after


def _target(
    *,
    kind: str,
    second: float,
    title: str,
    summary: str,
    confidence: float,
    event_id: int | None = None,
    phase: str = "",
    start_second: float | None = None,
    end_second: float | None = None,
    source: str = "",
):
    start, end = _window(second)
    if start_second is not None:
        start = max(0.0, float(start_second))
    if end_second is not None:
        end = max(start + 0.5, float(end_second))
    confidence = _confidence_value(confidence, 0.0)
    return {
        "key": f"{kind}:{event_id or 't'}:{float(second):.2f}",
        "kind": kind,
        "priority": PRIORITY.get(kind, 9),
        "event_id": event_id,
        "second": round(float(second), 2),
        "start_second": round(start, 2),
        "end_second": round(end, 2),
        "title": title,
        "summary": fr_summary(summary),
        "confidence": round(confidence, 3),
        "confidence_label": _confidence_label(confidence),
        "phase": phase or "",
        "source": source or kind,
        "aliases": [],
    }


def _partition_playback_windows(rows: list[dict]) -> list[dict]:
    """Make sequence playback mutually exclusive on the source timeline.

    Evidence generators often describe overlapping context windows around nearby
    actions. Showing those raw windows as independent players makes the same video
    seconds play repeatedly and can make a sequence appear to continue into the
    next action. We keep the evidence focus but partition playback at the midpoint
    between consecutive focuses so one source second belongs to at most one card.
    """
    if not rows:
        return rows
    rows.sort(key=lambda r: float(r["second"]))
    if len(rows) == 1:
        return rows

    boundaries = [
        (float(left["second"]) + float(right["second"])) / 2.0
        for left, right in zip(rows, rows[1:])
    ]
    for index, row in enumerate(rows):
        original_start = float(row["start_second"])
        original_end = float(row["end_second"])
        left_boundary = boundaries[index - 1] if index > 0 else original_start
        right_boundary = boundaries[index] if index < len(boundaries) else original_end
        start = max(original_start, left_boundary)
        end = min(original_end, right_boundary)

        # The normal dedupe gap leaves enough room, but keep a stable fallback for
        # pathological imported timestamps while still preserving non-overlap.
        if end <= start:
            start = max(0.0, left_boundary)
            end = max(start + 0.25, right_boundary)
        if abs(start - original_start) > 0.01 or abs(end - original_end) > 0.01:
            row["untrimmed_start_second"] = round(original_start, 2)
            row["untrimmed_end_second"] = round(original_end, 2)
            row["playback_partitioned"] = True
        row["start_second"] = round(start, 2)
        row["end_second"] = round(end, 2)
    return rows


def _dedupe_targets(rows: list[dict], *, min_gap: float = 2.0, max_total: int = 72) -> list[dict]:
    ranked = sorted(rows, key=lambda r: (r["priority"], -r["confidence"], r["second"]))
    kept: list[dict] = []
    for row in ranked:
        nearest = next((x for x in kept if abs(float(x["second"]) - float(row["second"])) <= min_gap), None)
        if nearest:
            if row["title"] != nearest["title"]:
                nearest["aliases"].append({"kind": row["kind"], "title": row["title"], "summary": row["summary"]})
            nearest["start_second"] = min(nearest["start_second"], row["start_second"])
            nearest["end_second"] = max(nearest["end_second"], row["end_second"])
            continue
        kept.append(row)
        if len(kept) >= max_total:
            break
    kept.sort(key=lambda r: r["second"])
    return _partition_playback_windows(kept)


def _event_target(event) -> dict:
    """Événement du match -> carte ; seul un événement CONFIRMED/VERIFIED est présenté comme confirmé.

    Même règle que ``services.event_evidence.verified_events`` : un événement d'une autre confiance
    (ESTIMATED, LOW…) reste une séquence à vérifier, jamais un « Événement confirmé ».
    """
    confirmed = str(getattr(event, "confidence", "CONFIRMED") or "").upper() in {"CONFIRMED", "VERIFIED"}
    confidence = _confidence_value(event.confidence, 1.0 if confirmed else 0.5)
    meta = getattr(event, "context_meta", None)
    phase = getattr(meta, "phase_tag", "") if meta else ""
    player = event.player.name if getattr(event, "player", None) else ""
    suffix = f" · {player}" if player else ""
    if confirmed:
        title = f"{_label(event.event_type)}{suffix}"
        summary = event.note or "Événement confirmé utilisé dans les résultats Ultimate."
    else:
        title = f"{_candidate_title(event.event_type)}{suffix}"
        summary = ((event.note + " · ") if event.note else "") + "Événement non confirmé : à vérifier dans la vidéo."
    return _target(
        kind="verified" if confirmed else "automatic",
        second=float(event.second or 0),
        title=title,
        summary=summary,
        confidence=min(confidence, 1.0 if confirmed else 0.85),
        event_id=event.id,
        phase=phase,
        source=event.source or ("verified_event" if confirmed else "unconfirmed_event"),
    )


def collect_sequence_targets(db, match, *, max_total: int = 72) -> list[dict]:
    """Build the densest evidence-first review timeline available for one match."""
    rows: list[dict] = []
    from services.video_action_report import action_report
    actions = action_report(db, match)
    for action in sorted(actions["events"], key=lambda row: row["confidence"], reverse=True)[:72]:
        if not action["counted"]:
            continue
        rows.append(_target(kind="automatic", second=action["second"],
                            title=f"{action['label']} · {action['identity']} · automatique",
                            summary=action["evidence"], confidence=action["confidence"],
                            phase=action["phase"], source="video_action_model"))

    for event in sorted(list(match.events or []), key=lambda e: float(e.second or 0)):
        if event.event_type not in INTERESTING_EVENTS:
            continue
        rows.append(_event_target(event))

    auto_parts = part_analyses(db, match, AutonomousAnalysis, _latest(db, AutonomousAnalysis, match.id))
    kept_keys = _aggregate_candidate_keys(db, match) if any(p for _a, _o, p in auto_parts) else None
    for auto, offset, part in auto_parts:
        candidates = db.scalars(
            select(AutonomousEventCandidate)
            .where(AutonomousEventCandidate.analysis_id == auto.id)
            .order_by(AutonomousEventCandidate.confidence_score.desc(), AutonomousEventCandidate.second)
            .limit(40)
        ).all()
        for candidate in candidates:
            if kept_keys is not None and not any(
                    t == candidate.event_type and abs(sec - (float(candidate.second or 0) + offset)) <= 0.6
                    for sec, t in kept_keys):
                continue  # P1-2521 : doublon d'un passage revu (vidéo suivante qui remontre la précédente) retiré de l'agrégat
            rows.append(_in_part(_target(
                kind="automatic",
                second=float(candidate.second or 0),
                title=_candidate_title(candidate.event_type),
                summary=candidate.summary or "Moment automatique à vérifier.",
                confidence=_confidence_value(candidate.confidence_score, 0.0),
                source=candidate.source or "automatic_candidate",
            ), offset, part))

    tactical = analyze_match_tactics(match)
    for seq in tactical.get("sequences", []) or []:
        start = float(seq.get("start", 0) or 0)
        duration = max(1.0, float(seq.get("duration", 0) or 0))
        shot_offset = seq.get("time_to_first_shot")
        if shot_offset is not None:
            focus = start + max(0.0, min(duration, float(shot_offset)))
        else:
            focus = start + min(duration * 0.5, 6.0)
        phase = str(seq.get("phase") or "tactical")
        summary_bits = [
            f"{int(seq.get('passes', 0) or 0)} passes taguées",
            f"{int(seq.get('shots_for', 0) or 0)} tirs",
            f"{int(seq.get('goals_for', 0) or 0)} buts",
            f"{int(seq.get('losses_for', 0) or 0)} pertes",
        ]
        rows.append(_target(
            kind="tactical",
            second=focus,
            title=f"Séquence tactique · {_phase_label(phase)}",
            summary=" · ".join(summary_bits),
            confidence=0.92 if seq.get("events") else 0.72,
            phase=phase,
            start_second=start,
            end_second=start + duration,
            source="tactical_engine",
        ))

    for vision, v_offset, v_part in part_analyses(db, match, VisionAnalysis, _latest(db, VisionAnalysis, match.id)):
        samples = db.scalars(
            select(VisionSample)
            .where(VisionSample.analysis_id == vision.id)
            .order_by(VisionSample.action_score.desc(), VisionSample.second)
            .limit(100)
        ).all()
        selected: list[VisionSample] = []
        # P2-2800 (sonde 720 `sonde_un_fichier_pause.py --tm-exclusion --tm-vide 20 …`) : plan figé (limite « Aucun mouvement
        # mesurable … ni aucun moment d'action n'est proposé ») dont le bandeau disparaît pendant un temps mort : deux sauts
        # d'image devenaient des « Pic d'activité visuelle » (galerie de la page résultat). Même règle que
        # ``vision_baseline`` (P2-2631) : vidéo classée figée ET mouvement moyen des échantillons sous le seuil → aucun pic.
        if str(getattr(vision, "video_type", "") or "") == "still_video_candidate":
            mean_motion = db.scalar(
                select(func.avg(VisionSample.motion_score)).where(VisionSample.analysis_id == vision.id)
            )
            if mean_motion is not None and float(mean_motion) < MIN_MOTION_FOR_MOMENT:
                samples = []
        for sample in samples:
            if float(sample.active_score or 0) < 0.34:
                continue
            # P1-531 : même règle que ``vision_baseline._interesting_moments`` (P1-378) — sans mouvement mesurable
            # (plan figé, eau immobile), un « pic d'activité » ne reflète que la couleur de l'eau : jamais proposé.
            if float(sample.motion_score or 0) < MIN_MOTION_FOR_MOMENT:
                continue
            if any(abs(float(sample.second or 0) - float(other.second or 0)) < 4.0 for other in selected):
                continue
            selected.append(sample)
            if len(selected) >= 28:
                break
        for sample in selected:
            score = max(float(sample.action_score or 0), float(sample.active_score or 0))
            rows.append(_in_part(_target(
                kind="vision_peak",
                second=float(sample.second or 0),
                title="Pic d'activité visuelle",
                summary=(
                    f"Signal visuel : action {dec(sample.action_score or 0, 2)}, "
                    f"activité {dec(sample.active_score or 0, 2)}, mouvement {dec(sample.motion_score or 0, 2)}. "
                    "À contrôler : ce signal n'est pas un événement sportif confirmé."
                ),
                confidence=min(0.78, max(0.35, score)),
                source="vision_sample",
            ), v_offset, v_part))

        for window in (_safe_json(vision.active_windows_json, []) or [])[:24]:
            start = float(window.get("start", 0) or 0)
            end = float(window.get("end", start + 1) or start + 1)
            duration = max(0.5, end - start)
            if duration < 4.0:
                continue
            focus = start + duration / 2.0
            rows.append(_in_part(_target(
                kind="active_window",
                second=focus,
                title="Fenêtre de jeu actif",
                summary=f"Fenêtre visuelle active estimée sur {dec(duration)} s. À vérifier dans la vidéo.",
                confidence=_confidence_value(window.get("confidence", 0.45), 0.45),
                start_second=start,
                end_second=end,
                source="vision_active_window",
            ), v_offset, v_part))

    return _dedupe_targets(rows, max_total=max_total)


def _artifact_exists(match, source: str, artifact_type: str, second: float) -> bool:
    return any(
        str(a.source or "") == source
        and a.artifact_type == artifact_type
        and abs(float(a.second or 0) - float(second)) <= 0.45
        for a in list(match.media_artifacts or [])
    )


def _drop_missing_local_media(db, match, evidence_dir: Path) -> int:
    """P2-296 : extraits / images dont l'enregistrement existe mais dont le fichier a disparu (dossier de preuves
    effacé — hébergement temporaire, disque nettoyé — alors que la base est conservée). Sans ce nettoyage,
    ``_artifact_exists`` les croyait présents : ni l'analyse relancée ni l'export .zip ne les recréaient, et la galerie
    restait sans extrait. Seules les fiches produites par ce module (``analysis_deep_*``) sont retirées, pour être
    recréées depuis la vidéo importée toujours présente."""
    stale = [
        a for a in list(match.media_artifacts or [])
        if str(a.source or "").startswith("analysis_deep_")
        and a.artifact_type in {"clip", "screenshot"}
        and a.file_path
        and not (Path(evidence_dir) / Path(a.file_path).name).is_file()
    ]
    for artifact in stale:
        db.delete(artifact)
    if stale:
        db.flush()
        db.expire(match, ["media_artifacts"])
    return len(stale)


def pending_local_media(db, match, upload_dir: Path, evidence_dir: Path, *, max_targets: int = 72,
                        max_clips: int = 24, max_image_targets: int = 48, triple_frames: int = 18) -> int:
    """P2-297 : nombre d'extraits / images que ``materialize_deep_sequence_pack`` découperait avec ces réglages (mêmes
    conditions, rien n'est écrit). Sert à ne PAS découper pendant un téléchargement : 40 buts vérifiés ajoutés après
    l'analyse = 2 min de ffmpeg dans la requête de l'export .zip (mesuré : 122 s)."""
    if not (match.video_source == "upload" and match.video_path):
        return 0
    if not (Path(upload_dir) / Path(match.video_path).name).exists():
        return 0
    evidence_dir = Path(evidence_dir)
    present = [
        a for a in list(match.media_artifacts or [])
        if not (a.artifact_type in {"clip", "screenshot"} and a.file_path
                and str(a.source or "").startswith("analysis_deep_")
                and not (evidence_dir / Path(a.file_path).name).is_file())
    ]
    view = type("_View", (), {"media_artifacts": present})()
    missing = 0
    for index, target in enumerate(collect_sequence_targets(db, match, max_total=max_targets)):
        second = float(target["second"])
        source_base = f"analysis_deep_{target['kind']}"
        if index < max_clips and not _artifact_exists(view, source_base, "clip", second):
            missing += 1
        if index < max_image_targets:
            for marker in (("pre", "focus", "post") if index < triple_frames else ("focus",)):
                if not _artifact_exists(view, f"{source_base}_{marker}", "screenshot", second):
                    missing += 1
    return missing


def _youtube_segment_embed(video_url: str, start_second: float, end_second: float) -> str:
    return segment_embed(video_url, start_second, end_second)


def _match_youtube_parts(db, match) -> list[dict]:
    return match_youtube_parts(match, db)


def _remote_links(match, parts: list[dict], start_second: float, end_second: float) -> tuple[str, str]:
    return remote_links(match, start_second, end_second, parts or [])


def materialize_deep_sequence_pack(
    db,
    match,
    upload_dir: Path,
    evidence_dir: Path,
    *,
    max_targets: int = 72,
    max_clips: int = 24,
    max_image_targets: int = 48,
    triple_frames: int = 18,
):
    """Materialize many exact local sequences without confusing candidates with facts."""
    targets = collect_sequence_targets(db, match, max_total=max_targets)
    upload_dir = Path(upload_dir)
    evidence_dir = Path(evidence_dir)
    local_video = match.video_source == "upload" and bool(match.video_path)
    source_path = upload_dir / Path(match.video_path).name if local_video else None
    if local_video and (not source_path or not source_path.exists()):
        local_video = False

    youtube_parts = [] if local_video else _match_youtube_parts(db, match)
    if local_video:
        _drop_missing_local_media(db, match, evidence_dir)
    created = 0
    for index, target in enumerate(targets):
        second = float(target["second"])
        source_base = f"analysis_deep_{target['kind']}"
        if local_video:
            if index < max_clips and not _artifact_exists(match, source_base, "clip", second):
                before = max(2.0, min(6.0, second - float(target["start_second"]) + 1.0))
                after = max(3.0, min(8.0, float(target["end_second"]) - second + 1.0))
                try:
                    media = create_clip(source_path, evidence_dir, second, before=before, after=after)
                    db.add(MediaArtifact(
                        match_id=match.id,
                        event_id=target.get("event_id"),
                        artifact_type="clip",
                        analysis_type=target["kind"],
                        title=target["title"],
                        note=target["summary"][:1200],
                        second=second,
                        start_second=media.start_second,
                        end_second=media.end_second,
                        file_path=media.filename,
                        mime_type=media.mime_type,
                        is_downloadable=True,
                        source=source_base,
                    ))
                    created += 1
                except MediaGenerationError:
                    pass

            if index < max_image_targets:
                offsets = [0.0]
                if index < triple_frames:
                    offsets = [-2.0, 0.0, 2.0]
                for offset in offsets:
                    marker = "pre" if offset < 0 else "post" if offset > 0 else "focus"
                    source = f"{source_base}_{marker}"
                    if _artifact_exists(match, source, "screenshot", second):
                        continue
                    actual_second = max(0.0, second + offset)
                    try:
                        media = create_screenshot(source_path, evidence_dir, actual_second)
                        db.add(MediaArtifact(
                            match_id=match.id,
                            event_id=target.get("event_id"),
                            artifact_type="screenshot",
                            analysis_type=target["kind"],
                            title=f"{target['title']} · {'T−2' if offset < 0 else 'T+2' if offset > 0 else 'T0'}",
                            note=target["summary"][:1200],
                            second=second,
                            start_second=actual_second,
                            end_second=actual_second,
                            file_path=media.filename,
                            mime_type=media.mime_type,
                            is_downloadable=True,
                            source=source,
                        ))
                        created += 1
                    except MediaGenerationError:
                        pass
        elif match.video_url:
            source = f"{source_base}_url"
            if _artifact_exists(match, source, "bookmark", second):
                continue
            db.add(MediaArtifact(
                match_id=match.id,
                event_id=target.get("event_id"),
                artifact_type="bookmark",
                analysis_type=target["kind"],
                title=target["title"],
                note=(target["summary"] + " · Fenêtre distante bornée ; aucune copie locale.")[:1200],
                second=second,
                start_second=target["start_second"],
                end_second=target["end_second"],
                external_url=_remote_links(match, youtube_parts, target["start_second"], target["end_second"])[0],
                mime_type="",
                is_downloadable=False,
                source=source,
            ))
            created += 1

    db.commit()
    return {"targets": targets, "created": created}


def sequence_gallery(db, match, *, max_total: int = 72) -> list[dict]:
    targets = collect_sequence_targets(db, match, max_total=max_total)
    artifacts = list(match.media_artifacts or [])
    cards = []
    youtube_parts = _match_youtube_parts(db, match)
    evidence_dir = Path(os.getenv("EVIDENCE_DIR", Path(__file__).resolve().parents[1] / "evidence"))
    for target in targets:
        second = float(target["second"])
        near = [
            a for a in artifacts
            if str(a.source or "").startswith("analysis_deep_")
            and abs(float(a.second or 0) - second) <= 0.55
        ]
        clip = next((a for a in near if a.artifact_type == "clip" and a.file_path
                     and (evidence_dir / Path(a.file_path).name).is_file()), None)
        screenshots = [a for a in near if a.artifact_type == "screenshot" and a.file_path
                       and (evidence_dir / Path(a.file_path).name).is_file()]
        if clip is None or not screenshots:
            # P2-299 : au-delà du quota d'extraits de la galerie (48 sur 72 cibles), un « preuve exacte » découpé pour
            # ce même instant (événement vérifié / candidat, P3-92) était caché : carte « extrait non disponible ».
            exact = [
                a for a in artifacts
                if str(a.source or "").startswith("analysis_exact")
                and abs(float(a.second or 0) - second) <= 0.55 and a.file_path
                and (evidence_dir / Path(a.file_path).name).is_file()
            ]
            exact.sort(key=lambda a: (0 if target.get("event_id") and a.event_id == target.get("event_id") else 1,
                                      a.id or 0))
            if clip is None:
                clip = next((a for a in exact if a.artifact_type == "clip"), None)
            if not screenshots:
                screenshots = [a for a in exact if a.artifact_type == "screenshot"][:1]
        screenshots.sort(key=lambda a: (float(a.start_second or 0), a.id or 0))
        bookmark = next((a for a in near if a.artifact_type == "bookmark" and a.external_url), None)
        start = float(target["start_second"])
        end = float(target["end_second"])
        remote_link, remote_embed = _remote_links(match, youtube_parts, start, end)
        if bookmark and len(youtube_parts) <= 1:
            remote_link = bookmark.external_url  # signet d'une vidéo unique : instant déjà juste
        cards.append({
            **target,
            "start_second": float(clip.start_second) if clip else start,
            "end_second": float(clip.end_second) if clip else end,
            "clip_id": clip.id if clip else None,
            "clip_url": f"/matches/{match.id}/evidence/{clip.id}" if clip else "",
            "clip_note": fr_summary(clip.note) if clip else "",
            "screenshot_urls": [f"/matches/{match.id}/evidence/{a.id}" for a in screenshots],
            "screenshot_ids": [a.id for a in screenshots],
            "external_url": remote_link,
            "segment_embed": remote_embed,
            "local_segment_url": f"/matches/{match.id}/video#t={start:.1f},{end:.1f}" if match.video_source == "upload" and match.video_path else "",
            "downloadable": bool(clip),
        })
    return cards


def sequence_summary(cards: list[dict]) -> dict:
    by_kind = {}
    for card in cards:
        by_kind[card["kind"]] = by_kind.get(card["kind"], 0) + 1
    return {
        "total": len(cards),
        "downloadable_clips": sum(1 for c in cards if c.get("clip_url")),
        "with_images": sum(1 for c in cards if c.get("screenshot_urls")),
        "external_segments": sum(1 for c in cards if c.get("segment_embed") or c.get("external_url")),
        "by_kind": by_kind,
    }


def _csv_text(headers, rows):
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=headers, extrasaction="ignore")
    writer.writeheader()
    from analytics.csv_safe import safe_dict
    for row in rows:
        writer.writerow(safe_dict(row))  # P1-615 : noms / notes (import, sources web, IA) jamais exécutés comme formules
    return buf.getvalue()


def append_sequence_manifest(zip_buffer: io.BytesIO, cards: list[dict], root: str, file_parts: list | None = None):
    """Append the complete sequence catalogue to an already-built AquaMetric ZIP.

    P2-1450 : vidéo assemblée depuis plusieurs fichiers (``file_parts``, au moins 2) → colonnes ``fichier_partie`` /
    ``instant_fichier_s`` (instant de la carte dans son fichier d'origine), comme les autres CSV du dossier (P2-527)."""
    from services.analysis_product import PART_COLS, _with_file_part
    file_parts = file_parts if file_parts and len(file_parts) >= 2 else []
    zip_buffer.seek(0, io.SEEK_END)
    rows = []
    for card in cards:
        rows.append({
            "kind": card["kind"],
            "title": card["title"],
            "second": card["second"],
            "start_second": card["start_second"],
            "end_second": card["end_second"],
            "confidence": card["confidence"],
            "confidence_label": card["confidence_label"],
            "phase": card["phase"],
            "source": card["source"],
            "downloadable": card["downloadable"],
            "external_url": card.get("external_url", ""),
            "summary": card["summary"],
        })
    rows = _with_file_part(rows, file_parts)
    # P1-2521 : match en plusieurs liens YouTube : partie et instant dans la vidéo de la partie (``second`` = chronologie)
    link_cols = ["partie_youtube", "instant_partie_s"] if any(c.get("youtube_part") for c in cards) else []
    if link_cols:
        for row, card in zip(rows, cards):
            row.update(partie_youtube=card.get("youtube_part") or "", instant_partie_s=card.get("local_second", ""))
    readme_extra = ("second / start_second / end_second = chronologie du match en plusieurs liens YouTube ; partie_youtube "
                    "et instant_partie_s = lien et instant dans sa vidéo (les fenêtres « entre … s et … s » des résumés "
                    "sont des instants de la vidéo de la partie).\n" if link_cols else "")
    with zipfile.ZipFile(zip_buffer, "a", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            f"{root}/04_sequences/sequence_manifest.csv",
            _csv_text(
                ["kind", "title", "second", "start_second", "end_second", "confidence", "confidence_label", "phase", "source", "downloadable", "external_url", "summary"]
                + (PART_COLS if file_parts else []) + link_cols,
                rows,
            ),
        )
        archive.writestr(
            f"{root}/04_sequences/sequence_manifest.json",
            json.dumps(cards, ensure_ascii=False, indent=2, default=str),
        )
        archive.writestr(
            f"{root}/04_sequences/README.txt",
            "verified = fait confirmé ; automatic = candidat automatique ; tactical = séquence dérivée des événements tagués ; vision_peak/active_window = signaux visuels à contrôler. Les fenêtres de lecture sont partitionnées pour éviter tout doublon temporel entre cartes.\n" + readme_extra,
        )
    zip_buffer.seek(0)
    return zip_buffer
