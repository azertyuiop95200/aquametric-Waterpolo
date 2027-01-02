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
        # P3-2754 (sonde 715) : aucun événement vérifié → « — » comme les autres cartes (plus « —–— »)
        {"label": "Score tagué", "value": (f"{counts_for.get('goal',0) if for_events else '—'}–{counts_against.get('goal',0) if against_events else '—'}"
                                           if for_events or against_events else None), "detail": "échantillon confirmé seulement ; pas le score final du match"},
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


def _aggregate_summary_counts(summary: dict, automatic: dict, n_candidates: int) -> None:
    """P2-2650 (sonde 705 `sonde_youtube_capture.py --parties 2 --recapture courte-avant --recapture-partie 2`) : les
    autres compteurs du résumé restaient ceux de la DERNIÈRE capture — interpréteur « Périodes observées 1 » au-dessus de
    « Q1 00:00 → 01:29 · Q2 01:30 → 02:59 », « Actions candidates 1 » pour 3 candidats listés, ``report.json``
    « duration_minutes 1.5 » pour 3:00 de vidéos. Désormais : périodes distinctes et candidats de l'agrégat ; durées,
    échantillons et lectures écartées additionnés sur les parties capturées ; décalage de la source (propre à une
    capture) retiré ; vitesse de lecture gardée seulement si toutes les parties la partagent."""
    periods = set()
    for p in automatic.get("periods") or []:
        if isinstance(p, dict) and p.get("period") not in (None, ""):
            periods.add(str(p.get("period")))
    summary["periods_observed"] = len(periods)
    summary["action_candidates"] = int(n_candidates)
    parts = [(c.get("summary") or {}) for c in (automatic.get("summary") or {}).get("capture_parts") or []
             if isinstance(c, dict)]
    parts = [s for s in parts if isinstance(s, dict)]
    if not parts:
        return
    for key in ("duration_minutes", "capture_duration_minutes", "visual_samples", "whistle_candidates",
                "replay_observations_ignored_for_goals", "break_observations_ignored_for_goals",
                "final_observations_ignored_for_goals", "scoreboard_refined_observations"):
        values = [s.get(key) for s in parts if isinstance(s.get(key), (int, float)) and not isinstance(s.get(key), bool)]
        if not values:
            summary.pop(key, None)
        elif len(values) < len(parts):
            summary.pop(key, None)  # une partie sans la mesure : somme incomplète, rien n'est affiché
        else:
            total = sum(values)
            summary[key] = round(total, 1) if isinstance(total, float) else total
    summary.pop("source_time_offset_seconds", None)
    scales = {s.get("source_time_scale") for s in parts}
    if len(scales) != 1:
        summary.pop("source_time_scale", None)


def report_auto_inputs(db, match, auto, candidates):
    """P1-2525 (sonde 692) : rapport coach (``/matches/{id}/report``, ``report.json``) d'un match en plusieurs liens YouTube
    capturés partie par partie : il ne lisait que la DERNIÈRE capture (« 1 but candidat » sur 2, instant 0:41 de la vidéo
    de la partie 2 donné comme instant du match). Désormais : les candidats du rapport agrégé (page résultat : chaque
    partie, instants recalés sur la chronologie du match, doublons d'un passage revu retirés, ``partie`` dite), lectures
    du score de toutes les parties, nombre de buts candidats recompté. Hors de ce cas : ``(auto, candidates)`` inchangés."""
    import json
    from types import SimpleNamespace
    if auto is None:
        return auto, candidates
    try:
        from services.analysis_product import cached_snapshot
        snapshot = cached_snapshot(db, match) or {}
    except Exception:
        return auto, candidates
    if not snapshot.get("youtube_capture_parts"):
        return auto, candidates
    automatic = snapshot.get("automatic") or {}
    rows = [c for c in automatic.get("candidates") or [] if isinstance(c, dict)]
    from services.analysis_diagnostics import link_part_offsets
    offsets = dict(link_part_offsets(automatic))
    merged = []
    for c in rows:
        try:
            second = float(c.get("second") or 0)
        except (TypeError, ValueError):
            continue
        try:
            part = int(c.get("partie")) if c.get("partie") is not None else None
        except (TypeError, ValueError):
            part = None
        local = round(second - offsets[part], 2) if part in offsets else None
        merged.append(SimpleNamespace(second=round(second, 2), event_type=str(c.get("event_type") or ""),
                                      confidence_label=str(c.get("confidence_label") or "LOW"),
                                      confidence_score=c.get("confidence"), summary=str(c.get("summary") or ""),
                                      source=str(c.get("source") or ""), partie=part if local is not None else None,
                                      local_second=local))
    try:
        summary = json.loads(auto.summary_json or "{}")
    except (TypeError, ValueError):
        summary = {}
    summary = dict(summary if isinstance(summary, dict) else {})
    summary["goal_candidates"] = sum(c.event_type.startswith("goal_candidate_") for c in merged)
    summary["multi_goal_score_windows"] = sum(c.event_type.startswith("score_change_window") for c in merged)
    observations = [r for r in automatic.get("observations") or [] if isinstance(r, dict)]
    summary["scoreboard_observations"] = len(observations)
    summary["youtube_parts"] = list((snapshot.get("youtube_capture_parts") or {}).get("parts") or [])
    _aggregate_summary_counts(summary, automatic, len(merged))
    proxy = SimpleNamespace(summary_json=json.dumps(summary, ensure_ascii=False, default=str),
                            observations_json=json.dumps(observations, ensure_ascii=False, default=str),
                            ocr_available=bool(getattr(auto, "ocr_available", False)))
    merged.sort(key=lambda c: c.second)
    return proxy, merged
