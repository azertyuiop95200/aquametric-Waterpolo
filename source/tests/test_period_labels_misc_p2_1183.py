"""P2-1183 : deux libellés écrivaient encore « P5 » pour une prolongation : temps de jeu lu au tableau dans la
chronologie du rapport vidéo (« P5 2:00 (tableau) ») et liste des périodes reçues / manquantes des feuilles par
joueuse (« reçue(s) : P1, P5 »). Maintenant « Prol. 1 », comme le rapport statistique."""


def test_period_list_names_overtime():
    from match_stats_routes import _period_list
    assert _period_list("P", {1, 2, 5, 6}) == "P1, P2, Prol. 1, Prol. 2"
    assert _period_list("MT", {1, 2}) == "MT1, MT2"


def test_scoreboard_clock_in_timeline_names_overtime(monkeypatch):
    import analytics.scoreboard_clock as sc
    import analysis_result_clean_v2 as mod
    monkeypatch.setattr(sc, "usable_readings", lambda obs: [1])
    monkeypatch.setattr(sc, "clock_at", lambda second, readings: (5 if second > 100 else 2, 120, ""))
    monkeypatch.setattr(sc, "clock_label", lambda c: "2:00")
    fn = mod._add_board_clock
    timeline = {"rows": [{"second": 50}, {"second": 200}, {"second": 300, "match_time": "P4 0:10"}]}
    fn(timeline, {"observations": []})
    assert [r["match_time"] for r in timeline["rows"]] == ["P2 2:00 (tableau)", "Prol. 1 2:00 (tableau)", "P4 0:10"]
