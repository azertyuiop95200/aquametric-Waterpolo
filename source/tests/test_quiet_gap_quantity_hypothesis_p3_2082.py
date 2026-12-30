"""P3-2082 (sonde 648 `sonde_youtube_capture.py --parties 2 --xml --xml-decalage 5 --tableaux ecart --feuilles mt-juste
--avant-capture`) : Q2 lue dès 1:30 juste après la fin de Q1 (début de Q2 sûrement absent, durée de période non réglée),
score inchangé. Le bandeau dit « début de P2 → P2 1:30 (au moins 1:30 de jeu, 6:30 si les périodes durent 8:00) » mais le
déroulé disait « sur 16:00 de jeu, dont 6:30 non filmées où le score lu au tableau n'a pas changé » : 6:30 affirmé. Maintenant :
« dont 6:30 non filmées si les périodes durent 8:00 (au moins 1:30) ». Morceau sans hypothèse : inchangé."""
from analytics.report import score_flow_html


def _S(gap):
    return {"noms": {"A": "Granville", "B": "Lille"},
            "deroule_score": {"changements_en_tete": 0, "egalisations": 1, "ecart_max": {"A": 1, "B": 0},
                              "temps": {"A": 490, "B": 0, "egalite": 470, "total": 960},
                              "trous_score_inchange": [gap]}}


def test_sure_start_quantity_keeps_hypothesis():
    gap = {"debut": 480, "fin": 870, "buts": 0, "periode": 1, "periode_apres": 2, "chrono_avant": 0, "chrono_apres": 90,
           "duree_supposee": 480, "debut_sur_min": 90}
    html = score_flow_html(_S(gap))
    assert ("dont 6:30 non filmées si les périodes durent 8:00 (au moins 1:30) où le score lu au tableau n'a pas changé "
            "(début de P2 → P2 1:30)") in html


def test_measured_gap_unchanged():
    gap = {"debut": 480, "fin": 604, "buts": 0, "periode": 1, "periode_apres": 2, "chrono_avant": 0, "chrono_apres": 356}
    html = score_flow_html(_S(gap))
    assert "dont 2:04 non filmées où le score lu au tableau n'a pas changé" in html
