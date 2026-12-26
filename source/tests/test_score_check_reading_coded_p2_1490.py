"""P2-1490 : contrôle tableau / codage « partiel » (tableau sous le score codé) précisé par le score codé au moment de la
dernière lecture, d'après les instants vidéo des buts codés.

Sonde (passage 558) : deux liens YouTube capturés (bandeau sans chrono, 3–2 relu jusqu'à 1197 s) + deux fichiers de stats
(colonne partie, video_s) dont un but en trop codé à 1100 s : la page disait « la lecture du tableau peut s'arrêter avant
la fin du match » alors que tous les buts codés sont AVANT la dernière lecture : c'est un écart à vérifier.
"""
from analytics.app_bridge import coded_score_at_reading, score_check


def _goal(team, video):
    return {"type": "tir", "issue": "but", "equipe": team, "video_s": video, "periode": 1, "chrono": 300}


OCR = {"left": 3, "right": 2, "second": 1197.0}


def test_extra_goal_before_last_reading_is_an_ecart_not_partial():
    rows = [_goal("A", 102), _goal("B", 402), _goal("A", 598), _goal("A", 900), _goal("B", 1150), _goal("A", 1100)]
    reading = coded_score_at_reading(rows, 1197.0)
    assert reading == {"A": 4, "B": 2, "after": 0, "second": 1197.0}
    before = score_check({"A": 4, "B": 2}, OCR, a_side="left")
    assert before["status"] == "partiel"  # sans l'information : « la lecture peut s'arrêter avant la fin »
    check = score_check({"A": 4, "B": 2}, OCR, a_side="left", reading_coded=reading)
    assert check["status"] == "ecart" and check["reading_coded_match"] is False
    assert ("Écart à vérifier : dernier score relu au tableau à 1197 s : 3–2 ; d'après les instants vidéo des buts codés, "
            "le codage donnait déjà 4–2 à ce moment (équipes placées d'après leurs noms lus sur le bandeau ; aucun but codé "
            "après), au-dessus du tableau") in check["message"]
    assert "peut s'arrêter avant la fin" not in check["message"]


def test_goals_coded_after_last_reading_keep_partial_with_explanation():
    rows = [_goal("A", 102), _goal("B", 402), _goal("A", 598), _goal("A", 1300)]
    ocr = {"left": 2, "right": 1, "second": 900.0}
    reading = coded_score_at_reading(rows, 900.0)
    check = score_check({"A": 3, "B": 1}, ocr, reading_coded=reading)
    assert check["status"] == "partiel" and check["reading_coded_match"] is True
    assert ("D'après les instants vidéo des buts codés, le codage donnait 2–1 à cette dernière lecture (900 s), comme le "
            "tableau (ordre des équipes à confirmer) : le but codé après ce moment n'est pas relu au tableau") in check["message"]


def test_wrong_team_before_last_reading_said_and_undecidable_cases_left_alone():
    # Côtés prouvés : 2–1 lu, codage 1–2 à ce moment (but attribué à l'autre équipe) puis un but après → écart.
    rows = [_goal("A", 100), _goal("B", 400), _goal("B", 600), _goal("A", 1300)]
    reading = coded_score_at_reading(rows, 900.0)
    check = score_check({"A": 2, "B": 2}, {"left": 2, "right": 1, "second": 900.0}, a_side="left", reading_coded=reading)
    assert check["status"] == "ecart" and "le codage donnait déjà 1–2 à ce moment" in check["message"]
    # But codé à ± 20 s de la lecture, but sans instant vidéo : rien n'est décidé.
    assert coded_score_at_reading(rows + [_goal("A", 890)], 900.0) is None
    assert coded_score_at_reading(rows + [_goal("A", None)], 900.0) is None
    # Feuille de totaux, vidéo commencée en cours de match : contrôle inchangé.
    base = score_check({"A": 4, "B": 2}, OCR, source="feuille")
    assert score_check({"A": 4, "B": 2}, OCR, source="feuille", reading_coded={"A": 4, "B": 2, "after": 0, "second": 1197}) == base
    assert score_check({"A": 4, "B": 2}, OCR, start_score={"left": 1, "right": 0, "second": 0},
                       reading_coded={"A": 4, "B": 2, "after": 0, "second": 1197}).get("reading_coded_match") is None
