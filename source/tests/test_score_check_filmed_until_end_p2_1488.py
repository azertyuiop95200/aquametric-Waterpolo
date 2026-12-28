"""P2-1488 : vidéo commencée (tableau 4–3) ET arrêtée (Q3 2:00, 5–4) en cours de match, codage de Q3 seulement, avec un
but codé après la fin de la vidéo : les buts codés jusqu'à la fin de la vidéo (1–1) égalent les buts vus (+1 / +1) →
« partiel », plus un écart « des buts y sont en trop »."""
from analytics.app_bridge import score_check

START = {"left": 4, "right": 3, "second": 0.0}
LAST = {"left": 5, "right": 4, "second": 120.0}
END = {"A": 1, "B": 1, "after": 1, "period": 3, "clock": 120.0, "second": 120.0}


def test_codage_juste_jusqu_a_la_fin_de_la_video():
    check = score_check({"A": 2, "B": 1}, LAST, None, [1, 2, 4], a_side="left", start_score=START, end_score=END)
    assert check["status"] == "partiel" and check["filmed_until_end"] is True
    msg = check["message"]
    assert msg.startswith("Le codage correspond aux buts marqués pendant la vidéo jusqu'à sa fin : le tableau affichait "
                          "déjà 4–3 à sa première lecture (0,0 s : vidéo commencée en cours de match), puis 5–4 à 120 s, "
                          "soit +1 / +1")
    assert "le codage donnait 1–1 au dernier chrono lu (Q3 2:00) ; le but codé après ce moment n'a pas été filmé" in msg
    assert "le score codé (2–1) n'est donc pas vérifié par le tableau" in msg
    assert "alors que le tableau affichait" not in msg and "Écart" not in msg


def test_ecart_garde_si_les_buts_jusqu_a_la_fin_different():
    bad = score_check({"A": 2, "B": 1}, LAST, None, [1, 2, 4], a_side="left", start_score=START,
                      end_score=dict(END, A=2, B=0))
    assert bad["status"] == "ecart" and bad.get("start_seen_mismatch") is True
    # côtés inversés : +1 / +1 reste égal ; sans score de départ : contrôle d'avant
    assert score_check({"A": 2, "B": 1}, LAST, None, [1, 2, 4], start_score=START, end_score=END)["status"] == "partiel"
    plain = score_check({"A": 2, "B": 1}, LAST, None, [1, 2, 4], a_side="left", end_score=END)
    assert plain["status"] == "ecart" and "filmed_until_end" not in plain
    # total incohérent (buts après ≠ codé − codé à la fin) : rien
    odd = score_check({"A": 2, "B": 1}, LAST, None, [1, 2, 4], a_side="left", start_score=START,
                      end_score=dict(END, after=3))
    assert odd["status"] == "ecart"


def test_captures_du_lien_arretees_pas_la_video_jusqu_a_sa_fin():
    """Lacune du passage 600 : captures YouTube arrêtées avant les dernières parties (P2-1612 / P3-1614)."""
    msg = score_check({"A": 2, "B": 1}, LAST, None, [1, 2, 4], a_side="left", start_score=START,
                      end_score=dict(END, uncaptured_parts=[3]))["message"]
    assert msg.startswith("Le codage correspond aux buts marqués pendant les captures du lien, jusqu'à leur arrêt : le "
                          "tableau affichait déjà 4–3 à la première lecture (0,0 s : vidéo commencée en cours de match)"), msg
    assert "le but codé après ce moment n'a pas encore été vu (partie 3 du lien pas encore capturée)" in msg
    assert "la vidéo jusqu'à sa fin" not in msg and "filmé" not in msg
