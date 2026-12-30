"""P3-1970 : temps en tête mesuré depuis un début de période supposé (durée non réglée) : « sur 16:00 de jeu, dont 6:30
non filmées … (début de P2 …) : début de P1 non filmé (…) » ne chiffrait pas le début de P1 manquant (6:30 si les
périodes durent 8:00), alors que le morceau de P2 l'était : le lecteur pouvait croire 9:30 filmées (sonde 637
`sonde_youtube_capture.py --parties 2 --xml --feuilles ecart --tableaux ecart --vitesse 1`)."""
from analytics import report


def _S(**sv):
    return {"noms": {"A": "Granville", "B": "Lille"},
            "deroule_score": {"changements_en_tete": 0, "egalisations": 1, "ecart_max": {"A": 1, "B": 0},
                              "temps": {"A": 30, "B": 0, "egalite": 450, "total": 480}, "fin_filmee": 480},
            "debut_video_suppose": dict({"period": 1, "clock": 90, "second": 0.0, "sure": True}, **sv)}


def test_quantite_supposee_dite():
    html = report.score_flow_html(_S(missing_play_s=390.0, period_length_s=480))
    assert ("début de P1 non filmé (première lecture du tableau à P1 1:30, durée de période non réglée : 6:30 de jeu "
            "si les périodes durent 8:00)") in html


def test_sans_quantite_inchange():
    html = report.score_flow_html(_S())
    assert "début de P1 non filmé (première lecture du tableau à P1 1:30, durée de période non réglée)" in html
