from __future__ import annotations

import csv
import html
import io
import json
import re
import zipfile
from pathlib import Path
from urllib.parse import urlencode, urlparse, parse_qsl, urlunparse

from sqlalchemy import select

from models import (
    AnalysisJob,
    AutonomousAnalysis,
    AutonomousEventCandidate,
    LibraryPlayerMatchStat,
    MatchLibraryItem,
    MediaArtifact,
    VisionAnalysis,
)
from services.media import create_clip, create_screenshot, MediaGenerationError
from services.rapid_match_analysis import run_rapid_analysis, RapidAnalysisError
from services.tactical_engine import analyze_match_tactics
from services.ultimate_analytics import ultimate_match_report
from services.video import timestamped_video_url, youtube_embed


INTERESTING_EVENT_TYPES = {
    "goal", "shot_on_target", "shot_off_target", "shot_blocked", "save", "block",
    "turnover", "bad_pass", "interception", "recovery", "exclusion_earned",
    "exclusion_committed", "penalty_earned", "key_pass", "assist", "duel_won",
    "duel_lost", "fast_recovery", "late_recovery",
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


def _slug(value: str) -> str:
    value = re.sub(r"[^A-Za-z0-9._-]+", "_", value or "")
    return value.strip("_")[:80] or "match"


def youtube_segment_embed(video_url: str, start_second: float, end_second: float) -> str:
    """Return an iframe URL constrained to the exact review window when YouTube supports it."""
    base = youtube_embed(video_url)
    if not base:
        return ""
    parsed = urlparse(base)
    params = dict(parse_qsl(parsed.query, keep_blank_values=True))
    start = max(0, int(float(start_second or 0)))
    end = max(start + 1, int(float(end_second or start + 1)))
    params.update({"start": str(start), "end": str(end), "rel": "0"})
    return urlunparse(parsed._replace(query=urlencode(params)))


def _analysis_type(event_type: str) -> str:
    if event_type in {"turnover", "bad_pass", "interception", "recovery", "fast_recovery", "late_recovery"}:
        return "transition"
    if event_type in {"block", "exclusion_earned", "exclusion_committed", "penalty_earned"}:
        return "tactic"
    return "action"


def _title(event_type: str, prefix: str = "") -> str:
    label = (event_type or "study moment").replace("_", " ").strip().title()
    return f"{prefix}{label}".strip()


def _artifact_exists(match, *, event_id=None, second=None, artifact_type=None, source_prefix="analysis_exact"):
    for artifact in list(getattr(match, "media_artifacts", []) or []):
        if not str(getattr(artifact, "source", "") or "").startswith(source_prefix):
            continue
        if event_id is not None and artifact.event_id != event_id:
            continue
        if second is not None and abs(float(artifact.second or 0) - float(second)) > 0.35:
            continue
        if artifact_type and artifact.artifact_type != artifact_type:
            continue
        return True
    return False


def build_exact_evidence_pack(
    db,
    match,
    upload_dir: Path,
    evidence_dir: Path,
    *,
    max_verified_events: int = 16,
    max_candidates: int = 8,
):
    """Create media that corresponds to the exact timestamp of the evidence it represents.

    Owned uploads get a short clip + freeze frame. Third-party URLs never get a fake image:
    only a bounded/timestamped reference is stored.
    """
    upload_dir = Path(upload_dir)
    evidence_dir = Path(evidence_dir)
    created = []

    events = [
        e for e in sorted(list(match.events or []), key=lambda row: float(row.second or 0))
        if e.event_type in INTERESTING_EVENT_TYPES
    ][:max_verified_events]

    latest_auto = _latest(db, AutonomousAnalysis, match.id)
    candidates = []
    if latest_auto:
        candidates = db.scalars(
            select(AutonomousEventCandidate)
            .where(AutonomousEventCandidate.analysis_id == latest_auto.id)
            .order_by(AutonomousEventCandidate.confidence_score.desc(), AutonomousEventCandidate.second)
            .limit(max_candidates)
        ).all()
        candidates = sorted(candidates, key=lambda row: float(row.second or 0))

    local_video = match.video_source == "upload" and bool(match.video_path)
    source_path = upload_dir / Path(match.video_path).name if local_video else None
    if local_video and (not source_path or not source_path.exists()):
        local_video = False

    for event in events:
        second = float(event.second or 0)
        analysis_type = _analysis_type(event.event_type)
        if local_video:
            if not _artifact_exists(match, event_id=event.id, artifact_type="clip"):
                try:
                    media = create_clip(source_path, evidence_dir, second, before=3.0, after=5.0)
                    artifact = MediaArtifact(
                        match_id=match.id, event_id=event.id, artifact_type="clip",
                        analysis_type=analysis_type, title=_title(event.event_type),
                        note=event.note or "Séquence centrée exactement sur l'événement confirmé.",
                        second=second, start_second=media.start_second, end_second=media.end_second,
                        file_path=media.filename, mime_type=media.mime_type, is_downloadable=True,
                        source="analysis_exact_event",
                    )
                    db.add(artifact); created.append(artifact)
                except MediaGenerationError:
                    pass
            if not _artifact_exists(match, event_id=event.id, artifact_type="screenshot"):
                try:
                    media = create_screenshot(source_path, evidence_dir, second)
                    artifact = MediaArtifact(
                        match_id=match.id, event_id=event.id, artifact_type="screenshot",
                        analysis_type=analysis_type, title=f"Image · {_title(event.event_type)}",
                        note="Arrêt sur image au timestamp exact de l'événement confirmé.",
                        second=second, start_second=second, end_second=second,
                        file_path=media.filename, mime_type=media.mime_type, is_downloadable=True,
                        source="analysis_exact_event",
                    )
                    db.add(artifact); created.append(artifact)
                except MediaGenerationError:
                    pass
        elif match.video_url and not _artifact_exists(match, event_id=event.id, artifact_type="bookmark"):
            start = max(0.0, second - 3.0)
            end = second + 5.0
            artifact = MediaArtifact(
                match_id=match.id, event_id=event.id, artifact_type="bookmark",
                analysis_type=analysis_type, title=_title(event.event_type),
                note="Séquence distante bornée par timestamps. Aucune image locale n'est inventée.",
                second=second, start_second=start, end_second=end,
                external_url=timestamped_video_url(match.video_url, start),
                is_downloadable=False, source="analysis_exact_event_url",
            )
            db.add(artifact); created.append(artifact)

    if local_video:
        for candidate in candidates:
            second = float(candidate.second or 0)
            label = _title(candidate.event_type, "Candidat · ")
            note = f"{candidate.summary} · Confiance {candidate.confidence_label}. Candidat automatique, non promu en fait confirmé."
            if not _artifact_exists(match, second=second, artifact_type="clip", source_prefix="analysis_exact_candidate"):
                try:
                    media = create_clip(source_path, evidence_dir, second, before=2.5, after=4.5)
                    artifact = MediaArtifact(
                        match_id=match.id, artifact_type="clip", analysis_type="action",
                        title=label, note=note, second=second,
                        start_second=media.start_second, end_second=media.end_second,
                        file_path=media.filename, mime_type=media.mime_type, is_downloadable=True,
                        source="analysis_exact_candidate",
                    )
                    db.add(artifact); created.append(artifact)
                except MediaGenerationError:
                    pass
            if not _artifact_exists(match, second=second, artifact_type="screenshot", source_prefix="analysis_exact_candidate"):
                try:
                    media = create_screenshot(source_path, evidence_dir, second)
                    artifact = MediaArtifact(
                        match_id=match.id, artifact_type="screenshot", analysis_type="action",
                        title=f"Image · {label}", note=note, second=second,
                        start_second=second, end_second=second,
                        file_path=media.filename, mime_type=media.mime_type, is_downloadable=True,
                        source="analysis_exact_candidate",
                    )
                    db.add(artifact); created.append(artifact)
                except MediaGenerationError:
                    pass

    db.commit()
    return created


def _public_reference(db, match):
    wanted = {str(match.team.name or "").strip().lower(), str(match.opponent or "").strip().lower()}
    best = None
    best_score = -1
    for item in db.scalars(select(MatchLibraryItem).order_by(MatchLibraryItem.id.desc())).all():
        pair = {str(item.team_a or "").strip().lower(), str(item.team_b or "").strip().lower()}
        score = 0
        if pair == wanted:
            score += 10
        elif wanted and all(any(token and token in name for name in pair) for token in wanted):
            score += 5
        if match.competition and item.competition and match.competition.lower() in item.competition.lower():
            score += 2
        if score > best_score:
            best, best_score = item, score
    return best if best_score >= 5 else None


def _reference_payload(db, item):
    if not item:
        return None
    player_rows = db.scalars(
        select(LibraryPlayerMatchStat)
        .where(LibraryPlayerMatchStat.library_match_id == item.id)
        .order_by(LibraryPlayerMatchStat.team_name, LibraryPlayerMatchStat.player_name)
    ).all()
    return {
        "id": item.id,
        "title": item.title,
        "competition": item.competition,
        "season": item.season,
        "team_a": item.team_a,
        "team_b": item.team_b,
        "score_a": item.score_a,
        "score_b": item.score_b,
        "quarters": _safe_json(item.quarter_scores_json, []),
        "team_stats": _safe_json(item.team_stats_json, {}),
        "official_source_url": item.official_source_url,
        "video_url": item.video_url,
        "analysis_status": item.analysis_status,
        "tactical_summary": item.tactical_summary,
        "players": [
            {
                "team": row.team_name, "player": row.player_name, "goals": row.goals,
                "shots": row.shots, "assists": row.assists, "steals": row.steals,
                "exclusions": row.exclusions, "saves": row.saves,
                "source_quality": row.source_quality, "note": row.note,
            }
            for row in player_rows
        ],
    }


def analysis_snapshot(db, match):
    vision = _latest(db, VisionAnalysis, match.id)
    auto = _latest(db, AutonomousAnalysis, match.id)
    job = _latest(db, AnalysisJob, match.id)
    candidates = []
    if auto:
        candidates = db.scalars(
            select(AutonomousEventCandidate)
            .where(AutonomousEventCandidate.analysis_id == auto.id)
            .order_by(AutonomousEventCandidate.second)
        ).all()
    reference = _reference_payload(db, _public_reference(db, match))

    artifacts = sorted(list(match.media_artifacts or []), key=lambda row: (float(row.second or 0), row.id or 0))
    artifact_rows = []
    for a in artifacts:
        artifact_rows.append({
            "id": a.id, "event_id": a.event_id, "artifact_type": a.artifact_type,
            "analysis_type": a.analysis_type, "title": a.title, "note": a.note,
            "second": float(a.second or 0), "start_second": float(a.start_second or 0),
            "end_second": float(a.end_second or 0), "file_path": a.file_path,
            "mime_type": a.mime_type, "external_url": a.external_url,
            "downloadable": bool(a.is_downloadable), "source": a.source,
            "segment_embed": youtube_segment_embed(match.video_url, a.start_second, a.end_second)
                if match.video_url and a.artifact_type == "bookmark" else "",
        })

    candidate_rows = [
        {
            "id": c.id, "second": float(c.second or 0), "event_type": c.event_type,
            "confidence": float(c.confidence_score or 0), "confidence_label": c.confidence_label,
            "summary": c.summary, "evidence": _safe_json(c.evidence_json, {}), "source": c.source,
        }
        for c in candidates
    ]

    snapshot = {
        "ultimate": ultimate_match_report(match),
        "tactical": analyze_match_tactics(match),
        "vision": {
            "available": bool(vision and vision.sample_count),
            "engine": vision.engine_version if vision else "",
            "duration_seconds": float(vision.duration_seconds or 0) if vision else 0,
            "sample_count": int(vision.sample_count or 0) if vision else 0,
            "video_type": vision.video_type if vision else "",
            "confidence": vision.confidence if vision else "",
            "active_seconds": float(vision.active_seconds_estimate or 0) if vision else 0,
            "active_windows": _safe_json(vision.active_windows_json, []) if vision else [],
            "interesting_moments": _safe_json(vision.interesting_moments_json, []) if vision else [],
            "contact_sheet_file": vision.contact_sheet_file if vision else "",
            "limitations": _safe_json(vision.limitations_json, []) if vision else [],
        },
        "automatic": {
            "available": bool(auto),
            "engine": auto.engine_version if auto else "",
            "summary": _safe_json(auto.summary_json, {}) if auto else {},
            "periods": _safe_json(auto.periods_json, []) if auto else [],
            "observations": _safe_json(auto.observations_json, []) if auto else [],
            "limitations": _safe_json(auto.limitations_json, []) if auto else [],
            "candidates": candidate_rows,
        },
        "job": {
            "status": job.status if job else "not_run",
            "stage": job.stage if job else "",
            "progress": int(job.progress or 0) if job else 0,
            "message": job.message if job else "",
        },
        "reference": reference,
        "artifacts": artifact_rows,
        "verified_events": [
            {
                "id": e.id, "second": float(e.second or 0), "event_type": e.event_type,
                "player_id": e.player_id, "match_id": e.match_id,
                "player": e.player.name if e.player else "", "confidence": e.confidence,
                "source": e.source, "note": e.note,
                "perspective": getattr(getattr(e, "context_meta", None), "perspective", "for"),
                "phase": getattr(getattr(e, "context_meta", None), "phase_tag", "auto"),
            }
            for e in sorted(list(match.events or []), key=lambda row: float(row.second or 0))
            if str(e.confidence or "").upper() in {"CONFIRMED", "VERIFIED"}
        ],
    }
    # The browser can successfully record a YouTube anti-bot page. In that
    # case neither motion candidates nor apparent scoreboard OCR are sports
    # observations, regardless of capture progress reaching 100%.
    from services.source_match_facts import declared_match_facts
    snapshot["source_facts"] = declared_match_facts(match.video_url or "")
    snapshot["capture_source_quality"] = {}
    if match.video_source == "youtube":
        try:
            from services.capture_report_progress import latest_capture_root
            from services.capture_source_quality import capture_source_quality, capture_is_unverified
            capture_root = latest_capture_root(match)
            if capture_root:
                marker = _safe_json((capture_root / ".v16-report-ready.json").read_text(encoding="utf-8"), {})
                state = _safe_json((capture_root / "progress.json").read_text(encoding="utf-8"), {})
                quality = marker.get("capture_source_quality") or capture_source_quality(capture_root, state)
                snapshot["capture_source_quality"] = quality
                if capture_is_unverified(quality):
                    snapshot["vision"]["available"] = False
                    snapshot["vision"]["limitations"].append(
                        "Capture non validée : images statiques ou écran de vérification du lecteur. "
                        "Les échantillons reçus ne prouvent pas la présence d'un match."
                    )
                    snapshot["vision"]["interesting_moments"] = []
                    snapshot["vision"]["active_windows"] = []
                    snapshot["automatic"]["candidates"] = []
                    snapshot["automatic"]["observations"] = []
                    snapshot["automatic"]["periods"] = []
                    snapshot["automatic"]["summary"]["analysis_outcome"] = "source_unverified"
        except (OSError, ValueError, TypeError, KeyError):
            pass
    from services.analysis_diagnostics import analysis_diagnostics
    snapshot["diagnostics"] = analysis_diagnostics(snapshot["automatic"], snapshot["verified_events"])
    from services.measurement_report import match_statistics
    snapshot["statistics"] = match_statistics(match)
    from services.elite_performance import elite_report
    snapshot["elite_performance"] = elite_report(snapshot["verified_events"])
    from services.video_action_report import action_report
    snapshot["video_actions"] = action_report(db, match)
    if not snapshot["verified_events"] and snapshot["video_actions"].get("derived_events"):
        # R21 : aucune action confirmée -> tableaux de performance calculés sur les détections
        # automatiques et leurs déductions (portée « automatic », signalée dans le rapport).
        snapshot["elite_performance"] = elite_report(snapshot["video_actions"]["derived_events"], scope="automatic")
    _readings = snapshot["video_actions"].get("score_readings") or []
    if _readings and not snapshot["diagnostics"].get("observations"):
        # R21 : lectures du tableau faites par le moteur vidéo (ancienne voie OCR absente).
        final = (snapshot["video_actions"].get("consistency") or {}).get("score_final_lu") or {}
        changes = 0
        prev = None
        for r in _readings:
            pair = (r.get("team_score"), r.get("opponent_score"))
            if None not in pair and prev and pair != prev:
                changes += 1
            if None not in pair:
                prev = pair
        snapshot["diagnostics"].update(
            outcome="partial", observations=len(_readings), goal_candidates=changes,
            message=f"{len(_readings)} lectures du tableau de score par le moteur vidéo ; elles recalent les buts détectés.",
            latest_repeated_score=({"left": final.get("for"), "right": final.get("against"),
                                    "second": float(_readings[-1].get("second") or 0)} if final else None),
            readings=_readings)
    from services.identity_aggregation import build_identity_report
    summary = snapshot["automatic"].get("summary", {})
    snapshot["identity_analysis"] = build_identity_report(summary.get("metric_field_map", {}), snapshot["verified_events"], snapshot["video_actions"], [{"id":p.id,"name":p.name,"cap_number":p.cap_number} for p in match.team.players], summary.get("identity_reviews", {}))
    snapshot["identity_analysis"]["analysis_id"] = auto.id if auto else None
    from services.report_coverage import report_coverage
    snapshot["report_coverage"] = report_coverage(snapshot["verified_events"], snapshot["video_actions"], [{"id":p.id,"name":p.name,"cap_number":p.cap_number} for p in match.team.players])
    from services.defensive_systems import metric_diagnostics
    snapshot["defensive_diagnostics"] = metric_diagnostics(summary.get("metric_field_map", {}), summary.get("identity_reviews", {}))
    snapshot["identity_analysis"]["calibration_revision"] = summary.get("metric_field_map", {}).get("revision", "")
    from services.advanced_motion_report import build as build_advanced_motion
    try:
        snapshot["advanced_motion"] = build_advanced_motion(snapshot)
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
        # Invalid or stale optional evidence must not break the existing report.
        snapshot["advanced_motion"] = {"status": "unavailable", "players": [], "scope": "partial_calibrated_video", "playing_seconds": None}
    from services.collective_review import build as build_collective_review
    try:
        snapshot["collective_review"] = build_collective_review(snapshot, local_source=match.video_source=="upload" and bool(match.video_path))
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
        snapshot["collective_review"] = {"status":"invalid","context":None,"reports":[],"reason":"Séquences incohérentes : revue nécessaire."}
    from services.recovery_review import build as build_recovery_review
    try:
        snapshot["recovery_review"] = build_recovery_review(snapshot, local_source=match.video_source=="upload" and bool(match.video_path))
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
        snapshot["recovery_review"]={"status":"invalid","context":None,"reports":[],"reason":"Revues de repli incohérentes."}
    from services.shot_context_review import build as build_shot_context, primary_events
    try:
        snapshot["primary_shot_events"] = primary_events(db,match,snapshot) if snapshot["advanced_motion"].get("status")=="experimental_partial" else []
        snapshot["shot_context"] = build_shot_context(snapshot,local_source=match.video_source=="upload" and bool(match.video_path))
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
        snapshot["shot_context"]={"status":"invalid","context":None,"rows":[],"reason":"Revues de tir incohérentes."}
    from services.spatial_context_3d import build as build_spatial_3d
    try:
        snapshot["spatial_3d"] = build_spatial_3d(snapshot,local_source=match.video_source=="upload" and bool(match.video_path))
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
        snapshot["spatial_3d"]={"status":"invalid","context":None,"rows":[],"reason":"Simulation 3D incohérente."}
    from services.recognition_quality import audit
    snapshot["recognition_quality"] = audit(snapshot["automatic"], snapshot["video_actions"])
    from services.vision_scan_evidence import report as vision_scan_report
    snapshot["vision_scan_evidence"] = vision_scan_report(db, match)
    from services.local_scan_batch import snapshot_summary
    snapshot["local_scan_batch"] = snapshot_summary(match, summary, snapshot["vision_scan_evidence"])
    from services.possession_window_review import read_report as possession_window_report
    try:
        snapshot["possession_evidence"] = possession_window_report(db, match, auto)
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
        from services.possession_evidence import report as empty_possession_report
        snapshot["possession_evidence"] = dict(empty_possession_report([]),status="invalid",analysis_id=None,sources=[])
    # Basic counters over an empty event set are implementation zeros, not
    # measured match statistics. Apply the same contract to JSON/CSV and HTML.
    for side in ("team", "opponent"):
        basic = snapshot["ultimate"][side]["basic"]
        if not basic.get("events"):
            for key in basic:
                if key != "events":
                    basic[key] = None
    for row in snapshot["ultimate"]["differentials"]:
        for side in ("team", "opponent"):
            row[side] = snapshot["ultimate"][side]["basic"].get(row["key"])
        row["delta"] = row["team"] - row["opponent"] if row["team"] is not None and row["opponent"] is not None else None
    return snapshot


def run_product_analysis(db, match, upload_dir: Path, evidence_dir: Path, *, include_audio: bool = False):
    if match.video_source == "upload" and match.video_path:
        source_path = Path(upload_dir) / Path(match.video_path).name
        result = run_rapid_analysis(
            db, match, source_path, Path(evidence_dir), include_audio=include_audio,
            visual_samples=180, ocr_samples=48,
        )
        build_exact_evidence_pack(db, match, upload_dir, evidence_dir)
        from services.local_scan_batch import attach as attach_local_scan_batch
        attach_local_scan_batch(db, match, source_path, result)
        return result

    if match.video_url:
        reference = _public_reference(db, match)
        event_count = len(list(match.events or []))
        build_exact_evidence_pack(db, match, upload_dir, evidence_dir)
        if reference or event_count:
            status = "url_results_ready"
            message = (
                f"Résultat URL généré avec {event_count} événement(s) vérifié(s)"
                + (" et une référence publique correspondante." if reference else ".")
                + " Les preuves vidéo tierces restent des séquences temporelles exactes, sans capture locale inventée."
            )
        else:
            status = "url_source_ready_needs_evidence"
            message = (
                "La source URL est lisible, mais aucune donnée de match correspondante ni événement horodaté n'est encore prouvé. "
                "AquaMetric n'invente donc ni tirs, ni joueuses, ni images."
            )
        job = AnalysisJob(match_id=match.id, stage="url_analysis", progress=100, status=status, message=message)
        match.status = status
        db.add(job); db.commit()
        return {"job": job}

    job = AnalysisJob(match_id=match.id, stage="analysis", progress=0, status="no_video", message="Aucune source vidéo disponible.")
    match.status = "no_video"
    db.add(job); db.commit()
    return {"job": job}


def _csv_text(headers, rows) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=headers, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow(row)
    return buffer.getvalue()


def _html_report(match, snapshot, export_media=None) -> str:
    from services.video_action_report import attach_export_clips
    if "video_actions" in snapshot:
        attach_export_clips(snapshot["video_actions"], export_media or [])
    ultimate = snapshot["ultimate"]
    team = ultimate["team"]["basic"]
    opponent = ultimate["opponent"]["basic"]
    coverage = ultimate["team"]["coverage"]
    findings = ultimate["team"]["qualitative"]
    findings_html = "".join(
        f"<li><strong>{html.escape(str(row['title']))}</strong> — {html.escape(str(row['text']))} <small>{html.escape(str(row['evidence']))}</small></li>"
        for row in findings
    ) or "<li>Aucun constat fort sans preuve suffisante.</li>"
    def measured(side, key):
        return side[key] if side.get("events") and side.get(key) is not None else "Non mesuré"
    diagnostics = snapshot.get("diagnostics", {})
    observation_rows = "".join(
        f"<tr><td>{float(row.get('second', 0)):.1f} s</td><td>{html.escape(str(row.get('raw_text', '')))}</td></tr>"
        for row in snapshot["automatic"].get("observations", [])
    )
    ocr_html = f"<h2>Lectures du score — à vérifier</h2><table>{observation_rows}</table>" if observation_rows else ""
    from jinja2 import Environment, FileSystemLoader, select_autoescape
    env = Environment(loader=FileSystemLoader(Path(__file__).resolve().parents[1] / "templates"), autoescape=select_autoescape())
    statistics_html = env.get_template("analysis_all_measurements.html").render(snapshot=snapshot, match=match)
    media_html = env.get_template("analysis_export_media.html").render(export_media=export_media or [])
    return f"""<!doctype html><html lang='fr'><meta charset='utf-8'><title>AquaMetric analysis</title>
<style>body{{font-family:Arial,sans-serif;max-width:1000px;margin:40px auto;padding:0 24px;color:#15202b}}table{{border-collapse:collapse;width:100%}}td,th{{border:1px solid #ccd6dd;padding:8px;text-align:left}}small{{color:#657786}}</style>
<h1>{html.escape(match.team.name)} vs {html.escape(match.opponent)}</h1>
<p>{html.escape(match.competition or '')} · {html.escape(match.match_date or '')}</p>
<h2>État réel de l’analyse</h2><p>{html.escape(diagnostics.get('message', 'Couverture du match non établie.'))}</p>
{ocr_html}
<h2>Couverture Ultimate</h2><p><strong>{coverage['score']}% · {html.escape(coverage['readiness'])}</strong></p>
<h2>KPIs vérifiés</h2><table><tr><th></th><th>{html.escape(match.team.name)}</th><th>{html.escape(match.opponent)}</th></tr>
<tr><td>Buts</td><td>{measured(team, 'goals')}</td><td>{measured(opponent, 'goals')}</td></tr><tr><td>Tirs</td><td>{measured(team, 'shots')}</td><td>{measured(opponent, 'shots')}</td></tr>
<tr><td>Passes réussies</td><td>{team['pass_completion_pct'] if team['pass_completion_pct'] is not None else '—'}%</td><td>{opponent['pass_completion_pct'] if opponent['pass_completion_pct'] is not None else '—'}%</td></tr>
<tr><td>Pertes</td><td>{measured(team, 'turnovers')}</td><td>{measured(opponent, 'turnovers')}</td></tr></table>
<h2>Constats coach fondés sur les données</h2><ul>{findings_html}</ul>
{statistics_html}
{media_html}
<h2>Preuves</h2><p>{len(snapshot['verified_events'])} événements vérifiés · {len(snapshot['automatic']['candidates'])} candidats automatiques · {len(snapshot['artifacts'])} médias/références.</p>
<p><small>Les candidats automatiques restent distincts des faits confirmés. Les extraits proviennent uniquement des pixels fournis par l'utilisateur.</small></p></html>"""


def build_analysis_zip(db, match, evidence_dir: Path) -> io.BytesIO:
    snapshot = analysis_snapshot(db, match)
    root = f"AquaMetric_{_slug(match.team.name)}_vs_{_slug(match.opponent)}_{match.id}"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        readme = (
            "AquaMetric — dossier complet d'analyse\n"
            "====================================\n\n"
            "01_report : rapport lisible + données JSON complètes\n"
            "02_kpis : KPI équipe/adversaire et différentiels\n"
            "03_events : événements vérifiés\n"
            "04_sequences : candidats automatiques et séquences tactiques\n"
            "05_evidence : clips/images locaux réellement liés aux timestamps + index des références externes\n"
            "06_sources : référence publique/officiale éventuelle et contrat de preuve\n\n"
            "Les extraits locaux proviennent des fichiers importés ou de la capture envoyée par l'utilisateur. Un lien tiers seul ne fournit pas de fichier vidéo.\n"
        )
        archive.writestr(f"{root}/00_README.txt", readme)
        export_media = [{**row, "file_url": "../05_evidence/clips/" + Path(row["file_path"]).name}
                        for row in snapshot["artifacts"] if row.get("artifact_type") == "clip"
                        and row.get("file_path") and (Path(evidence_dir) / Path(row["file_path"]).name).is_file()]
        archive.writestr(f"{root}/01_report/report.html", _html_report(match, snapshot, export_media))
        archive.writestr(f"{root}/01_report/analysis.json", json.dumps(snapshot, ensure_ascii=False, indent=2, default=str))
        p_review=snapshot["possession_evidence"]
        archive.writestr(f"{root}/03_events/possession_evidence.json",json.dumps(p_review,ensure_ascii=False,indent=2,allow_nan=False))
        archive.writestr(f"{root}/03_events/possession_windows.csv",_csv_text(
            ["id","source","period","start_s","end_s","before","after","status","minimum_changes","exact_count","attributed_cause","turnover","prior_shot","restart_award","restart_verified","game_duration_s","evidence"],p_review["rows"]))
        from services.vision_scan_evidence import export_scans
        for record in export_scans(db,match,snapshot["vision_scan_evidence"]):
            archive.writestr(f"{root}/05_evidence/vision_scans/scan_{record['id']}.json",json.dumps(record,ensure_ascii=False,indent=2,allow_nan=False))
        archive.writestr(f"{root}/05_evidence/r7_calibration_consensus.csv",_csv_text(
            ["review_id","track_id","frame","support","spread_m","accepted"],
            [dict(review_id=r["id"],**q) for r in snapshot["vision_scan_evidence"]["rows"]
             if (m:=r.get("metric_review")) is not None for q in m.get("projection_quality",[])]))
        archive.writestr(f"{root}/05_evidence/r7_reviewed_window_metrics.csv", _csv_text(
            ["review_id","scan_id","segment_id","period","side","cap_number","track_id","requested_points","projected_points","observed_s","distance_m","mean_speed_mps","playing_seconds","scope","time_basis"], [
            dict(review_id=r["id"],scan_id=m["scan_id"],segment_id=r["segment_id"],period=m["period"],
                 side=p["identity"]["side"],cap_number=p["identity"]["cap_number"],track_id=p["track_id"],
                 requested_points=p["requested_points"],projected_points=p["projected_points"],
                 observed_s=p["metrics"]["observed_s"],distance_m=p["metrics"]["distance_m"],
                 mean_speed_mps=p["metrics"]["mean_speed_mps"],playing_seconds=None,scope=m["scope"],time_basis=m["time_basis"])
            for r in snapshot["vision_scan_evidence"]["rows"] if (m:=r.get("metric_review")) is not None for p in m["players"]]))
        from services.measurement_report import flatten_measurements
        auto_report = snapshot["video_actions"]
        archive.writestr(f"{root}/03_events/lineup_exposure.json",json.dumps({k:auto_report[k] for k in ("lineup_exposure","lineup_performance")},ensure_ascii=False,indent=2))
        archive.writestr(f"{root}/02_kpis/observed_player_game_time.csv",_csv_text(["side","cap","playing_seconds","excluded_seconds"],[dict(side=side,**r) for side,t in auto_report["lineup_exposure"]["teams"].items() for r in t["players"]]))
        archive.writestr(f"{root}/04_sequences/observed_numerical_states.csv",_csv_text(["for_players","against_players","seconds"],auto_report["lineup_exposure"]["numerical_states"]))
        archive.writestr(f"{root}/03_events/pass_control.json",json.dumps({k:auto_report[k] for k in ("pass_ledger","ball_control")},ensure_ascii=False,indent=2))
        archive.writestr(f"{root}/03_events/pass_network.csv",_csv_text(["side","from","to","count"],[dict(side=side,**r) for side,t in auto_report["pass_ledger"]["teams"].items() for r in t["network"]]))
        archive.writestr(f"{root}/03_events/ball_control_intervals.csv",_csv_text(["start_second","end_second","side","cap_number","status","seconds"],auto_report["ball_control"]["intervals"]))
        archive.writestr(f"{root}/03_events/automatic_video_actions.csv", _csv_text(
            ["key", "second", "event_type", "side", "cap_number", "confidence", "counted", "phase", "period", "zone", "cage_zone", "hand", "shot_type", "pass_type", "cause", "pressure", "decision", "evidence", "identity_evidence", "team_evidence", "receiver_cap_number", "receiver_evidence", "pass_method", "game_clock_seconds", "game_clock_evidence", "clip_url"], auto_report["events"]))
        archive.writestr(f"{root}/02_kpis/automatic_team_measurements.csv", _csv_text(
            ["perspective", "scope", "metric", "value"], [
                {"perspective": side, "scope": "automatic_detections", **row}
                for side in ("team", "opponent", "unassigned") for row in flatten_measurements(auto_report[side])]))
        archive.writestr(f"{root}/02_kpis/automatic_player_measurements.csv", _csv_text(
            ["side", "cap_number", "scope", "metric", "value"], [
                {"side": p["side"], "cap_number": p["cap_number"], "scope": "automatic_detections", **row}
                for p in auto_report["players"] for row in flatten_measurements(p["report"])]))
        archive.writestr(f"{root}/04_sequences/action_coverage.json", json.dumps(
            {key: auto_report[key] for key in ("segments", "families", "coverage_percent", "physical")}, ensure_ascii=False, indent=2))
        archive.writestr(f"{root}/02_kpis/all_match_measurements.csv",
            _csv_text(["perspective", "metric", "value"], [
                {"perspective": side, **row} for side in ("team", "opponent")
                for row in flatten_measurements(snapshot["statistics"][side])]))
        archive.writestr(f"{root}/02_kpis/all_player_measurements.csv",
            _csv_text(["player_id", "player_name", "perspective", "metric", "value"], [
                {"player_id": player["player_id"], "player_name": player["name"], "perspective": player["perspective"], **row}
                for player in snapshot["statistics"]["players"] for row in flatten_measurements(player["report"])]))

        for side in ("team", "opponent"):
            basic = snapshot["ultimate"][side]["basic"]
            archive.writestr(
                f"{root}/02_kpis/{side}_kpis.csv",
                _csv_text(["metric", "value"], [{"metric": k, "value": v} for k, v in basic.items()]),
            )
        archive.writestr(
            f"{root}/02_kpis/differentials.csv",
            _csv_text(["key", "label", "team", "opponent", "delta"], snapshot["ultimate"]["differentials"]),
        )
        archive.writestr(
            f"{root}/03_events/events.csv",
            _csv_text(["id", "match_id", "second", "event_type", "player_id", "player", "perspective", "phase", "confidence", "source", "note"], snapshot["verified_events"]),
        )
        archive.writestr(
            f"{root}/04_sequences/auto_candidates.csv",
            _csv_text(["id", "second", "event_type", "confidence", "confidence_label", "summary", "source"], snapshot["automatic"]["candidates"]),
        )
        archive.writestr(
            f"{root}/04_sequences/tactical_sequences.json",
            json.dumps(snapshot["tactical"].get("sequences", []), ensure_ascii=False, indent=2, default=str),
        )

        evidence_rows = []
        external_rows = []
        evidence_dir = Path(evidence_dir)
        for row in snapshot["artifacts"]:
            evidence_rows.append({k: row.get(k) for k in ("id", "event_id", "artifact_type", "analysis_type", "title", "second", "start_second", "end_second", "source")})
            if row.get("file_path"):
                path = evidence_dir / Path(row["file_path"]).name
                if path.exists() and path.is_file():
                    folder = "clips" if row.get("artifact_type") == "clip" else "images"
                    archive.write(path, f"{root}/05_evidence/{folder}/{path.name}")
            if row.get("external_url"):
                external_rows.append({
                    "title": row.get("title"), "event_second": row.get("second"),
                    "start_second": row.get("start_second"), "end_second": row.get("end_second"),
                    "url": row.get("external_url"), "segment_embed": row.get("segment_embed"),
                })
        archive.writestr(
            f"{root}/05_evidence/evidence_index.csv",
            _csv_text(["id", "event_id", "artifact_type", "analysis_type", "title", "second", "start_second", "end_second", "source"], evidence_rows),
        )
        archive.writestr(
            f"{root}/05_evidence/external_segments.csv",
            _csv_text(["title", "event_second", "start_second", "end_second", "url", "segment_embed"], external_rows),
        )
        contact = snapshot["vision"].get("contact_sheet_file")
        if contact:
            contact_path = evidence_dir / Path(contact).name
            if contact_path.exists() and contact_path.is_file():
                archive.write(contact_path, f"{root}/05_evidence/contact_sheet/{contact_path.name}")

        archive.writestr(
            f"{root}/06_sources/evidence_contract.json",
            json.dumps(snapshot["ultimate"]["evidence_contract"], ensure_ascii=False, indent=2),
        )
        archive.writestr(
            f"{root}/06_sources/public_reference.json",
            json.dumps(snapshot.get("reference"), ensure_ascii=False, indent=2, default=str),
        )
        archive.writestr(
            f"{root}/06_sources/source.txt",
            f"video_source={match.video_source}\nvideo_url={match.video_url or ''}\ncompetition={match.competition or ''}\ndate={match.match_date or ''}\n",
        )
    buffer.seek(0)
    return buffer
