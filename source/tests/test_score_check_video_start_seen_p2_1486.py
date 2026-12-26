"""P2-1486 : vidéo commencée en cours de match (score déjà au tableau), codage des moments filmés avec une erreur : l'écart
dit les buts marqués pendant la vidéo au lieu de s'arrêter à « le codage incomplet peut l'expliquer »."""
from analytics.app_bridge import score_check

START = {"left": 4, "right": 3, "second": 0.0}
LAST = {"left": 9, "right": 7, "second": 60.0}


def test_ecart_dit_les_buts_vus_pendant_la_video():
    check = score_check({"A": 5, "B": 3}, LAST, None, [1, 2], start_score=START)
    assert check["status"] == "ecart"
    assert check.get("start_seen_mismatch") is True
    msg = check["message"]
    assert "déjà 4–3 à sa première lecture" in msg
    assert "+5 / +4 marqués pendant la vidéo" in msg
    assert "différent du codage (5–3)" in msg
    assert "le codage incomplet peut l'expliquer." not in msg
    assert "peut en expliquer une partie" in msg


def test_cotes_prouves_comparaison_dans_l_ordre():
    check = score_check({"A": 5, "B": 3}, LAST, None, [1, 2], start_score=START, a_side="right")
    assert check["status"] == "ecart"
    assert "+4 / +5 marqués pendant la vidéo dans l'ordre du score codé" in check["message"]


def test_inchange_sans_score_de_depart_ni_periode_manquante_ni_feuille():
    plain = score_check({"A": 5, "B": 3}, LAST, None, [1, 2])
    assert "le codage incomplet peut l'expliquer." in plain["message"] and "start_seen_mismatch" not in plain
    full = score_check({"A": 5, "B": 3}, LAST, None, None, start_score=START)
    assert "start_seen_mismatch" not in full and "première lecture" not in full["message"]
    sheet = score_check({"A": 5, "B": 3}, LAST, None, [1, 2], source="feuille", start_score=START)
    assert "start_seen_mismatch" not in sheet
    seen = score_check({"A": 5, "B": 4}, LAST, None, [1, 2], start_score=START)
    assert seen["status"] == "concordant"
