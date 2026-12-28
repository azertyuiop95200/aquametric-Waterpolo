"""P3-1693 (sonde du passage 609, `sonde_deux_fichiers.py --chevauchement --feuilles ecart --tableaux juste`, vidéo
arrêtée à P1 0:20 sur un tableau 1–1) : la page résultat disait « Buts de la feuille de P1 : 2–0, alors que le tableau
affichait 1–1 à ce moment : à vérifier (but marqué à la fin de P1 après la dernière lecture, feuille ou lecture du
tableau) ». Un but marqué ensuite ne peut pas expliquer un tableau qui compte DÉJÀ plus de buts pour Lille que la feuille :
seule la feuille ou la lecture est en cause, c'est dit."""
from analytics.app_bridge import score_check

END = {"period": 1, "clock": 20.0, "second": 180.0}
Q = {1: {"A": 2, "B": 0}, 2: {"A": 1, "B": 1}, 3: {"A": 0, "B": 0}, 4: {"A": 0, "B": 0}}


def test_tableau_deja_en_avance_cause_juste():
    msg = score_check({"A": 3, "B": 1}, {"left": 1, "right": 1, "second": 180.0}, source="feuille", a_side="left",
                      video_end=END, sheet_period_goals=Q)["message"]
    assert ("Buts de la feuille de P1 : 2–0, alors que le tableau affichait déjà 1–1 à ce moment : à vérifier (feuille ou "
            "lecture du tableau ; le tableau compte déjà plus de buts que la feuille jusqu'à la fin de P1, un but marqué "
            "après la dernière lecture ne l'explique pas).") in msg, msg
    assert "but marqué à la fin de P1" not in msg
    # côtés inconnus : 1–1 ne tient dans 2–0 d'aucune façon
    msg = score_check({"A": 3, "B": 1}, {"left": 1, "right": 1, "second": 180.0}, source="feuille", a_side=None,
                      video_end=END, sheet_period_goals=Q)["message"]
    assert "affichait déjà 1–1" in msg, msg


def test_tableau_en_retard_inchange():
    msg = score_check({"A": 3, "B": 1}, {"left": 1, "right": 0, "second": 180.0}, source="feuille", a_side="left",
                      video_end=END, sheet_period_goals=Q)["message"]
    assert ("Buts de la feuille de P1 : 2–0, alors que le tableau affichait 1–0 à ce moment : à vérifier (but marqué à la "
            "fin de P1 après la dernière lecture, feuille ou lecture du tableau).") in msg, msg
