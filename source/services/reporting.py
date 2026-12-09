from __future__ import annotations
from services.event_perspective import event_perspective
from collections import Counter
from services.accords import nb
from services.rating_labels import confidence_label_fr
from services.tactical_engine import analyze_match_tactics


def _perspective(event):
    return event_perspective(event)


def build_match_report(match, auto_analysis=None, auto_candidates=None):
    from services.event_evidence import verified_events
    events = sorted(verified_events(match.events), key=lambda e: e.second)
    counts = Counter(e.event_type for e in events)
    tactical = analyze_match_tactics(match)
    for_events = [e for e in events if _perspective(e) == 'for']
    against_events = [e for e in events if _perspective(e) == 'against']
    counts_for = Counter(e.event_type for e in for_events)
    counts_against = Counter(e.event_type for e in against_events)
    pp_for = [e for e in for_events if getattr(getattr(e, 'context_meta', None), 'phase_tag', '') == 'power_play']
    pp_against = [e for e in against_events if getattr(getattr(e, 'context_meta', None), 'phase_tag', '') == 'power_play']
    team_shots = sum(counts_for.get(x, 0) for x in ('shot_on_target','shot_off_target','shot_blocked','goal'))
    headline = [
        {"label": "Score tagué", "value": f"{counts_for.get('goal',0) if for_events else '—'}–{counts_against.get('goal',0) if against_events else '—'}", "detail": "échantillon confirmé seulement ; pas le score final du match"},
        {"label": "Tirs de l'équipe", "value": team_shots if for_events else None, "detail": "tentatives visibles vérifiées, buts compris"},
        {"label": "Pertes de balle", "value": counts_for.get('turnover', 0) + counts_for.get('bad_pass', 0) if for_events else None, "detail": "pertes de possession de l'équipe dans l'échantillon confirmé"},
        {"label": "Contres + interceptions", "value": counts_for.get('block', 0) + counts_for.get('interception', 0) if for_events else None, "detail": "actions défensives de l'équipe dans l'échantillon confirmé"},
    ]
    auto_summary = {}
    if auto_analysis:
        import json
        try: auto_summary = json.loads(auto_analysis.summary_json or '{}')
        except Exception: auto_summary = {}
    candidates = list(auto_candidates or [])
    data_quality = {
        "verified_events": len(events),
        "auto_candidates": len(candidates),
        "ocr_available": bool(getattr(auto_analysis, 'ocr_available', False)) if auto_analysis else False,
        # P1-309 : lectures où un score a réellement été reconnu (« OUI » seul laissait croire à un tableau lu).
        "score_readings": _score_readings(auto_analysis),
        "tactical_confidence": tactical.get("confidence", "INSUFFICIENT DATA"),
    }
    return {
        "headline": headline,
        "event_counts": counts,
        "counts_for": counts_for,
        "counts_against": counts_against,
        "tactical": tactical,
        "auto_summary": auto_summary,
        "auto_candidates": candidates,
        "data_quality": data_quality,
        "power_play_for_events": len(pp_for),
        "power_play_against_events": len(pp_against),
        "timeline": events,
        "executive_summary": _executive_summary(counts_for, counts_against, tactical, auto_summary),
    }


def _executive_summary(counts_for, counts_against, tactical, auto_summary):
    parts = []
    if counts_for.get('goal', 0) or counts_against.get('goal', 0):
        parts.append(f"Le score tagué se lit actuellement {counts_for.get('goal',0)}–{counts_against.get('goal',0)}.")
    losses = counts_for.get('turnover',0)+counts_for.get('bad_pass',0)
    if losses:
        parts.append(f"{nb(losses, 'perte de possession vérifiée', 'pertes de possession vérifiées')} à revoir avec la séquence qui précède.")
    if tactical.get("event_count", 0):
        parts.append(f"Lecture tactique actuelle : {confidence_label_fr(tactical.get('confidence', 'INSUFFICIENT DATA')).lower()}, à partir de {nb(tactical.get('event_count', 0), 'événement vérifié', 'événements vérifiés')}.")
    if auto_summary.get('goal_candidates'):
        parts.append(f"L'analyse automatique a trouvé {nb(auto_summary['goal_candidates'], 'but candidat appuyé par le tableau d\'affichage', 'buts candidats appuyés par le tableau d\'affichage')}, à vérifier (hors des faits confirmés).")
    if not parts:
        parts.append("Le rapport est prêt, mais il faut davantage de preuves vérifiées ou appuyées automatiquement avant de pouvoir justifier des conclusions fortes.")
    return " ".join(parts)


def _score_readings(auto_analysis) -> int:
    """Nombre de lectures OCR du bandeau ayant donné un score (0 sans analyse automatique ou JSON illisible)."""
    if not auto_analysis:
        return 0
    import json
    from services.autonomous_engine import _valid_score_rows
    try:
        rows = json.loads(getattr(auto_analysis, "observations_json", None) or "[]")
        return len(_valid_score_rows([r for r in rows if isinstance(r, dict)]))
    except (TypeError, ValueError):
        return 0
