"""P3-2612 (suite de P3-2586) : contrôle du score avec le tableau d'un match YouTube en plusieurs liens commencé en cours de
match : « les buts marqués avant le début de la vidéo », « (0 s : vidéo commencée en cours de match) » — il y a plusieurs
vidéos ; vidéo importée : inchangé."""
from analytics.app_bridge import score_check

START = {"left": 2, "right": 1, "second": 0.0}


def test_link_parts_say_first_link():
    ocr = {"left": 3, "right": 2, "second": 179.9,
           "place": "179,9 s de la chronologie du match (89,9 s de la vidéo 2)"}
    got = score_check({"A": 1, "B": 1}, ocr, a_side="left", start_score=START)
    assert got["status"] == "concordant"
    assert "les 3 buts marqués avant le début de la vidéo 1 (premier lien du match) ne sont pas dans le codage" in got["message"]
    assert "(0,0 s de la chronologie du match : vidéo 1 commencée en cours de match)" in got["message"]
    assert "correspond aux buts marqués pendant les vidéos du match :" in got["message"]
    assert "à 179,9 s de la chronologie du match (89,9 s de la vidéo 2)" in got["message"]


def test_single_video_unchanged():
    got = score_check({"A": 1, "B": 1}, {"left": 3, "right": 2, "second": 180}, a_side="left", start_score=START)
    assert "avant le début de la vidéo ne sont pas dans le codage" in got["message"]
    assert "(0,0 s : vidéo commencée en cours de match)" in got["message"]
