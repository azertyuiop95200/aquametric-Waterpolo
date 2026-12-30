"""P3-2031 (sonde 643) : deux captures YouTube successives, Q1 lue jusqu'à 0:00 puis Q2 lue dès 1:30, durée de période non
réglée. Le rapport disait « Début de Q1 absent … une période dure au moins 3:00 » (P3-1960) mais « Début de Q2 peut-être
absent » et, sur la variation de bandeau, « si les périodes durent plus de 1:30, le début de Q2 n'est pas filmé » : aucune
période ne dure 1:30, le début de Q2 manque forcément. Il est maintenant affirmé ; seule la quantité reste supposée.
Q2 lue dès 5:56 (au-dessus de la plus courte période possible) : « peut-être » et « si les périodes durent » inchangés."""
from services.analysis_diagnostics import analysis_diagnostics
from services.autonomous_engine import _across_period_jump_note


def _obs(second, period, clock, home, away):
    return {"second": float(second), "period": period, "clock_seconds": clock, "home_score": home, "away_score": away,
            "ocr_confidence": .9, "roi_name": "top"}


def _two_parts(q2_start):
    q1 = [_obs(s, 1, 90 - s, 1 if s >= 32 else 0, 0) for s in range(0, 90, 4)] + [_obs(89, 1, 0, 1, 0)]
    q2 = [_obs(s, 2, q2_start - (s - 90), 1, 1) for s in range(90, 180, 4)]
    return q1 + q2


def test_q2_start_sure_when_clock_below_shortest_period():
    d = analysis_diagnostics({"observations": _two_parts(90)}, [], team_names=("Granville", "Lille"))
    msg = d["message"]
    assert ("Début de Q2 absent de la vidéo : Q1 lue jusqu'à sa fin, puis Q2 lue dès 1:30 (saut de la vidéo), alors "
            "qu'une période dure au moins 3:00 : au moins 1:30 de jeu non filmées, 6:30 si les périodes durent 8:00") in msg
    assert "Début de Q2 peut-être absent" not in msg
    assert "score lu 1–0 avant, 1–1 après : but(s) dans ce morceau" in msg
    g = d["assumed_period_starts"][0]
    assert g["sure"] is True and g["sure_missing_s"] == 90
    assert not any(x.get("kind") == "period_start" for x in d["unfilmed_gaps"])  # quantité toujours supposée


def test_q2_start_maybe_when_clock_above_shortest_period():
    msg = analysis_diagnostics({"observations": _two_parts(356)}, [])["message"]
    assert "Début de Q2 peut-être absent de la vidéo" in msg


def test_jump_note_affirms_start_below_shortest_period():
    prev, row = _obs(89.8, 1, 0, 1, 0), _obs(90.0, 2, 90, 1, 1)
    note = _across_period_jump_note(prev, row)
    assert "le début de Q2 n'est pas filmé (une période dure au moins 3:00)" in note
    assert "si les périodes durent" not in note
    note = _across_period_jump_note(prev, _obs(90.0, 2, 356, 1, 1))
    assert "si les périodes durent plus de 5:56, le début de Q2 n'est pas filmé" in note


def test_jump_note_end_missing_and_start_sure():
    note = _across_period_jump_note(_obs(89.8, 1, 60, 1, 0), _obs(90.0, 2, 90, 1, 1))
    assert "fin de Q1 absente de la vidéo (et début de Q2 : une période dure au moins 3:00)" in note


def test_statistics_piece_unconditional_when_sure():
    from analytics.app_bridge import unfilmed_goal_pieces
    g = {"kind": "period_start", "period": 1, "clock_after": 90, "score_before": [1, 0], "score_after": [1, 1],
         "assumed_length": 480}
    maybe = unfilmed_goal_pieces({"assumed_period_starts": [dict(g)]})[0]
    assert maybe["label"] == "début de Q2 (si les périodes durent 8:00) → Q2 1:30" and maybe["assumed"] == "8:00"
    sure = unfilmed_goal_pieces({"assumed_period_starts": [dict(g, sure=True, sure_missing_s=90)]})[0]
    assert sure["label"] == "début de Q2 → Q2 1:30" and sure["assumed"] is None


def test_report_gap_unconditional_when_sure():
    from analytics.cli import assumed_period_starts, filmed_gaps
    rows = [{"periode": 1, "chrono": 60, "equipe": "A"}, {"periode": 2, "chrono": 30, "equipe": "B"}]
    sure = assumed_period_starts(_two_parts(90), rows, 480)
    assert sure and sure[0]["sure"] is True
    maybe = assumed_period_starts(_two_parts(356), rows, 480)
    assert maybe and "sure" not in maybe[0]
    from analytics.report import _gap_len, _gap_span
    gs, gm = filmed_gaps(sure, rows, 480)[0], filmed_gaps(maybe, rows, 480)[0]
    assert gs["duree_supposee"] == 480 and gs["debut_sur_min"] == 90 and "debut_sur_min" not in gm
    assert _gap_span(gs) == "début de P2 → P2 1:30"
    assert _gap_len(gs) == "au moins 1:30 de jeu, 6:30 si les périodes durent 8:00"
    assert _gap_span(gm) == "début de P2 (si les périodes durent 8:00) → P2 5:56"
    assert _gap_len(gm) == "2:04 de jeu"


def test_score_flow_hole_quantity_keeps_hypothesis():
    from analytics.report import score_flow_html
    hole = {"debut": 480, "fin": 864, "buts": 1, "periode": 1, "periode_apres": 2, "chrono_avant": 0, "chrono_apres": 96,
            "duree_supposee": 480, "debut_sur_min": 84}
    S = {"noms": {"A": "Granville", "B": "Lille"},
         "deroule_score": {"changements_en_tete": 0, "egalisations": 1, "ecart_max": {"A": 1, "B": 0},
                           "temps": {"A": 80, "B": 0, "egalite": 486, "total": 566, "non_filme": 384},
                           "trous_non_filmes": [hole]}}
    html = score_flow_html(S)
    assert "hors 6:24 non filmées si les périodes durent 8:00 où le score a changé (début de P2 → P2 1:36)" in html
