"""P3-1870 (lacune du passage 626) : feuilles de P1 2–0, de P2 0–1, vidéo arrêtée à la fin de P2 (chrono à 0:00, tableau 1–1),
tableau lu 1–0 dès le début de P2. Le contrôle « Buts des feuilles de P1 à P2 : 2–1, alors que le tableau affichait 1–1 à la fin
de P2 (chrono à 0:00) : à vérifier » ne disait pas que l'écart apparaît avant P2 (dit plus bas et dans l'en-tête). Rien n'est
corrigé ni affirmé."""
from analytics.app_bridge import score_check

OCR = {"left": 1, "right": 1, "second": 179.9}
Q = {1: {"A": 2, "B": 0}, 2: {"A": 0, "B": 1}, 3: {"A": 0, "B": 0}, 4: {"A": 0, "B": 0}}
START = {"left": 1, "right": 0, "clock": 478.0, "second": 92.0}


def _msg(start=START, a_side="left", q=Q):
    end = {"period": 2, "clock": 0.0, "second": 179.9, "later_periods": [3, 4]}
    if start is not None:
        end["period_start"] = start
    return score_check({"A": 2, "B": 1}, OCR, source="feuille", a_side=a_side, video_end=end, sheet_period_goals=q)["message"]


def test_fin_de_periode_lue_renvoie_au_debut_de_la_periode():
    msg = _msg()
    assert ("Buts des feuilles de P1 à P2 : 2–1, alors que le tableau affichait 1–1 à la fin de P2 (chrono à 0:00) : à "
            "vérifier (feuille ou lecture du tableau). L'écart apparaît avant P2 : le tableau lu en P2 7:58 (1–0, première "
            "lecture de P2) compte déjà moins de buts que la feuille de P1.") in msg, msg
    # côtés inconnus : 1–0 et 0–1 tous deux en retard sur 2–0
    assert "L'écart apparaît avant P2" in _msg(a_side=None)


def test_tableau_d_equipes_par_periode():
    msg = _msg(q=dict(Q, doc="tableau"))
    assert ("L'écart apparaît avant P2 : le tableau de score lu en P2 7:58 (1–0, première lecture de P2) compte déjà moins "
            "de buts que le tableau d'équipes de P1.") in msg, msg


def test_debut_de_periode_conforme_ou_absent_inchange():
    for start in (None, {"left": 2, "right": 0, "clock": 478.0, "second": 92.0}):
        msg = _msg(start, q={**Q, 2: {"A": 0, "B": 2}})
        assert msg.rstrip().endswith("(chrono à 0:00) : à vérifier (feuille ou lecture du tableau)."), msg
        assert "apparaît avant" not in msg
