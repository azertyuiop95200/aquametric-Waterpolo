"""P3-2652 (sonde 705 `sonde_deux_fichiers.py --trois --lille-goal-unfilmed`) : contrôle du score avec le tableau —
« (P2 4:30 → fin de P2 …, score lu 2–1 avant, 3–1 après; début de P2 … → P2 5:58, score lu 1–0 avant, 1–1 après) » :
morceaux hors de l'ordre du match (prouvés d'abord, supposés ensuite) et « ; » collé."""
from analytics.app_bridge import _unfilmed_goals_check, unfilmed_goal_pieces


def _diag():
    return {"unfilmed_gaps": [{"period": 2, "kind": "period_end", "clock_before": 270, "score_before": [2, 1],
                               "score_after": [3, 1]}],
            "assumed_period_starts": [{"period": 1, "kind": "period_start", "clock_after": 358, "assumed_length": 480,
                                       "score_before": [1, 0], "score_after": [1, 1]}]}


def test_pieces_in_match_order():
    labels = [p["label"] for p in unfilmed_goal_pieces(_diag())]
    assert labels[0].startswith("début de Q2") and labels[1].startswith("Q2 4:30 → fin de Q2")


def test_message_separator():
    check = _unfilmed_goals_check({"A": 2, "B": 1}, {"left": 3, "right": 2}, unfilmed_goal_pieces(_diag()), "left")
    assert check and "1–1 après ; Q2 4:30 → fin de Q2" in check["message"]
