"""P3-1840 : « MT1 : Lille 1 but sur la feuille de MT1, 0 codé (… ; fin de MT1 non filmée …) » ne nommait pas le morceau absent du
début de P2 où le tableau lu passe de 1–0 à 1–1 (lacune 623, sonde `sonde_deux_fichiers.py --feuilles mt-juste
--lille-goal-unfilmed`). Maintenant la phrase le nomme ; rien n'est corrigé."""
from analytics.app_bridge import unfilmed_goal_pieces
from analytics.box_score import period_goal_checks

NAMES = {"A": "Granville", "B": "Lille"}
EVENTS = [{"type": "tir", "issue": "but", "equipe": "A", "periode": 1},
          {"type": "tir", "issue": "but", "equipe": "A", "periode": 2}]
HALVES = {1: {"A": 2, "B": 1}, 2: {"A": 0, "B": 0}}
END = {"period": 2, "clock": 270, "second": 179.8, "later_periods": [3, 4]}
DIAG = {"assumed_period_starts": [{"period": 1, "kind": "period_start", "clock_after": 356, "assumed_length": 480,
                                   "score_before": [1, 0], "score_after": [1, 1]}]}


def test_piece_periods():
    [piece] = unfilmed_goal_pieces(DIAG)
    assert piece["periods"] == [2]
    proven = unfilmed_goal_pieces({"unfilmed_gaps": [{"period": 1, "kind": "period_junction", "clock_before": 60,
                                                      "clock_after": 400, "score_before": [0, 0], "score_after": [0, 1]}]})
    assert proven[0]["periods"] == [1, 2]


def test_half_names_unfilmed_piece_before_end():
    out = period_goal_checks(HALVES, EVENTS, NAMES, halves=True, video_end=END, unfilmed_pieces=unfilmed_goal_pieces(DIAG))
    assert out[0] == ("MT1 : Lille 1 but sur la feuille de MT1, 0 codé (feuille de la mi-temps comparée aux buts codés de cette "
                      "mi-temps ; morceau absent de la vidéo (début de P2 (si les périodes durent 8:00) → P2 5:56) où le tableau de score "
                      "lu passe de 1–0 à 1–1 : un but a pu y être marqué, sans pouvoir être codé ; fin de MT1 non filmée (vidéo "
                      "arrêtée en P2 4:30) : des buts marqués ensuite peuvent manquer au codage).")


def test_unchanged_for_other_period_or_fewer_goals():
    pieces = unfilmed_goal_pieces(DIAG)
    per = {1: {"A": 1, "B": 1}, 2: {"A": 1, "B": 0}}
    out = period_goal_checks(per, EVENTS, NAMES, unfilmed_pieces=pieces)
    assert out[0].startswith("P1 : Lille 1 but") and "morceau absent" not in out[0]  # morceau en P2, écart en P1
    fewer = period_goal_checks({1: {"A": 1, "B": 0}, 2: {"A": 0, "B": 0}}, EVENTS, NAMES, halves=True, unfilmed_pieces=pieces)
    assert "morceau absent" not in fewer[0]  # feuille en dessous du codage
