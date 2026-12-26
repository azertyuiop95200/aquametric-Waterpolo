"""P2-1491 : vidéo commencée en cours de match + codage des seuls moments filmés, but codé après la dernière lecture du
tableau : « partiel » (le codage correspond aux buts vus jusque-là), pas « écart … des buts manquent »."""
from analytics.app_bridge import coded_score_at_reading, score_check

START = {"left": 4, "right": 3, "second": 0.0}
OCR = {"left": 5, "right": 4, "second": 1197}


def _rows(last_goal_s):
    return [dict(type="tir", issue="but", equipe="A", video_s=300),
            dict(type="tir", issue="but", equipe="B", video_s=600),
            dict(type="tir", issue="but", equipe="A", video_s=last_goal_s)]


def test_but_code_apres_la_derniere_lecture_partiel():
    rc = coded_score_at_reading(_rows(1250), 1197)
    assert rc == {"A": 1, "B": 1, "after": 1, "second": 1197.0}
    for periods in ([1, 2], None):
        for side in (None, "left"):
            check = score_check({"A": 2, "B": 1}, OCR, missing_periods=periods, a_side=side, start_score=START,
                                reading_coded=rc)
            assert check["status"] == "partiel"
            assert check["reading_coded_match"] is True
            assert "le codage donnait 1–1 à ce moment" in check["message"]
            assert "le but codé après ce moment n'est pas relu au tableau" in check["message"]
            assert "les 7 buts marqués avant le début de la vidéo ne sont pas dans le codage" in check["message"]
            assert "manquent" not in check["message"]


def test_but_en_trop_avant_la_derniere_lecture_reste_ecart():
    rc = coded_score_at_reading(_rows(1100), 1197)
    check = score_check({"A": 2, "B": 1}, OCR, missing_periods=[1, 2], start_score=START, reading_coded=rc)
    assert check["status"] == "ecart"
    assert check["reading_coded_match"] is False
    assert "peut en expliquer une partie" in check["message"]
    assert "le codage donnait 2–1 à la dernière lecture du tableau (1197 s, aucun but codé après)" in check["message"]
    assert "+1 / +1" in check["message"]


def test_sans_instant_video_ou_sans_score_de_depart_inchange():
    rows = _rows(1250)
    del rows[2]["video_s"]
    assert coded_score_at_reading(rows, 1197) is None
    before = score_check({"A": 2, "B": 1}, OCR, start_score=START)
    assert score_check({"A": 2, "B": 1}, OCR, start_score=START, reading_coded=None) == before
    # sans vidéo commencée en cours de match : contrôle P2-1490 (partiel) inchangé
    rc = coded_score_at_reading(_rows(1250), 1197)
    plain = score_check({"A": 6, "B": 4}, OCR, reading_coded={"A": 5, "B": 4, "after": 1, "second": 1197.0})
    assert plain["status"] == "partiel"
    assert rc["after"] == 1


START_CODED = {"A": 4, "B": 3, "period": 3, "clock": 300, "second": 0.0, "left": 4, "right": 3}


def test_p2_1492_codage_du_match_entier_but_en_trop_avant_la_derniere_lecture():
    """Vidéo commencée en cours de match, codage du match entier (buts d'avant la vidéo codés) : le score codé à la
    dernière lecture se compare au tableau (avant : « partiel », la lecture arrêtée tôt semblait l'expliquer)."""
    rc = {"A": 7, "B": 5, "after": 0, "second": 1197.0}
    check = score_check({"A": 7, "B": 5}, {"left": 6, "right": 5, "second": 1197}, a_side="left", start_score=START,
                        start_coded=START_CODED, reading_coded=rc)
    assert check["status"] == "ecart"
    assert "le codage donnait déjà 7–5 à ce moment" in check["message"]
    assert "le codage donnait 4–3, comme le tableau" in check["message"]


def test_p2_1492_codage_du_match_entier_but_apres_la_derniere_lecture():
    rc = {"A": 6, "B": 5, "after": 1, "second": 1197.0}
    check = score_check({"A": 7, "B": 5}, {"left": 6, "right": 5, "second": 1197}, a_side="left", start_score=START,
                        start_coded=START_CODED, reading_coded=rc)
    assert check["status"] == "partiel"
    assert check["reading_coded_match"] is True
    assert "le but codé après ce moment n'est pas relu au tableau" in check["message"]
