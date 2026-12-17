"""P2-578 : contrôles « partiel » / « au-dessus » / tirs au but faits dans l'ordre quand les côtés sont prouvés."""
from analytics.app_bridge import score_check


def _ocr(l, r):
    return {"left": l, "right": r, "second": 1500}


def test_partial_same_order_stays_partial():
    c = score_check({"A": 5, "B": 2}, _ocr(3, 1), a_side="left")
    assert c["status"] == "partiel"
    assert "3–1" in c["message"] and "noms lus" in c["message"]


def test_partial_inverse_order_is_gap():
    # 3–1 lu, mais A est à droite : A=1, B=3 > 2 → pas une lecture arrêtée tôt.
    c = score_check({"A": 5, "B": 2}, _ocr(3, 1), a_side="right")
    assert c["status"] == "ecart"
    assert "1–3" in c["message"]


def test_partial_without_sides_unchanged():
    assert score_check({"A": 5, "B": 2}, _ocr(1, 3))["status"] == "partiel"  # ordre inconnu : paire non ordonnée


def test_partial_right_side_correct_order():
    c = score_check({"A": 5, "B": 2}, _ocr(1, 3), a_side="right")
    assert c["status"] == "partiel"


def test_above_with_missing_periods_ordered():
    c = score_check({"A": 2, "B": 1}, _ocr(4, 3), missing_periods=[3, 4], a_side="left")
    assert c["status"] == "ecart" and "codage incomplet" in c["message"]


def test_above_with_missing_periods_inverse_not_excused():
    # 4–1 lu, A à droite : A=1 < 2 → le codage incomplet ne suffit pas à l'expliquer.
    c = score_check({"A": 2, "B": 1}, _ocr(4, 1), missing_periods=[3, 4], a_side="right")
    assert c["status"] == "ecart" and "codage incomplet" not in c["message"]
    assert "mauvaise équipe" in c["message"]


def test_above_without_sides_unchanged():
    c = score_check({"A": 2, "B": 1}, _ocr(1, 4), missing_periods=[3, 4])
    assert "codage incomplet" in c["message"]


def test_shootout_ordered_concordant_and_inverse():
    so = {"A": {"buts": 3}, "B": {"buts": 2}}
    ok = score_check({"A": 10, "B": 10}, _ocr(13, 12), shootout=so, a_side="left")
    assert ok["status"] == "concordant" and "noms lus" in ok["message"]
    bad = score_check({"A": 10, "B": 10}, _ocr(13, 12), shootout=so, a_side="right")
    assert bad["status"] == "ecart" and "inverse" in bad["message"]
    assert score_check({"A": 10, "B": 10}, _ocr(12, 13), shootout=so)["status"] == "concordant"


def test_invalid_side_ignored():
    assert score_check({"A": 5, "B": 2}, _ocr(1, 3), a_side="haut")["status"] == "partiel"


# --- Buts candidats libellés avec le nom de l'équipe quand le côté du bandeau est prouvé ---------------------------
from pathlib import Path

from services.analysis_diagnostics import analysis_diagnostics, label_candidate_sides

SIDES = {"left": "Granville Water-Polo", "right": "CN Marseille", "own_side": "left", "readings": 4, "example": "x"}
CANDS = [{"event_type": "goal_candidate_home", "second": 30}, {"event_type": "goal_candidate_away", "second": 90},
         {"event_type": "score_change_window_away", "second": 120},
         {"event_type": "shootout_goal_candidate_home", "second": 2000},
         {"event_type": "whistle_candidate", "second": 50}, {"event_type": "goal_candidate", "second": 60}]


def test_sided_candidates_get_the_team_read_on_the_scoreboard():
    out = label_candidate_sides(CANDS, SIDES)
    assert [c.get("side_team") for c in out] == ["Granville Water-Polo", "CN Marseille", "CN Marseille",
                                                  "Granville Water-Polo", None, None]
    assert "side_team" not in CANDS[0]  # source intacte


def test_no_proven_sides_no_team_on_candidates():
    assert all("side_team" not in c for c in label_candidate_sides(CANDS, None))
    assert all("side_team" not in c for c in label_candidate_sides(CANDS, {"left": "A"}))


def test_sides_from_diagnostics_feed_candidates():
    def row(s, h, a, t):
        return {"second": s, "home_score": h, "away_score": a, "ocr_confidence": .8, "period": 2,
                "clock_seconds": 300 - s, "numbers": [h, a], "raw_text": t, "is_replay": False, "is_break": False,
                "is_final": False}
    rows = [row(10, 1, 0, "GWP 1 CNM 0 Q2 4:50"), row(20, 1, 0, "GWP 1 CNM 0 Q2 4:40"),
            row(30, 2, 0, "GWP 2 CNM 0 Q2 4:30"), row(40, 2, 0, "GWP 2 CNM 0 Q2 4:20")]
    diag = analysis_diagnostics({"observations": rows}, [], team_names=(["Granville Water-Polo"], ["CN Marseille"]))
    out = label_candidate_sides([{"event_type": "goal_candidate_home", "second": 25}], diag["scoreboard_sides"])
    assert out[0]["side_team"] == "Granville Water-Polo"


def test_reports_show_the_side_team_only_when_present():
    from jinja2 import Environment
    for name in ("analysis_result_clean_v2.html", "analysis_report_portable.html"):
        assert "side_team" in (Path("templates") / name).read_text(encoding="utf-8")
    tpl = Environment().from_string(
        "{{ c.event_type }}{% if c.side_team %} · côté de {{ c.side_team }} (nom lu sur le bandeau){% endif %}")
    assert "côté de CN Marseille" in tpl.render(c={"event_type": "goal_candidate_away", "side_team": "CN Marseille"})
    assert "côté de" not in tpl.render(c={"event_type": "goal_candidate_away"})
