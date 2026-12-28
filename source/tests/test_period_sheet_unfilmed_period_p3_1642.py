"""P3-1642 (sonde du passage 604 : un seul fichier vidéo Q1–Q2 arrêté à Q2 6:30, feuilles Q1.csv … Q4.csv, Lille 1 but en
Q3) : la page Statistiques disait « P3 : Lille 1 but sur la feuille de P3, non codé(s) (aucune action codée dans cette
période) » sans dire que P3 n'est pas filmée (impossible à coder depuis la vidéo). Désormais dit."""
from analytics.box_score import period_goal_checks

EVENTS = [{"periode": 1, "type": "tir", "issue": "but", "equipe": "A"},
          {"periode": 2, "type": "tir", "issue": "but", "equipe": "B"},
          {"periode": 2, "type": "tir", "issue": "but", "equipe": "A"}]
GOALS = {1: {"A": 1, "B": 0}, 2: {"A": 1, "B": 1}, 3: {"A": 0, "B": 1}, 4: {"A": 0, "B": 0}}
NAMES = {"A": "Granville", "B": "Lille"}


def test_periode_non_filmee_dite():
    end = {"period": 2, "clock": 390, "second": 199.8, "later_periods": [3, 4]}
    out = period_goal_checks(GOALS, EVENTS, NAMES, video_end=end)
    assert out == ["P3 : Lille 1 but sur la feuille de P3, non codé(s) (aucune action codée dans cette période : P3 non "
                   "filmée, vidéo arrêtée en P2)."], out


def test_inchange_sans_arret_ou_periode_filmee():
    plain = ["P3 : Lille 1 but sur la feuille de P3, non codé(s) (aucune action codée dans cette période)."]
    for end in (None, {}, {"period": 3, "later_periods": [4]}, {"period": "x", "later_periods": [3]}):
        assert period_goal_checks(GOALS, EVENTS, NAMES, video_end=end) == plain, end
    halves = {1: {"A": 2, "B": 1}, 2: {"A": 0, "B": 1}}
    out = period_goal_checks(halves, EVENTS, NAMES, halves=True, video_end={"period": 2, "later_periods": [3, 4]})
    assert all("non filmée" not in o for o in out), out
