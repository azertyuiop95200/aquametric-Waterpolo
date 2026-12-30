"""P3-2001 (sonde 640 `sonde_deux_fichiers.py --duree 7:00 --q2-start 360 --q2-fige 20 --lille-goal-unfilmed --tableaux ecart
--feuilles juste`) : « le tableau de score lu en P2 6:00 (1–1, première lecture de P2) compte déjà moins de buts que le tableau
d'équipes de P1 » alors que 1–1 et 2–0 font le même total : une seule équipe est en retard. Maintenant : « … que le tableau
d'équipes de P1 (2–0) pour une équipe ». Total plus faible : inchangé (P3-1760). Rien n'est corrigé."""
from analytics.app_bridge import score_check

OCR = {"left": 2, "right": 1, "second": 180.0}
Q = {1: {"A": 2, "B": 0}, 2: {"A": 1, "B": 1}, 3: {"A": 0, "B": 0}, 4: {"A": 0, "B": 0}}


def _msg(start, a_side="left"):
    end = {"period": 2, "clock": 290.0, "second": 180.0, "later_periods": [3, 4], "period_start": start}
    return score_check({"A": 3, "B": 1}, OCR, source="feuille", a_side=a_side, video_end=end, sheet_period_goals=Q)["message"]


def test_same_total_one_team_behind_said():
    msg = _msg({"left": 1, "right": 1, "clock": 360.0, "second": 93.0})
    assert ("le tableau lu en P2 6:00 (1–1, première lecture de P2) compte déjà moins de buts que la feuille de P1 (2–0) pour "
            "une équipe, un but marqué à la fin de P2 après la dernière lecture ne l'explique pas).") in msg, msg


def test_lower_total_unchanged():
    msg = _msg({"left": 1, "right": 0, "clock": 360.0, "second": 93.0})
    assert "compte déjà moins de buts que la feuille de P1, un but" in msg, msg
