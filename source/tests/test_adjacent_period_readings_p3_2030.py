"""P3-2030 : deux captures YouTube successives (Q1 1:30 → 0:00 puis Q2 1:30 → 0:00) : la dernière lecture de Q1 (89,8 s)
et la première de Q2 (90,0 s) sont à 0,2 s l'une de l'autre. Le temps de jeu de la variation de bandeau 1-0 → 1-1 vue de
part et d'autre de la fin de Q1 restait « — » dans la chronologie unifiée (page résultat, rapport) : `clock_at` voyait les
deux lectures « à l'instant » et renonçait. Chaque bout de la fenêtre se lit maintenant de son côté de la fin de période."""


def _observations():
    obs = []
    for k in range(8):  # Q1 1:30 → 0:00, une lecture toutes les 12,8 s
        obs.append({"second": round(k * 12.8, 1), "period": 1, "clock_seconds": max(0, 90 - round(k * 12.8)),
                    "ocr_confidence": 0.9})
    obs.append({"second": 89.8, "period": 1, "clock_seconds": 0, "ocr_confidence": 0.9})
    for k in range(8):
        obs.append({"second": round(90.0 + k * 12.8, 1), "period": 2, "clock_seconds": max(0, 90 - round(k * 12.8)),
                    "ocr_confidence": 0.9})
    return obs


def _rows(jump: bool, across: bool = True):
    from services.unified_timeline import unified_timeline
    import analysis_result_clean_v2 as mod
    ev = {"bracket_start_second": 89.8, "bracket_end_second": 90.0}
    if across:
        ev["time_precision"] = "score_bracket_across_period_end"
    if jump:
        ev["unfilmed_jump"] = True
    cand = {"second": 89.8, "event_type": "score_change_window_away", "confidence_label": "low",
            "summary": "Variation de bandeau 1-0 → 1-1", "evidence": ev, "side_team": "Lille"}
    timeline = unified_timeline(candidates=[cand])
    mod._add_board_clock(timeline, {"observations": _observations()})
    return timeline["rows"]


def test_adjacent_readings_jump_gives_window():
    assert [r["match_time"] for r in _rows(jump=True)] == ["entre P1 0:00 et P2 1:30 (tableau)"]


def test_adjacent_readings_siren_gives_end_of_period():
    assert [r["match_time"] for r in _rows(jump=False)] == ["P1 0:00 (tableau)"]


def test_other_candidate_at_ambiguous_instant_stays_empty():
    # Ligne qui n'est pas une variation de part et d'autre d'une fin de période : rien n'est deviné.
    assert [r["match_time"] for r in _rows(jump=False, across=False)] == [""]
