from __future__ import annotations
from services.candidate_text import fr_summary
from services.event_perspective import event_perspective

import csv
import html
import io
import json
import logging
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
from services.rating_labels import confidence_label_fr
from services.media import create_clip, create_screenshot, MediaGenerationError
from services.rapid_match_analysis import run_rapid_analysis, RapidAnalysisError
from services.tactical_engine import analyze_match_tactics
from services.ultimate_analytics import ultimate_match_report
from services.video import youtube_embed
from services.video_moment import match_youtube_parts, moment_url, remote_links


INTERESTING_EVENT_TYPES = {
    "goal", "shot_on_target", "shot_off_target", "shot_blocked", "save", "block",
    "turnover", "bad_pass", "interception", "recovery", "exclusion_earned",
    "exclusion_committed", "penalty_earned", "key_pass", "assist", "duel_won",
    "duel_lost", "fast_recovery", "late_recovery",
}



def _explicit_period_s(db, match, observations: list[dict] | None = None) -> int | None:
    """P2-1261 : durée de période RÉGLÉE pour ce match (jamais le défaut 480 s), ou None.

    P2-1262 : la page de codage enregistre la durée dès la 1re sauvegarde, sélecteur à 8 min par défaut : une ligne
    4 × 8 min (sans prolongation) ne se distingue pas d'un réglage jamais touché. Elle n'est retenue que si les
    ``observations`` du bandeau la confirment (``period_length_evidenced`` : une période lue au-delà de 7:00) ;
    sinon None (début de période non signalé, plutôt que 60 s « absentes » à tort sur un match à 4 × 7 min)."""
    try:
        from sqlalchemy import select
        from match_stats_models import MatchStatSettings
        row = db.scalar(select(MatchStatSettings).where(MatchStatSettings.match_id == match.id))
    except Exception:
        return None
    if row is None or not row.period_s:
        return None
    if int(row.period_s) == 480 and not int(row.overtime_s or 0):
        from services.autonomous_engine import period_length_evidenced
        if not period_length_evidenced(observations or [], 480):
            return None
    return int(row.period_s)

def _default_period_unconfirmed(db, match, observations: list[dict] | None = None) -> bool:
    """P2-2180 : réglage 4 × 8:00 enregistré (sélecteur par défaut de la page de codage) mais écarté par
    ``_explicit_period_s`` faute de chrono lu au-delà de 7:00 : la durée n'est pas « non réglée », seulement non confirmée."""
    try:
        from sqlalchemy import select
        from match_stats_models import MatchStatSettings
        row = db.scalar(select(MatchStatSettings).where(MatchStatSettings.match_id == match.id))
    except Exception:
        return False
    return bool(row is not None and row.period_s and _explicit_period_s(db, match, observations) is None)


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


def ascii_fold(value: str) -> str:
    """« Saint-Étienne » → « Saint-Etienne » : noms de dossiers/fichiers ASCII sans perdre les lettres accentuées
    (avant : « Saint-_tienne »)."""
    import unicodedata
    value = unicodedata.normalize("NFKD", value or "")
    for lig, plain in (("Œ", "OE"), ("œ", "oe"), ("Æ", "AE"), ("æ", "ae"), ("ß", "ss")):
        value = value.replace(lig, plain)
    return "".join(ch for ch in value if not unicodedata.combining(ch))


def _slug(value: str) -> str:
    value = re.sub(r"[^A-Za-z0-9._-]+", "_", ascii_fold(value))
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
    """Titre français d'un média (P3-32 : avant « Shot Blocked », « Candidat · Goal Candidate »)."""
    from services.event_labels import event_label
    label = event_label(event_type) if event_type else "Moment à étudier"
    if prefix and "vérifier" in label:   # le libellé dit déjà « candidat à vérifier » : pas de préfixe redondant
        prefix = ""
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


def _deep_covers(match, second: float, artifact_type: str, evidence_dir: Path | None = None) -> bool:
    """P3-92 : un extrait / une image de la galerie profonde (``analysis_deep_*``, la seule affichée par le rapport)
    existe déjà à cet instant (≤ 0,55 s, même tolérance que la galerie) : ne pas redécouper le même moment.
    Mesuré : chaque candidat automatique avait 2 extraits + 2 images identiques (≈ 1,5 s de ffmpeg chacun)."""
    for artifact in list(getattr(match, "media_artifacts", []) or []):
        source = str(getattr(artifact, "source", "") or "")
        if not source.startswith("analysis_deep_") or artifact.artifact_type != artifact_type or not artifact.file_path:
            continue
        if artifact_type == "screenshot" and not source.endswith("_focus"):
            continue
        if abs(float(artifact.second or 0) - float(second)) > 0.55:
            continue
        if evidence_dir is not None and not (Path(evidence_dir) / Path(artifact.file_path).name).is_file():
            continue
        return True
    return False


def pending_exact_evidence(db, match, upload_dir: Path, *, max_verified_events: int = 16, max_candidates: int = 8) -> int:
    """P2-298 : nombre d'extraits / images que ``build_exact_evidence_pack`` découperait (mêmes conditions, rien
    n'est écrit). Sert à ne pas lancer jusqu'à ~110 découpes ffmpeg dans la requête « Max séquences »."""
    if not (match.video_source == "upload" and match.video_path):
        return 0
    if not (Path(upload_dir) / Path(match.video_path).name).exists():
        return 0
    from services.event_evidence import verified_events
    events = [
        e for e in sorted(verified_events(match.events), key=lambda row: float(row.second or 0))
        if e.event_type in INTERESTING_EVENT_TYPES
    ][:max_verified_events]
    missing = 0
    for event in events:
        for kind in ("clip", "screenshot"):
            if not _artifact_exists(match, event_id=event.id, artifact_type=kind) \
                    and not _deep_covers(match, float(event.second or 0), kind):
                missing += 1
    latest_auto = _latest(db, AutonomousAnalysis, match.id)
    if latest_auto:
        candidates = db.scalars(
            select(AutonomousEventCandidate)
            .where(AutonomousEventCandidate.analysis_id == latest_auto.id)
            .order_by(AutonomousEventCandidate.confidence_score.desc(), AutonomousEventCandidate.second)
            .limit(max_candidates)
        ).all()
        for candidate in candidates:
            second = float(candidate.second or 0)
            for kind in ("clip", "screenshot"):
                if not _artifact_exists(match, second=second, artifact_type=kind, source_prefix="analysis_exact_candidate") \
                        and not _deep_covers(match, second, kind):
                    missing += 1
    return missing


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

    from services.event_evidence import verified_events
    # Les médias titrés « événement confirmé » ne sont produits que pour des événements confirmés ;
    # les candidats ont leur propre boucle plus bas, libellée « Candidat · » (P1-119).
    events = [
        e for e in sorted(verified_events(match.events), key=lambda row: float(row.second or 0))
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
            if not _artifact_exists(match, event_id=event.id, artifact_type="clip") \
                    and not _deep_covers(match, second, "clip", evidence_dir):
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
            if not _artifact_exists(match, event_id=event.id, artifact_type="screenshot") \
                    and not _deep_covers(match, second, "screenshot", evidence_dir):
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
                external_url=moment_url(match, start),
                is_downloadable=False, source="analysis_exact_event_url",
            )
            db.add(artifact); created.append(artifact)

    if local_video:
        for candidate in candidates:
            second = float(candidate.second or 0)
            label = _title(candidate.event_type, "Candidat · ")
            note = f"{candidate.summary} · {confidence_label_fr(candidate.confidence_label)}. Candidat automatique, non promu en fait confirmé."
            if not _artifact_exists(match, second=second, artifact_type="clip", source_prefix="analysis_exact_candidate") \
                    and not _deep_covers(match, second, "clip", evidence_dir):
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
            if not _artifact_exists(match, second=second, artifact_type="screenshot", source_prefix="analysis_exact_candidate") \
                    and not _deep_covers(match, second, "screenshot", evidence_dir):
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


def _match_iso_date(match_date) -> str:
    """Date libre (« 2026-03-14 », « 14/03/2026 ») → « 2026-03-14 », sinon ""."""
    import re
    text = str(match_date or "").strip()
    m = re.search(r"\b(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})\b", text)
    if m:
        year, month, day = int(m.group(1)), int(m.group(2)), int(m.group(3))
    else:
        m = re.search(r"\b(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})\b", text)
        if not m:
            return ""
        year, month, day = int(m.group(3)), int(m.group(2)), int(m.group(1))
    if not (1 <= month <= 12 and 1 <= day <= 31):
        return ""
    return f"{year:04d}-{month:02d}-{day:02d}"


def _match_season(match_date) -> str:
    """Saison « 2025-2026 » (août → juillet) d'une date de match libre, sinon ""."""
    iso = _match_iso_date(match_date)
    if not iso:
        return ""
    year, month = int(iso[:4]), int(iso[5:7])
    start = year if month >= 8 else year - 1
    return f"{start}-{start + 1}"


def _item_date(item) -> str:
    """Date du match d'une feuille de la bibliothèque, quand la source l'enregistre (« _aquametric.match_date »)."""
    meta = _safe_json(getattr(item, "team_stats_json", "") or "{}", {})
    return _match_iso_date(((meta or {}).get("_aquametric") or {}).get("match_date", "")) if isinstance(meta, dict) else ""


def _public_reference(db, match):
    """Feuille publique (bibliothèque FFN…) du MÊME match, ou None.

    P1-1449 : les noms d'équipes seuls ne désignent pas un match (aller / retour, plusieurs saisons) : avant, la plus
    récente des feuilles « Lille – Nice » était affichée comme « feuille publique associée » d'un match « Lille – Nice »
    quelconque. Désormais : saison de la date du match (si renseignée) exigée, et une seule feuille candidate au meilleur
    score, sinon aucune (ambigu : rien n'est associé plutôt qu'un autre match). Feuille datée (« _aquametric.match_date ») et
    match daté : même jour exigé."""
    wanted = {str(match.team.name or "").strip().lower(), str(match.opponent or "").strip().lower()}
    season = _match_season(getattr(match, "match_date", ""))
    day = _match_iso_date(getattr(match, "match_date", ""))
    scored = []
    for item in db.scalars(select(MatchLibraryItem).order_by(MatchLibraryItem.id.desc())).all():
        pair = {str(item.team_a or "").strip().lower(), str(item.team_b or "").strip().lower()}
        score = 0
        if pair == wanted:
            score += 10
        elif wanted and all(any(token and token in name for name in pair) for token in wanted):
            score += 5
        if score < 5:
            continue
        item_season = str(item.season or "").strip()
        if season and item_season and item_season != season:
            continue
        item_day = _item_date(item)
        if day and item_day:
            if item_day != day:  # aller / retour : la date du match les sépare
                continue
            score += 20
        if match.competition and item.competition and match.competition.lower() in item.competition.lower():
            score += 2
        scored.append((score, item))
    if not scored:
        return None
    best_score = max(score for score, _ in scored)
    best = [item for score, item in scored if score == best_score]
    return best[0] if len(best) == 1 else None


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
        "association": "seule feuille publique de ces deux équipes compatible avec la date du match (même jour si la "
        "feuille est datée, même saison sinon ; sans date de match : noms d'équipes seuls) — vérifier qu'il s'agit bien "
        "du même match (date, score)",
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


def _vision_payload(vision) -> dict:
    return {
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
        "limitations": _limitations_fr(_safe_json(vision.limitations_json, [])) if vision else [],
    }


def _limitations_fr(raw) -> list:
    """Limites enregistrées (parfois en anglais par d'anciens moteurs) affichées en français (P3-43)."""
    from services.limitation_labels import limitations_fr
    return limitations_fr(raw) if isinstance(raw, list) else []


def _automatic_payload(db, auto) -> dict:
    candidates = []
    if auto:
        candidates = db.scalars(
            select(AutonomousEventCandidate)
            .where(AutonomousEventCandidate.analysis_id == auto.id)
            .order_by(AutonomousEventCandidate.second)
        ).all()
    return {
        "available": bool(auto),
        "engine": auto.engine_version if auto else "",
        "summary": _safe_json(auto.summary_json, {}) if auto else {},
        "periods": _safe_json(auto.periods_json, []) if auto else [],
        "observations": _safe_json(auto.observations_json, []) if auto else [],
        "limitations": _limitations_fr(_safe_json(auto.limitations_json, [])) if auto else [],
        "candidates": [
            {
                "id": c.id, "second": float(c.second or 0), "event_type": c.event_type,
                "confidence": float(c.confidence_score or 0), "confidence_label": c.confidence_label,
                "summary": fr_summary(c.summary), "evidence": _safe_json(c.evidence_json, {}), "source": c.source,
            }
            for c in candidates
        ],
    }


def _youtube_parts_aggregate(db, match, vision, auto) -> dict | None:
    """P2-18 (b2) : match en plusieurs liens YouTube dont la DERNIÈRE analyse vient d'une capture de partie.

    On agrège alors la dernière analyse de chaque partie capturée (instants recalés). Une capture classique
    (non liée à une partie) plus récente reste prioritaire : rien n'est mélangé avec elle.
    """
    try:
        from match_stats_models import MatchCapturePart
        from services.youtube_parts import aggregate_captures
        rows = db.scalars(select(MatchCapturePart).where(MatchCapturePart.match_id == match.id)
                          .order_by(MatchCapturePart.id)).all()
    except Exception:
        return None
    if not rows:
        return None
    latest_ids = {("v", vision.id) if vision else None, ("a", auto.id) if auto else None} - {None}
    linked = {("v", r.vision_id) for r in rows if r.vision_id} | {("a", r.autonomous_id) for r in rows if r.autonomous_id}
    if not latest_ids or not latest_ids <= linked:
        return None
    try:
        from match_stats_routes import _youtube_parts
        parts = _youtube_parts(db, match.id)
    except Exception:
        parts = []
    from services.youtube_parts import capture_offset
    per_part = {}
    for row in rows:  # la plus récente de chaque partie gagne
        # P1-125 : capture détachée (vidéo retirée de la liste) ou début pas encore calé = hors agrégat.
        offset = capture_offset(parts, int(row.part or 0), row.offset_s)
        if (row.vision_id or row.autonomous_id) and offset is not None:
            per_part[int(row.part)] = (row, offset)
    captures = []
    for part, (row, offset) in per_part.items():
        v = db.get(VisionAnalysis, row.vision_id) if row.vision_id else None
        a = db.get(AutonomousAnalysis, row.autonomous_id) if row.autonomous_id else None
        captures.append({"part": part, "offset_s": offset,
                         "vision": _vision_payload(v) if v else None,
                         "automatic": _automatic_payload(db, a) if a else None})
    total = len(parts) or max(per_part or [0])
    try:  # P3-2774 : durée de période réglée (confirmée par les lectures du bandeau des parties) pour les jonctions
        set_period_s = _explicit_period_s(db, match, [o for c in captures
                                                      for o in ((c.get("automatic") or {}).get("observations") or [])])
    except Exception:  # noqa: BLE001
        set_period_s = None
    aggregate = aggregate_captures(captures, max([total, *per_part]), period_s=set_period_s)
    short = _short_captured_parts(db, rows, per_part, parts)  # P2-1731
    if 1 in per_part and isinstance(aggregate, dict):
        # P2-1920 : partie 1 capturée depuis le curseur du lien (&t=465s) : de 0:00 au curseur, rien n'est capturé
        start1 = _capture_row_span(db, per_part[1][0])[0]
        if start1 > 0.5:
            aggregate["capture_start"] = {"second": round(float(per_part[1][1]) + start1, 1), "part": 1}
    if short and isinstance(aggregate, dict):
        # P1-2260 : suite d'une partie courte remontrée au début de la vidéo suivante (recouvrement mesuré)
        from services.youtube_parts import mark_short_parts_refilmed
        short = mark_short_parts_refilmed(short, (aggregate.get("automatic") or {}).get("overlap_windows"))
        aggregate["short_parts"] = short
        _mark_junctions_after_short_parts(aggregate, short)  # P2-1900
    return aggregate


def _mark_junctions_after_short_parts(aggregate: dict, short: list[dict]) -> None:
    """P2-1900 : candidat « vu entre la fin de la vidéo p et le début de la vidéo p+1 » quand la DERNIÈRE capture de la
    partie p s'arrête bien avant la fin de la partie (P2-1731). Le texte disait « Q1 lue pour la dernière fois à 1:02 et
    Q2 dès 1:30, 62,2 s de vidéo plus tard (saut de la vidéo) : si les périodes durent plus de 2:32, le début de Q2 n'est
    pas filmé … » : ces secondes ne sont pas de la vidéo vue mais la fin de la partie p, pas encore capturée, où le but a pu
    être marqué (fin de période comprise) — ce que le texte ne citait jamais. Rien n'est déplacé ni compté : le texte dit
    le passage pas encore mesuré."""
    from services.analysis_diagnostics import _mmss, short_part_span
    by_part = {}
    refilmed = {int(i["part"]) for i in short or [] if isinstance(i, dict) and i.get("refilmed_in_next")}  # P1-2260
    for item in short or []:
        try:
            by_part[int(item["part"])] = (float(item["offset_s"]), float(item["captured_s"]), float(item["duration_s"]),
                                          float(item.get("start_s") or 0))
        except (KeyError, TypeError, ValueError):
            continue
    automatic = aggregate.get("automatic") if isinstance(aggregate.get("automatic"), dict) else None
    if not by_part or not automatic:
        return
    out = []
    for cand in automatic.get("candidates") or []:
        ev = cand.get("evidence") if isinstance(cand, dict) else None
        across = (ev or {}).get("across_parts")
        try:
            first = int(across[0]) if across else None
        except (TypeError, ValueError, IndexError):
            first = None
        if first not in by_part or first in refilmed:
            out.append(cand)
            continue
        offset, captured, duration, start = by_part[first]
        from services.youtube_parts import JUMP_TXT, _link_switch_txt
        summary = str(cand.get("summary") or "")
        tail = f" plus tard dans la chronologie du match, dont la fin de la partie {first} du lien pas encore capturée :"
        summary = summary.replace(JUMP_TXT, tail)
        try:  # P2-2530 : texte de jonction déjà réécrit en « passage de la vidéo p à la vidéo p+1 »
            summary = summary.replace(_link_switch_txt([int(across[0]), int(across[1])]), tail)
        except (TypeError, ValueError, IndexError):
            pass
        summary += (f" La partie {first} du lien n’est capturée que {short_part_span(captured, start)} (durée de la partie : "
                    f"{_mmss(duration)}) : de {_mmss(offset + captured)} à {_mmss(offset + duration)} de la chronologie du "
                    "match, rien n’est encore mesuré, et "
                    # P3-2742 (sonde 714 `sonde_youtube_capture.py --parties 2 --sans-but-lille --xml --feuilles juste`) :
                    # un changement de période n'est pas un but — « le but a pu être marqué » n'avait pas de sens.
                    + ("la fin de la période a pu s’y jouer (un but de ce passage serait un candidat de score à part) "
                       if cand.get("event_type") == "period_change_candidate"
                       else "le but a pu être marqué dans ce passage (fin de période comprise) ")
                    + f"— recapturer la partie {first} en entier.")
        out.append(dict(cand, summary=summary, evidence=dict(ev, short_part_before=first)))
    automatic["candidates"] = out


def _capture_row_span(db, row) -> tuple[float, float | None]:
    """P2-1910 : (début, fin) de ce que lit une capture de partie, en instants de la partie. Début = curseur du lien
    (``source_time_offset_seconds`` de l'analyse automatique, 0 si inconnu) ; fin = début + durée décodée par le passage
    visuel, ou dernière lecture horodatée si plus loin ; fin None si inconnue. Avant : la durée décodée (relative) et la
    dernière lecture (instant de la partie) étaient comparées telles quelles — un lien ouvert à 7:45 et capturé 0:28 était
    dit « capturé sur 8:12 »."""
    start, end = 0.0, None
    try:
        a = db.get(AutonomousAnalysis, row.autonomous_id) if row.autonomous_id else None
        if a is not None:
            summary = json.loads(a.summary_json or "{}")
            off = float(summary.get("source_time_offset_seconds") or 0) if isinstance(summary, dict) else 0.0
            start = off if off > 0.5 else 0.0
        if row.vision_id:
            v = db.get(VisionAnalysis, row.vision_id)
            if v is not None and float(v.duration_seconds or 0) > 0:
                end = start + float(v.duration_seconds)
        if a is not None:
            obs = json.loads(a.observations_json or "[]")
            last = max((float(o.get("second") or 0) for o in obs if isinstance(o, dict)), default=0.0)
            if last > 0:
                end = max(end or 0.0, last)
    except Exception:
        return start, end
    return start, end


def _capture_row_length(db, row) -> float | None:
    """Instant de la partie atteint par une capture (fin de ce qu'elle lit, curseur du lien compris) ; None si inconnu."""
    return _capture_row_span(db, row)[1]


def _short_captured_parts(db, rows, per_part: dict, parts: list) -> list[dict]:
    """P2-1731 : partie du lien dont la DERNIÈRE capture (la seule agrégée) s'arrête bien avant la fin de la partie
    (durée relevée) — capture interrompue ou recapture trop courte. La fin de la partie n'était dite nulle part, et une
    capture précédente plus longue de la même partie était écartée sans un mot. Rien n'est deviné : durée de partie
    inconnue ou durée lue inconnue → rien."""
    from services.youtube_parts import valid_duration
    out = []
    for part, (row, offset) in sorted(per_part.items()):
        if part < 1 or part > len(parts or []):
            continue
        duration = valid_duration((parts[part - 1] or {}).get("duration_s"))
        start, length = _capture_row_span(db, row)
        if duration is None or length is None or length >= duration - max(10.0, 0.1 * duration):
            continue
        earlier = [x for x in (_capture_row_length(db, r) for r in rows
                               if int(r.part or 0) == part and r.id != row.id and (r.vision_id or r.autonomous_id))
                   if x is not None]
        longest = max(earlier, default=None)
        out.append({"part": part, "offset_s": float(offset), "captured_s": round(length, 1), "duration_s": duration,
                    "earlier_longer_s": round(longest, 1) if longest is not None and longest > length + 5 else None,
                    "start_s": round(start, 1) if start else 0.0,  # P2-1910 : curseur du lien
                    "last_part": part == len(parts)})  # P3-2271 : dernière vidéo de la liste du match
    return out


def _single_link_short_capture(db, match, vision, auto) -> list[dict] | None:
    """P1-2273 (sonde 667 `sonde_youtube_capture.py --duree-lien --sans-but-lille --xml`) : lien YouTube UNIQUE dont la
    durée est relevée par le lecteur (1:30) et dont la capture s'arrête bien avant (0:50 : « Terminer » cliqué tôt,
    onglet fermé…). Le diagnostic disait « Vidéo arrêtée avant la fin du match … fin de Q1 et Q2, Q3, Q4 non filmées » et
    le contrôle du codage « le but codé après ce moment n'a pas été filmé », alors que la suite du lien existe (le but
    est même codé sur son lecteur, à 0:57) : elle n'est pas encore mesurée. Même description que la partie courte d'un
    match en plusieurs liens (P2-1731, une seule partie : ``single_link``). Durée du lien ou fin de capture inconnue → None."""
    try:
        from match_stats_routes import _youtube_parts
        from services.youtube_parts import valid_duration
        if getattr(match, "video_path", None) or (vision is None and auto is None):
            return None
        parts = _youtube_parts(db, match.id)
        if len(parts) != 1:
            return None
        duration = valid_duration((parts[0] or {}).get("duration_s"))
        if duration is None:
            return None
        start, end = 0.0, None
        if auto is not None:
            summary = json.loads(auto.summary_json or "{}")
            off = float(summary.get("source_time_offset_seconds") or 0) if isinstance(summary, dict) else 0.0
            start = off if off > 0.5 else 0.0
        if vision is not None and float(vision.duration_seconds or 0) > 0:
            end = start + float(vision.duration_seconds)
        if auto is not None:
            obs = json.loads(auto.observations_json or "[]")
            last = max((float(o.get("second") or 0) for o in obs if isinstance(o, dict)), default=0.0)
            if last > 0:
                end = max(end or 0.0, last)
        if end is None or end >= duration - max(10.0, 0.1 * duration):
            return None
        return [{"part": 1, "offset_s": 0.0, "captured_s": round(end, 1), "duration_s": duration,
                 "earlier_longer_s": None, "start_s": round(start, 1) if start else 0.0, "last_part": True,
                 "single_link": True}]
    except Exception:
        return None


def _link_capture_start(auto) -> dict | None:
    """P2-1920 : lien YouTube seul (sans parties) capturé depuis son curseur (&t=465s, ``source_time_offset_seconds`` de
    l'analyse automatique) : de 0:00 au curseur, rien n'est capturé. None si la capture part du début ou si c'est inconnu."""
    try:
        summary = json.loads(auto.summary_json or "{}") if auto is not None else {}
        off = float(summary.get("source_time_offset_seconds") or 0) if isinstance(summary, dict) else 0.0
    except Exception:
        return None
    return {"second": round(off, 1), "part": None} if off > 0.5 else None


def _uncaptured_after(aggregate) -> dict | None:
    """P2-1612 : parties du lien YouTube pas encore capturées APRÈS la dernière partie capturée (agrégat des captures)."""
    if not aggregate or not aggregate.get("parts"):
        return None
    last = max(int(n) for n in aggregate["parts"])
    later = [int(n) for n in aggregate.get("missing_parts") or [] if int(n) > last]
    return {"last_captured": last, "parts": later} if later else None


def _note_unlinked_capture_of_multi_link_match(db, match, vision, snapshot) -> None:
    """P2-1224 : match en plusieurs liens YouTube dont la dernière capture n'est rattachée à AUCUNE partie (capture
    « classique », lancée sans ``?partie=``). Elle ne lit que la vidéo partagée, jamais les N parties : le dire en tête
    des limites, au lieu de la présenter comme l'analyse de tout le match. Rien n'est recalé ni deviné."""
    try:
        from match_stats_models import MatchCapturePart
        from match_stats_routes import _youtube_parts
        parts = _youtube_parts(db, match.id)
        if len(parts) < 2 or vision is None:
            return
        linked = db.scalars(select(MatchCapturePart.id).where(MatchCapturePart.match_id == match.id,
                                                              MatchCapturePart.vision_id == vision.id)).first()
    except Exception:
        return
    if linked:
        return
    note = (f"Ce match a {len(parts)} liens YouTube, mais cette capture n'est rattachée à aucune partie : elle ne couvre que la "
            f"vidéo partagée pendant la capture (pas les {len(parts)} parties) et ses instants ne sont pas recalés sur la "
            "chronologie du match. Capturer partie par partie (« Capturer cette partie ») pour un rapport qui agrège tout le match.")
    snapshot["vision"] = dict(snapshot["vision"], limitations=[note] + list(snapshot["vision"].get("limitations") or []))
    snapshot["youtube_unlinked_capture"] = {"parts": len(parts)}


SCOREBOARD_NOT_READ_NOTE = ("Les zones du tableau d'affichage ne sont que des candidates ; aucune lecture du score ou du chrono "
                            "n'est faite à ce stade.")
SCOREBOARD_READ_NOTE = ("Les zones du tableau d'affichage ne sont que des candidates ; le passage visuel ne lit pas le "
                        "tableau, ses lectures (score, chrono) viennent de l'étape suivante et restent à vérifier.")
def _scoreboard_read_note(item):
    """P1-337 / P3-2043 : remplace la limite « aucune lecture du score ou du chrono » quand le tableau a été lu, y compris
    préfixée « Partie k : » (limites des parties d'un lien YouTube agrégées, ``youtube_parts._label``)."""
    if item == SCOREBOARD_NOT_READ_NOTE:
        return SCOREBOARD_READ_NOTE
    if isinstance(item, str) and item.endswith(" : " + SCOREBOARD_NOT_READ_NOTE) and item.startswith("Partie "):
        return item[: -len(SCOREBOARD_NOT_READ_NOTE)] + SCOREBOARD_READ_NOTE
    return item


VISION_STALE_NOTE = ("Pré-analyse Vision faite sur une version antérieure de la vidéo (avant ajout ou insertion de "
                     "parties) : durée, images et moments repérés ne couvrent pas la vidéo actuelle.")


_SNAPSHOT_CACHE_KEY = "aquametric_snapshot_cache"


LINK_CAPTURE_VISION_NOTE = ("Pré-analyse Vision faite sur la capture du lien YouTube, avant l’ajout du fichier vidéo "
                            "importé : durée, images et moments repérés ne décrivent pas ce fichier.")


def _link_capture_superseded(db, match, vision, auto) -> dict | None:
    """P1-1549 : match dont la vidéo est désormais un fichier importé, mais dont la dernière analyse automatique (ou
    Vision) est encore une capture du lien YouTube (partie capturée) : analyse du fichier pas encore enregistrée.
    Renvoie ``{"auto": bool, "vision": bool, "note": str}`` ou None."""
    if match.video_source != "upload" or not match.video_path or (auto is None and vision is None):
        return None
    try:
        from match_stats_models import MatchCapturePart
        rows = db.scalars(select(MatchCapturePart).where(MatchCapturePart.match_id == match.id)
                          .order_by(MatchCapturePart.id)).all()
    except Exception:  # noqa: BLE001
        return None
    auto_linked = bool(auto) and any(r.autonomous_id == auto.id for r in rows)
    vision_linked = bool(vision) and any(r.vision_id == vision.id for r in rows)
    classic = None
    if auto is not None and not auto_linked and _classic_link_capture(auto):
        # P1-1550 : capture « classique » du lien (sans ``?partie=``) : moteur de capture navigateur, et aucun fichier
        # retenu à son enregistrement (P1-65 l'aurait inscrit si le fichier était déjà là) → faite sur le lien.
        classic = {"part": 0, "observations": _safe_json(auto.observations_json, [])}
        auto_linked = True
        vision_linked = vision_linked or bool(
            vision and str(vision.engine_version or "").startswith("live-frame") and vision.created_at
            and auto.created_at and vision.created_at <= auto.created_at)
    if not auto_linked and not vision_linked:
        return None
    latest = {}
    for row in rows:  # dernière capture de chaque partie
        if row.autonomous_id:
            latest[int(row.part or 0)] = row
    captures = []
    for part, row in latest.items():
        a = db.get(AutonomousAnalysis, row.autonomous_id)
        if a is not None:
            captures.append({"part": part, "observations": _safe_json(a.observations_json, [])})
    if classic is not None:
        captures = [classic]
    from services.analysis_diagnostics import link_capture_superseded_note
    return {"auto": auto_linked, "vision": vision_linked, "note": link_capture_superseded_note(
        captures, "du lien vidéo (capture de l’onglet)" if classic is not None else "du lien YouTube")}


def _classic_link_capture(auto) -> bool:
    """Analyse automatique d'une capture navigateur (moteurs « live-frame… », seulement utilisés par la capture d'onglet)
    enregistrée sans nom de fichier vidéo (le match n'avait alors pas de fichier importé)."""
    if not str(auto.engine_version or "").startswith("live-frame"):
        return False
    summary = _safe_json(auto.summary_json, {})
    from services.analysis_source import SOURCE_KEY
    return isinstance(summary, dict) and not summary.get(SOURCE_KEY)


def _quarantine_link_capture(snapshot, superseded) -> None:
    """P1-1549 : lectures, périodes et candidats de la capture du lien mis de côté (``previous_video``), jamais supprimés."""
    automatic = snapshot["automatic"]
    if superseded["auto"] and isinstance(automatic, dict):
        automatic["stale_source"] = superseded["note"]
        automatic["link_capture_superseded"] = True
        automatic["previous_video"] = {"observations": automatic.get("observations") or [],
                                       "periods": automatic.get("periods") or [],
                                       "candidates": automatic.get("candidates") or []}
        automatic["observations"], automatic["periods"], automatic["candidates"] = [], [], []
    if superseded["vision"] and snapshot["vision"].get("available"):
        snapshot["vision"]["stale_source"] = True
        snapshot["vision"]["limitations"] = ([LINK_CAPTURE_VISION_NOTE]
                                             + list(snapshot["vision"].get("limitations") or []))
    snapshot["link_capture_superseded"] = {"note": superseded["note"]}


def _note_youtube_captures_not_in_file(db, match, snapshot) -> None:
    """P2-1545 : captures du lien YouTube (partie par partie) d'un match auquel un fichier vidéo a ensuite été ajouté :
    périodes lues sur ces captures mais pas dans le fichier → dit au diagnostic (rien n'est fusionné ni compté)."""
    diag = snapshot.get("diagnostics")
    if not isinstance(diag, dict) or match.video_source != "upload" or not match.video_path:
        return
    if snapshot["automatic"].get("stale_source"):
        return
    try:
        from match_stats_models import MatchCapturePart
        rows = db.scalars(select(MatchCapturePart).where(MatchCapturePart.match_id == match.id,
                                                         MatchCapturePart.autonomous_id.is_not(None))
                          .order_by(MatchCapturePart.id)).all()
        latest = {}
        for row in rows:  # la plus récente de chaque partie (comme l'agrégat des captures)
            if int(row.part or 0) > 0:
                latest[int(row.part)] = row
        captures = []
        for part, row in latest.items():
            auto = db.get(AutonomousAnalysis, row.autonomous_id)
            if auto is not None:
                captures.append({"part": part, "observations": _safe_json(auto.observations_json, [])})
        if not captures:
            return
        from services.analysis_diagnostics import youtube_captures_not_in_file
        found = youtube_captures_not_in_file(captures, snapshot["automatic"].get("observations") or [])
    except Exception:  # noqa: BLE001 - jamais bloquant pour la page résultat
        logging.getLogger(__name__).exception("captures YouTube non comparées au fichier (match %s)", match.id)
        return
    if found:
        diag["youtube_captures_not_in_file"] = found
        diag["message"] = str(diag.get("message") or "") + found["note"]


def _note_shorter_than_earlier_capture(db, match, auto, snapshot) -> None:
    """P2-1732 : lien YouTube capturé plusieurs fois (sans parties), la DERNIÈRE capture (seule lue) s'arrête bien avant
    une capture précédente du match : « vidéo arrêtée avant la fin du match … non filmées » laissait croire que la vidéo
    s'arrête là, et la capture plus longue était écartée sans un mot. Dit au diagnostic (« si c'est le même lien » : le lien
    a pu changer entre les captures) ; rien n'est fusionné ni compté."""
    diag = snapshot.get("diagnostics")
    if (not isinstance(diag, dict) or auto is None or match.video_path or not match.video_url
            or snapshot["automatic"].get("stale_source")):
        return
    try:
        from match_stats_routes import _youtube_parts
        if len(_youtube_parts(db, match.id)) > 1:
            return  # match en plusieurs liens : captures par partie (P2-1731)
        from services.analysis_diagnostics import shorter_than_earlier_capture
        latest = snapshot["automatic"].get("observations") or []
        earlier = db.scalars(select(AutonomousAnalysis).where(AutonomousAnalysis.match_id == match.id,
                                                              AutonomousAnalysis.id != auto.id)
                             .order_by(AutonomousAnalysis.id)).all()
        found = shorter_than_earlier_capture(latest, [_safe_json(a.observations_json, []) for a in earlier
                                                      if a.created_at is None or auto.created_at is None
                                                      or a.created_at <= auto.created_at])
    except Exception:  # noqa: BLE001 - jamais bloquant pour la page résultat
        logging.getLogger(__name__).exception("captures précédentes non comparées (match %s)", match.id)
        return
    if found:
        diag["shorter_than_earlier_capture"] = found
        from services.analysis_diagnostics import mark_shorter_than_earlier_capture
        mark_shorter_than_earlier_capture(diag, found)  # P3-1733
        diag["message"] = str(diag.get("message") or "") + " " + found["note"]


def _uploaded_file_parts(match) -> list:
    """P1-2310 : parties de la vidéo assemblée (manifeste), [] hors vidéo importée en plusieurs fichiers."""
    if getattr(match, "video_source", None) != "upload" or not getattr(match, "video_path", None):
        return []
    try:
        from analysis_product_routes import UPLOAD_DIR
        from services.video_parts import read_manifest
        return list((read_manifest(Path(UPLOAD_DIR) / Path(match.video_path).name) or {}).get("parts") or [])
    except Exception:  # noqa: BLE001 - jamais bloquant pour la page résultat
        return []


def _name_file_switch_jumps(match, snapshot) -> None:
    """P2-2553 : vidéo assemblée de plusieurs fichiers importés : candidat dont la fenêtre enjambe le début d'un fichier
    (« Q1 est lue pour la dernière fois à 0:00 et Q2 dès 5:56, 3,2 s de vidéo plus tard (saut de la vidéo) ») : ce n'est
    pas un saut dans une vidéo mais le passage du fichier 1 au fichier 2 — dit tel quel. Rien n'est déplacé ni compté."""
    parts = _uploaded_file_parts(match)
    cands = (snapshot.get("automatic") or {}).get("candidates")
    if len(parts) < 2 or not isinstance(cands, list):
        return
    from services.analysis_diagnostics import file_switch_between
    from services.youtube_parts import JUMP_TXT
    out = []
    for cand in cands:
        text = str(cand.get("summary") or "") if isinstance(cand, dict) else ""
        ev = (cand.get("evidence") or {}) if isinstance(cand, dict) else {}
        sw = (file_switch_between(ev.get("bracket_start_second"), ev.get("bracket_end_second"), parts)
              if JUMP_TXT in text and isinstance(ev, dict) else None)
        if not sw:
            out.append(cand)
            continue
        name = f" « {sw['name']} »" if sw.get("name") else ""
        text = text.replace(JUMP_TXT, f" de vidéo plus tard (passage du fichier {sw['from']} au fichier {sw['to']}{name}) :")
        out.append(dict(cand, summary=text))
    snapshot["automatic"]["candidates"] = out


def _note_uploaded_overlaps(match, snapshot) -> None:
    """P2-1470 : fichiers vidéo importés ensemble qui se recouvrent (mesuré par le chrono du tableau) : dit au diagnostic."""
    diag = snapshot.get("diagnostics")
    if not isinstance(diag, dict) or match.video_source != "upload" or not match.video_path:
        return
    if snapshot["automatic"].get("stale_source"):
        return
    try:
        from analysis_product_routes import UPLOAD_DIR
        from services.analysis_diagnostics import overlaps_note, uploaded_parts_overlaps
        from services.video_parts import read_manifest
        parts = (read_manifest(Path(UPLOAD_DIR) / Path(match.video_path).name) or {}).get("parts") or []
        overlaps = uploaded_parts_overlaps(snapshot["automatic"].get("observations") or [], parts)
    except Exception:  # noqa: BLE001 - jamais bloquant pour la page résultat
        logging.getLogger(__name__).exception("recouvrement des fichiers non mesuré (match %s)", match.id)
        return
    if overlaps:
        diag["uploaded_overlaps"] = overlaps
        diag["message"] = str(diag.get("message") or "") + overlaps_note(overlaps)
        from services.analysis_diagnostics import mark_refilmed_observations
        snapshot["automatic"] = dict(snapshot["automatic"], observations=mark_refilmed_observations(  # P1-1534
            snapshot["automatic"].get("observations") or [], overlaps))


def _mark_overlap_actions(snapshot) -> None:
    """P2-1471 : actions candidates du passage filmé deux fois (fichiers importés qui se recouvrent, P2-1470) : doublons
    probables gardés visibles mais exclus des totaux automatiques."""
    overlaps = (snapshot.get("diagnostics") or {}).get("uploaded_overlaps")
    if overlaps and isinstance(snapshot.get("video_actions"), dict):
        from services.video_action_report import mark_overlap_repeats
        mark_overlap_repeats(snapshot["video_actions"], overlaps)


def _drop_snapshot_cache(session, *_args):
    session.info.pop(_SNAPSHOT_CACHE_KEY, None)


def cached_snapshot(db, match):
    """``analysis_snapshot`` calculé UNE fois par session de base (P3-5) pour les lecteurs d'une même requête
    (rapport ``/statistiques`` : périodes, lectures du tableau, contrôle du score et du chrono).

    Lecture seule : les appelants ne doivent pas modifier le résultat. Le cache est ignoré quand la session a des
    changements non écrits et vidé à chaque flush/commit/rollback, donc jamais périmé après une écriture."""
    info = getattr(db, "info", None)
    if info is None or db.new or db.dirty or db.deleted:
        return analysis_snapshot(db, match)
    if not info.get("aquametric_snapshot_listeners"):
        from sqlalchemy import event
        for name in ("after_flush", "after_commit", "after_rollback", "after_soft_rollback"):
            event.listen(db, name, _drop_snapshot_cache)
        info["aquametric_snapshot_listeners"] = True
    cache = info.setdefault(_SNAPSHOT_CACHE_KEY, {})
    key = (match.id, analysis_snapshot)   # fonction incluse : un remplacement (tests) n'hérite pas du cache
    if key not in cache:
        cache[key] = analysis_snapshot(db, match)
    return cache[key]


def analysis_snapshot(db, match):
    vision = _latest(db, VisionAnalysis, match.id)
    auto = _latest(db, AutonomousAnalysis, match.id)
    job = _latest(db, AnalysisJob, match.id)
    reference = _reference_payload(db, _public_reference(db, match))

    artifacts = sorted(list(match.media_artifacts or []), key=lambda row: (float(row.second or 0), row.id or 0))
    artifact_rows = []
    youtube_parts = match_youtube_parts(match, db) if match.video_url else []
    for a in artifacts:
        artifact_rows.append({
            "id": a.id, "event_id": a.event_id, "artifact_type": a.artifact_type,
            "analysis_type": a.analysis_type, "title": a.title, "note": a.note,
            "second": float(a.second or 0), "start_second": float(a.start_second or 0),
            "end_second": float(a.end_second or 0), "file_path": a.file_path,
            "mime_type": a.mime_type, "external_url": a.external_url,
            "downloadable": bool(a.is_downloadable), "source": a.source,
            # P1-349 : partie YouTube et instant local corrects pour un match en plusieurs liens.
            "segment_embed": remote_links(match, a.start_second, a.end_second, youtube_parts)[1]
                if match.video_url and a.artifact_type == "bookmark" else "",
        })

    snapshot = {
        "ultimate": ultimate_match_report(match),
        "tactical": analyze_match_tactics(match),
        "vision": _vision_payload(vision),
        "automatic": _automatic_payload(db, auto),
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
                "perspective": event_perspective(e),
                "phase": getattr(getattr(e, "context_meta", None), "phase_tag", "auto"),
            }
            for e in sorted(list(match.events or []), key=lambda row: float(row.second or 0))
            if str(e.confidence or "").upper() in {"CONFIRMED", "VERIFIED"}
        ],
    }
    superseded = _link_capture_superseded(db, match, vision, auto)  # P1-1549
    aggregate = None if superseded else _youtube_parts_aggregate(db, match, vision, auto)
    if superseded:
        _quarantine_link_capture(snapshot, superseded)
    elif aggregate:
        snapshot["vision"], snapshot["automatic"] = aggregate["vision"], aggregate["automatic"]
        snapshot["youtube_capture_parts"] = {"parts": aggregate["parts"], "missing": aggregate["missing_parts"]}
    elif snapshot["vision"].get("available") and not match.video_path:
        _note_unlinked_capture_of_multi_link_match(db, match, vision, snapshot)
    from services.analysis_source import quarantine_stale
    quarantine_stale(snapshot["automatic"], match.video_source, match.video_path)  # P1-65
    if (not superseded and snapshot["automatic"].get("stale_source") and vision and auto and vision.created_at and auto.created_at
            and vision.created_at <= auto.created_at and snapshot["vision"].get("available")):
        # P1-67 : antérieure à une analyse déjà périmée = faite elle aussi sur une ancienne version de la vidéo.
        snapshot["vision"]["stale_source"] = True
        snapshot["vision"]["limitations"] = [VISION_STALE_NOTE] + list(snapshot["vision"].get("limitations") or [])
    if snapshot["automatic"].get("observations") and not snapshot["automatic"].get("stale_source"):
        # P1-337 : le passage visuel ne lit pas le tableau, mais l'étape suivante l'a lu : la limite « aucune lecture
        # du score ou du chrono » contredisait les lectures horodatées affichées dans le même rapport.
        snapshot["vision"]["limitations"] = [
            _scoreboard_read_note(item) for item in (snapshot["vision"].get("limitations") or [])
        ]
    from services.analysis_diagnostics import analysis_diagnostics
    from services.scoreboard_ocr import match_team_names
    def _diagnostics():
        return analysis_diagnostics(snapshot["automatic"], snapshot["verified_events"],
                                                   team_names=match_team_names(match),  # P2-577
                                                   period_s=_explicit_period_s(  # P2-1261 / P2-1262
                                                       db, match, snapshot["automatic"].get("observations")),
                                                   period_default_unconfirmed=_default_period_unconfirmed(  # P2-2180
                                                       db, match, snapshot["automatic"].get("observations")),
                                                   uncaptured_after=_uncaptured_after(aggregate),  # P2-1612
                                                   uncaptured_middle=({"captured": aggregate.get("parts"),  # P3-1613
                                                                       "missing": aggregate.get("missing_parts")}
                                                                      if aggregate else None),
                                                   short_parts=((aggregate or {}).get("short_parts")  # P2-1731
                                                                if aggregate or superseded else
                                                                _single_link_short_capture(db, match, vision, auto)),
                                                   capture_start=(aggregate.get("capture_start") if aggregate
                                                                  else None if superseded or match.video_path
                                                                  else _link_capture_start(auto)),  # P2-1920
                                                   file_parts=_uploaded_file_parts(match))  # P1-2310
    snapshot["diagnostics"] = _diagnostics()
    _note_uploaded_overlaps(match, snapshot)  # P2-1470
    _name_file_switch_jumps(match, snapshot)  # P2-2553
    laps = (snapshot.get("diagnostics") or {}).get("uploaded_overlaps") or []
    if any(isinstance(o, dict) and o.get("method") == "earlier" for o in laps):
        # P1-2201 : fichier qui remontre un passage d'un fichier plus ancien (même partie importée deux fois, placée plus
        # loin) : ses lectures, désormais marquées, ne sont plus le « dernier score relu » ni la fin de la vidéo — le
        # diagnostic est refait sans elles (le recouvrement juste avant, P2-1470, n'en a pas besoin : la suite du fichier
        # est nouvelle).
        from services.analysis_diagnostics import overlaps_note
        snapshot["diagnostics"] = _diagnostics()
        if isinstance(snapshot["diagnostics"], dict):
            snapshot["diagnostics"]["uploaded_overlaps"] = laps
            snapshot["diagnostics"]["message"] = str(snapshot["diagnostics"].get("message") or "") + overlaps_note(laps)
    if not aggregate and not superseded:
        _note_shorter_than_earlier_capture(db, match, auto, snapshot)  # P2-1732
    if not aggregate:
        _note_youtube_captures_not_in_file(db, match, snapshot)  # P2-1545
    if (aggregate and snapshot["automatic"].get("overlap_windows") and not snapshot["automatic"].get("stale_source")
            and isinstance(snapshot.get("diagnostics"), dict)):
        # P1-1544 : liens YouTube qui se recouvrent (mesuré à l'agrégat des captures) : repris par la page Statistiques.
        snapshot["diagnostics"]["youtube_overlaps"] = list(snapshot["automatic"]["overlap_windows"])
        from services.analysis_diagnostics import youtube_overlaps_note  # P2-2221 : dit aussi sur la page résultat
        snapshot["diagnostics"]["message"] = (str(snapshot["diagnostics"].get("message") or "")
                                              + youtube_overlaps_note(snapshot["diagnostics"]["youtube_overlaps"]))
    from services.analysis_diagnostics import label_candidate_sides
    sides = (snapshot["diagnostics"] or {}).get("scoreboard_sides")
    if sides and snapshot["automatic"].get("candidates"):
        snapshot["automatic"] = dict(snapshot["automatic"],
                                     candidates=label_candidate_sides(snapshot["automatic"]["candidates"], sides))  # P2-578
    from services.measurement_report import match_statistics
    snapshot["statistics"] = match_statistics(match)
    from services.video_action_report import action_report
    snapshot["video_actions"] = action_report(db, match)
    _mark_overlap_actions(snapshot)  # P2-1471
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
        return result

    if match.video_url:
        reference = _public_reference(db, match)
        event_count = len(list(match.events or []))
        build_exact_evidence_pack(db, match, upload_dir, evidence_dir)
        if reference or event_count:
            status = "url_results_ready"
            message = (
                f"Résultat URL généré avec {event_count} "
                + ("événement vérifié" if event_count < 2 else "événements vérifiés")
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
    from analytics.csv_safe import safe_dict
    for row in rows:
        writer.writerow(safe_dict(row))  # P1-163 : noms / notes importés jamais exécutés comme formules
    return buffer.getvalue()


PART_COLS = ["fichier_partie", "instant_fichier_s"]


def _with_file_part(rows, parts: list[dict]) -> list:
    """P2-527 : ajoute ``fichier_partie`` (n° · nom) et ``instant_fichier_s`` (instant dans ce fichier) à chaque ligne
    d'un CSV d'export quand la vidéo est assemblée depuis plusieurs fichiers. Instant illisible = colonnes vides."""
    if not parts:
        return list(rows or [])
    from services.video_parts import part_at
    manifest = {"parts": parts}
    out = []
    for row in rows or []:
        extra = {"fichier_partie": "", "instant_fichier_s": ""}
        try:
            second = float(row.get("second"))
        except (TypeError, ValueError, AttributeError):
            second = None
        part = part_at(manifest, second) if second is not None and second >= 0 else None
        if part:
            extra = {"fichier_partie": f"{part.get('index')} · {part.get('name') or ''}".strip(" ·"),
                     "instant_fichier_s": part["local_second"]}
        out.append({**(row if isinstance(row, dict) else {}), **extra})
    return out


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
    from services.rating_labels import dec, install_rating_labels
    diagnostics = snapshot.get("diagnostics", {})
    observation_rows = "".join(
        f"<tr><td>{dec(row.get('second', 0))} s</td><td>{html.escape(str(row.get('raw_text', '')))}</td></tr>"
        for row in snapshot["automatic"].get("observations", [])
    )
    ocr_html = f"<h2>Lectures du score — à vérifier</h2><table>{observation_rows}</table>" if observation_rows else ""
    from jinja2 import Environment, FileSystemLoader, select_autoescape
    env = Environment(loader=FileSystemLoader(Path(__file__).resolve().parents[1] / "templates"), autoescape=select_autoescape())
    install_rating_labels(env)  # dec()/pct() des gabarits inclus (P3-40)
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


def _video_analysis_readme(snapshot, has_auto, match=None) -> str:
    """P2-2510 : état de l'analyse vidéo automatique pour 00_README.txt du dossier ZIP (couverture, lectures du score,
    candidats, dernier score relu) — mêmes données et mêmes mots que le bloc « Résultats automatiques partiels » du
    rapport. Rien si aucune analyse vidéo n'a produit de lecture ni de candidat."""
    diagnostics = snapshot.get("diagnostics") or {}
    automatic = snapshot.get("automatic") or {}
    # P3-2513 : analyse faite sans aucune lecture du tableau (vidéo sans bandeau) : le message « sans mesures sportives »
    # est dit aussi.
    if not has_auto or not diagnostics or not (diagnostics.get("observations") or automatic.get("candidates")
                                               or automatic.get("observations")
                                               or str(diagnostics.get("message") or "").strip()):
        # P2-2511 : fichier vidéo importé mais aucune lecture ni candidat : analyse en échec, en cours ou jamais lancée —
        # les fichiers 02–05 vides se lisaient comme « aucune action » (le rapport dit « pas encore faite » / « a échoué »).
        if has_auto or match is None or snapshot.get("verified_events"):
            return ""
        if not getattr(match, "video_path", None):
            # P2-2512 : lien YouTube jamais capturé (partage d'onglet) : mêmes fichiers vides, rien ne le disait.
            if not getattr(match, "video_url", None):
                return ""
            return ("\nLIEN VIDÉO NON ANALYSÉ : aucune capture d'onglet n'a été analysée pour ce lien (AquaMetric ne "
                    "télécharge pas les vidéos en ligne) — les fichiers issus de la vidéo (02_kpis, 03_events, "
                    "04_sequences, 05_evidence) ne contiennent que leurs en-têtes = non mesuré, pas « aucune action ». "
                    "Pour une analyse automatique : capturer le lien sur ordinateur, ou importer le fichier vidéo.\n")
        job = snapshot.get("job") or {}
        status = str(job.get("status") or "")
        detail = str(job.get("message") or "").strip()
        empty = ("aucune lecture du tableau de score ni aucun candidat automatique n'est enregistré : les fichiers issus "
                 "de la vidéo (02_kpis, 03_events, 04_sequences, 05_evidence) ne contiennent que leurs en-têtes = non "
                 "mesuré, pas « aucune action ».")
        if status == "failed":
            head = "\nANALYSE VIDÉO AUTOMATIQUE EN ÉCHEC" + (f" : {detail}" if detail else "") + " — "
        elif status in ("queued", "running", "started"):
            head = "\nANALYSE VIDÉO AUTOMATIQUE EN COURS au moment de l'export (réexporter le dossier une fois terminée) — "
        else:
            head = "\nANALYSE VIDÉO AUTOMATIQUE PAS ENCORE FAITE sur le fichier importé — "
        return head + empty + "\n"
    def fr(value):
        try:
            return f"{float(value):.1f}".replace(".", ",")
        except (TypeError, ValueError):
            return "?"
    title = ("ANALYSE VIDÉO SANS MESURES SPORTIVES" if diagnostics.get("outcome") == "no_measurements"
             else "ANALYSE VIDÉO AUTOMATIQUE — RÉSULTATS PARTIELS")
    lines = [f"\n{title} (lecture du tableau de score et candidats, à vérifier) :"]
    message = str(diagnostics.get("message") or "").strip()
    if message:
        lines.append(message)
    reads = diagnostics.get("score_readings")
    if reads is None:
        reads = diagnostics.get("observations") or 0
    gc = int(diagnostics.get("goal_candidates") or 0) + int(diagnostics.get("score_change_windows") or 0)
    ve = int(diagnostics.get("verified_events") or 0)
    lines.append(f"{reads} lecture{'s' if reads >= 2 else ''} du score · {gc} changement{'s' if gc >= 2 else ''} de score "
                 f"candidat{'s' if gc >= 2 else ''} à vérifier (04_sequences/auto_candidates.csv) · {ve} événement"
                 f"{'s' if ve >= 2 else ''} confirmé{'s' if ve >= 2 else ''} (03_events/events.csv).")
    score = diagnostics.get("latest_repeated_score") or {}
    if isinstance(score, dict) and score.get("left") is not None and score.get("right") is not None:
        sides = diagnostics.get("scoreboard_sides") or {}
        if isinstance(sides, dict) and sides.get("left") and sides.get("right"):
            who = f" (gauche du bandeau : {sides['left']}, droite : {sides['right']} — noms lus sur le bandeau)"
        else:
            who = " (ordre gauche/droite du bandeau, équipes à confirmer)"
        place = diagnostics.get("latest_score_place") or f"{fr(score.get('second'))} s de la vidéo"  # P2-2520
        lines.append(f"Dernier score relu au tableau : {score['left']}–{score['right']} à {place}{who} — pas "
                     "nécessairement le score final ; ce n'est pas un codage.")
    if not ve:
        lines.append("Aucun événement confirmé : les KPI de 02_kpis (team_kpis.csv, opponent_kpis.csv, differentials.csv) "
                     "sont vides = non mesurés, pas zéro.")
    return "\n".join(lines) + "\n"


def build_analysis_zip(db, match, evidence_dir: Path) -> io.BytesIO:
    snapshot = analysis_snapshot(db, match)
    root = f"AquaMetric_{_slug(match.team.name)}_vs_{_slug(match.opponent)}_{match.id}"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        readme = (
            "AquaMetric — dossier complet d'analyse\n"
            "====================================\n\n"
            "01_report : rapport lisible + données JSON complètes\n"
            "02_kpis : KPI équipe/adversaire et différentiels des événements vérifiés de la vidéo (vides = non mesuré) ; le codage et les fichiers de stats sont dans 07_statistiques\n"
            "03_events : événements vérifiés\n"
            "04_sequences : candidats automatiques et séquences tactiques\n"
            "05_evidence : clips/images locaux réellement liés aux timestamps + index des références externes\n"
            "06_sources : référence publique/officielle éventuelle et contrat de preuve\n"
            "07_statistiques : rapport statistique complet, codage (CSV) et feuille de totaux importée\n"
            # P3-91 : dossiers ajoutés par d'autres modules, absents de ce sommaire jusqu'ici.
            "07_rosters : effectifs connus (équipe et adversaire) avec leur source ; vides = non renseignés\n"
            "08_official_context : contexte officiel public éventuel (matchs candidats, rencontres liées, classement) ; "
            "vides = rien trouvé\n"
            "08_suivi_video : résumé du suivi vidéo calibré, présent seulement si un suivi a été lancé (pistes anonymes, "
            "mesures automatiques à vérifier)\n"
            "09_tactique : analyse Tracking 3D rattachée, présente seulement si elle existe (observations et actions "
            "détectées = candidats à vérifier, jamais comptés dans les statistiques codées)\n\n"
            "Les extraits locaux proviennent des fichiers importés ou de la capture envoyée par l'utilisateur. Un lien tiers seul ne fournit pas de fichier vidéo.\n"
        )
        # P3-86 : match sans aucune vidéo (fichiers de stats seuls) — même règle que le rapport portable (P1-326).
        # Les fichiers 02–05 issus de la vidéo existent quand même (structure stable) mais ne contiennent que leurs
        # en-têtes : le dire, pour qu'un « 0 ligne » ne soit pas lu comme « 0 action dans le match ».
        has_auto = bool(snapshot["vision"].get("available") or snapshot["automatic"].get("candidates")
                        or snapshot["verified_events"])
        if not (has_auto or match.video_path or match.video_url):
            readme += (
                "\nMATCH SANS VIDÉO : aucune vidéo ni aucun lien n'est associé à ce dossier. Les fichiers issus de l'analyse "
                "vidéo (02_kpis/automatic_*, 03_events, 04_sequences, 05_evidence) ne contiennent que leurs en-têtes : "
                "cela veut dire « non mesuré », pas « aucune action ». Les statistiques du match sont dans 07_statistiques "
                "et dans le rapport 01_report/report.html.\n"
            )
        # P2-527 : vidéo assemblée depuis plusieurs fichiers — les instants du dossier sont ceux de la vidéo assemblée ;
        # sans la correspondance, « 00:21 » ne se retrouvait pas dans les fichiers du club (le rapport l'affiche déjà).
        try:
            from analysis_result_clean_v2 import _video_parts
            file_parts = _video_parts(match)
        except Exception:
            file_parts = []
        if len(file_parts) < 2:
            file_parts = []
        # P2-1193 : match YouTube en plusieurs liens : source.txt ne donnait que le 1er lien (parties suivantes perdues).
        try:
            from analysis_result_clean_v2 import _youtube_parts
            link_parts = _youtube_parts(db, match)
        except Exception:
            link_parts = []
        if link_parts:
            readme += (
                f"\nMATCH YOUTUBE EN {len(link_parts)} LIENS (une vidéo par partie, une chronologie) : "
                "06_sources/youtube_parts.csv donne chaque lien dans l'ordre et son début dans la chronologie du match "
                "(vide = non calé : durée des parties précédentes inconnue). Les instants des CSV (second, "
                "start_second…) sont ceux de la chronologie du match ; la colonne partie de 04_sequences/auto_candidates.csv "
                "(partie_youtube / instant_partie_s de sequence_manifest.csv) donne le lien, et les fenêtres « entre … s et "
                "… s » des résumés sont des instants de la vidéo de cette partie.\n"  # P3-2522
            )
        # P2-2570 : vidéo importée seule : le dossier ne nommait jamais le fichier (source.txt : « video_source=upload »).
        try:
            from analysis_result_clean_v2 import _single_video_name
            single_name = _single_video_name(match, file_parts)
        except Exception:  # noqa: BLE001 - jamais bloquant pour l'export
            single_name = ""
        if single_name:
            readme += (
                f"\nVIDÉO IMPORTÉE : un seul fichier, « {single_name} » ; les instants (second, start_second…) sont ceux "
                "de ce fichier.\n"
            )
        if file_parts:
            readme += (
                f"\nVIDÉO ASSEMBLÉE À PARTIR DE {len(file_parts)} FICHIERS : les instants (second, start_second…) sont "
                "exprimés sur la vidéo assemblée. 06_sources/video_parts.csv donne le début de chaque fichier ; les colonnes "
                "fichier_partie / instant_fichier_s des CSV d'événements, de candidats, d'actions automatiques, de preuves et de séquences situent l'instant de chaque ligne (colonne second) dans "
                "son fichier d'origine.\n"
            )
            try:  # P1-2632 : même passage importé deux fois (copie réencodée), repéré à l'assemblage
                from analysis_product_routes import UPLOAD_DIR
                from services.video_parts import read_manifest
                from services.video_parts import overlap_sentences
                _parts_manifest = read_manifest(Path(UPLOAD_DIR) / Path(match.video_path).name) or {}
                near = _parts_manifest.get("near_duplicates") or []
                # P1-2640 : copie recoupée / fichiers qui se chevauchent (durées différentes), sauf recouvrement déjà mesuré
                # au tableau (dit au diagnostic, P2-1470)
                overlaps = overlap_sentences(_parts_manifest,
                                             ((snapshot or {}).get("diagnostics") or {}).get("uploaded_overlaps"))
            except Exception:  # noqa: BLE001 - jamais bloquant pour l'export
                near, overlaps = [], []
            for _t in overlaps:
                readme += f"À VÉRIFIER : {_t}\n"
            for d in near:
                readme += (
                    f"À VÉRIFIER : parties {d['parts'][0]} (« {d['names'][0]} ») et {d['parts'][1]} (« {d['names'][1]} ») "
                    "de même durée, aux images presque identiques aux mêmes instants — sans doute le même passage importé "
                    "deux fois (copie réencodée) : la vidéo assemblée le montrerait deux fois (actions, temps de jeu et "
                    "lectures du tableau vus en double). Rien n'est retiré automatiquement.\n"
                )
        # P2-579 : buts candidats lus au tableau dont le côté du bandeau est prouvé par les noms lus (P2-578) — le rapport
        # affiche « côté de <équipe> », l'export CSV l'omettait : la colonne side_team le porte (vide = côté non prouvé).
        sided_candidates = any((c or {}).get("side_team") for c in snapshot["automatic"].get("candidates") or []
                               if isinstance(c, dict))
        if sided_candidates:
            readme += (
                "\nCÔTÉS DU BANDEAU PROUVÉS : la colonne side_team de 04_sequences/auto_candidates.csv donne l'équipe dont le "
                "nom a été lu de ce côté du tableau d'affichage (au moins 3 lectures concordantes) ; vide = côté non relié à "
                "une équipe. Le candidat reste à vérifier : seul le côté du bandeau est relié à une équipe.\n"
            )
        # P2-2510 (sonde 691) : vidéo analysée seule (lecture du tableau, candidats) : le sommaire du dossier ne disait rien de
        # la couverture (début de Q1 non filmé, vidéo arrêtée en Q2, score final non lu) ni du score relu au tableau ; les
        # fichiers 02_kpis / 03_events vides se lisaient comme un match sans action. Même texte que le rapport.
        readme += _video_analysis_readme(snapshot, has_auto, match)
        archive.writestr(f"{root}/00_README.txt", readme)
        export_media = [{**row, "file_url": "../05_evidence/clips/" + Path(row["file_path"]).name}
                        for row in snapshot["artifacts"] if row.get("artifact_type") == "clip"
                        and row.get("file_path") and (Path(evidence_dir) / Path(row["file_path"]).name).is_file()]
        # P1-328 : le .zip contenait un ancien rapport (« AquaMetric analysis », « Couverture Ultimate », sans le
        # codage ni les fichiers de stats) différent du rapport téléchargé ; c'est maintenant le même rapport portable.
        try:
            from analysis_result_clean_v2 import portable_report_html
            from services.video_action_report import attach_export_clips
            if "video_actions" in snapshot:
                attach_export_clips(snapshot["video_actions"], export_media)
            report_html = portable_report_html(db, match, snapshot, export_media)
        except Exception:
            report_html = _html_report(match, snapshot, export_media)
        archive.writestr(f"{root}/01_report/report.html", report_html)
        archive.writestr(f"{root}/01_report/analysis.json", json.dumps(snapshot, ensure_ascii=False, indent=2, default=str))
        from services.measurement_report import flatten_measurements
        auto_report = snapshot["video_actions"]
        archive.writestr(f"{root}/03_events/automatic_video_actions.csv", _csv_text(
            ["key", "second", "event_type", "side", "cap_number", "confidence", "counted", "phase", "period", "zone", "cage_zone", "hand", "shot_type", "pass_type", "cause", "pressure", "decision", "evidence", "identity_evidence", "team_evidence", "clip_url"] + (PART_COLS if file_parts else []),
            _with_file_part(auto_report["events"], file_parts)))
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
            _csv_text(["id", "match_id", "second", "event_type", "player_id", "player", "perspective", "phase", "confidence", "source", "note"]
                      + (PART_COLS if file_parts else []), _with_file_part(snapshot["verified_events"], file_parts)),
        )
        archive.writestr(
            f"{root}/04_sequences/auto_candidates.csv",
            _csv_text(["id", "second", "event_type", "confidence", "confidence_label", "summary", "source"]
                      + (["side_team"] if sided_candidates else [])
                      + (["partie"] if snapshot.get("youtube_capture_parts") else []) + (PART_COLS if file_parts else []),
                      _with_file_part(snapshot["automatic"]["candidates"], file_parts)),
        )
        archive.writestr(
            f"{root}/04_sequences/tactical_sequences.json",
            json.dumps(snapshot["tactical"].get("sequences", []), ensure_ascii=False, indent=2, default=str),
        )

        evidence_rows = []
        external_rows = []
        evidence_dir = Path(evidence_dir)
        for row in snapshot["artifacts"]:
            evidence_rows.append({k: (round(row[k], 3) if k.endswith("second") and isinstance(row.get(k), float) else row.get(k))
                                  for k in ("id", "event_id", "artifact_type", "analysis_type", "title", "second", "start_second", "end_second", "source")})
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
            _csv_text(["id", "event_id", "artifact_type", "analysis_type", "title", "second", "start_second", "end_second", "source"]
                      + (PART_COLS if file_parts else []), _with_file_part(evidence_rows, file_parts)),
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
            f"video_source={match.video_source}\n" + (f"video_file={single_name}\n" if single_name else "")
            + f"video_url={match.video_url or ''}\ncompetition={match.competition or ''}\ndate={match.match_date or ''}\n",
        )
        if link_parts:
            archive.writestr(f"{root}/06_sources/youtube_parts.csv", _csv_text(
                ["partie", "lien", "video_id", "debut_s", "duree_s"],
                [{"partie": p.get("number"), "lien": p.get("url") or "", "video_id": p.get("video_id") or "",
                  "debut_s": p.get("start_s"), "duree_s": p.get("duration_s")} for p in link_parts]))
        if file_parts:
            archive.writestr(f"{root}/06_sources/video_parts.csv", _csv_text(
                ["partie", "fichier", "debut_s", "duree_s", "son"],
                [{"partie": p.get("index") or i + 1, "fichier": p.get("name") or "", "debut_s": p.get("offset"),
                  "duree_s": p.get("duration"),
                  "son": "" if p.get("audio") is None else ("oui" if p.get("audio") else "non")}
                 for i, p in enumerate(file_parts)]))
    buffer.seek(0)
    return buffer
