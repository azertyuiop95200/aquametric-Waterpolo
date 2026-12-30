"""P3-2020 : variation de bandeau 1-0 → 1-1 vue entre la dernière lecture de Q1 (0:00) et la première de Q2 (6:00), vidéo
sautée entre les deux (début de Q2 non filmé) : la chronologie unifiée datait la ligne « P1 0:00 (tableau) » alors que son
détail dit que le but a pu être marqué au début de Q2, hors de la vidéo. Le temps de jeu donne maintenant la fenêtre
« entre P1 0:00 et P2 6:00 (tableau) ». Sans saut de la vidéo (but probable à la sirène) : inchangé."""


def _candidate(jump: bool) -> dict:
    ev = {"bracket_start_second": 89.9, "bracket_end_second": 93.1, "time_precision": "score_bracket_across_period_end"}
    if jump:
        ev["unfilmed_jump"] = True
    return {"second": 89.9, "event_type": "score_change_window_away", "confidence_label": "low",
            "summary": "Variation de bandeau 1-0 → 1-1", "evidence": ev, "side_team": "Lille"}


def _fake_clock(monkeypatch):
    import analytics.scoreboard_clock as sc
    monkeypatch.setattr(sc, "usable_readings", lambda obs: [1])
    monkeypatch.setattr(sc, "clock_at", lambda second, readings: (1, 0, "") if second < 90 else (2, 360, ""))


def _timeline(jump: bool):
    from services.unified_timeline import unified_timeline
    import analysis_result_clean_v2 as mod
    timeline = unified_timeline(candidates=[_candidate(jump)])
    mod._add_board_clock(timeline, {"observations": []})
    return timeline["rows"]


def test_jump_across_period_end_gives_window(monkeypatch):
    _fake_clock(monkeypatch)
    rows = _timeline(jump=True)
    assert [r["match_time"] for r in rows] == ["entre P1 0:00 et P2 6:00 (tableau)"]


def test_siren_goal_without_jump_unchanged(monkeypatch):
    _fake_clock(monkeypatch)
    rows = _timeline(jump=False)
    assert [r["match_time"] for r in rows] == ["P1 0:00 (tableau)"]
    assert "board_jump_end" not in rows[0]


def test_window_end_unreadable_keeps_single_time(monkeypatch):
    import analytics.scoreboard_clock as sc
    _fake_clock(monkeypatch)
    monkeypatch.setattr(sc, "clock_at", lambda second, readings: (1, 0, "") if second < 90 else (None, None, "incohérent"))
    rows = _timeline(jump=True)
    assert [r["match_time"] for r in rows] == ["P1 0:00 (tableau)"]
