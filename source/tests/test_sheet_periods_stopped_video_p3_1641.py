"""P3-1641 (sonde du passage 604 : un seul fichier vidéo Q1–Q2, arrêté à Q2 6:30, feuilles par joueuse Q1.csv … Q4.csv,
Lille 1 but en Q3) : « le but des feuilles de P3, P4 n'a pas encore été vu » — « pas encore » laisse croire qu'il le sera
(vrai seulement pour des captures du lien en attente) et la feuille de P4, sans but, était nommée avec celle de P3.
Désormais : « le but de la feuille de P3 n'a pas été filmé (aucun but de la feuille de P4) »."""
from analytics.app_bridge import score_check

OCR = {"left": 2, "right": 1, "second": 199.8}
STOP = {"period": 2, "clock": 390.0, "second": 199.8}
Q = {1: {"A": 1, "B": 0}, 2: {"A": 1, "B": 1}, 3: {"A": 0, "B": 1}, 4: {"A": 0, "B": 0}}


def test_video_arretee_buts_suivants_pas_filmes():
    msg = score_check({"A": 2, "B": 2}, OCR, source="feuille", a_side="left", video_end=STOP, sheet_period_goals=Q)["message"]
    assert msg.endswith("Buts des feuilles de P1 à P2 : 2–1, comme le tableau à ce moment ; le but de la feuille de P3 n'a "
                        "pas été filmé (aucun but de la feuille de P4)."), msg
    assert "pas encore" not in msg
    two = {**Q, 4: {"A": 1, "B": 0}}
    msg = score_check({"A": 3, "B": 2}, OCR, source="feuille", a_side="left", video_end=STOP, sheet_period_goals=two)["message"]
    assert msg.endswith("les 2 buts des feuilles de P3, P4 n'ont pas été filmés."), msg


def test_captures_en_attente_inchangees():
    capt = dict(STOP, uncaptured_parts=[2])
    msg = score_check({"A": 2, "B": 2}, OCR, source="feuille", a_side="left", video_end=capt, sheet_period_goals=Q)["message"]
    assert msg.endswith("le but de la feuille de P3 n'a pas encore été vu (aucun but de la feuille de P4)."), msg
