"""P2-300 : les buts lus au tableau s'affichent en français (« Goal candidate home » avant), instants à la virgule."""
from services.autonomous_engine import infer_candidates
from services.event_labels import event_label


def test_scoreboard_goal_candidates_are_labelled_in_french():
    assert event_label("goal_candidate_home") == "But candidat — score de gauche du bandeau (à vérifier)"
    assert event_label("goal_candidate_away") == "But candidat — score de droite du bandeau (à vérifier)"
    assert "Variation du score" in event_label("score_change_window_home")


def test_score_change_summary_uses_french_decimals():
    rows = [{"second": s, "home_score": h, "away_score": 2, "period": 2, "clock_seconds": c, "ocr_confidence": 0.92}
            for s, h, c in ((26.6, 3, 452), (39.9, 3, 439), (53.2, 4, 425), (66.5, 4, 412))]
    goal = [c for c in infer_candidates(rows, []) if c.event_type == "goal_candidate_home"][0]
    assert "entre 39,9 s et 53,2 s" in goal.summary and "replay;" not in goal.summary
