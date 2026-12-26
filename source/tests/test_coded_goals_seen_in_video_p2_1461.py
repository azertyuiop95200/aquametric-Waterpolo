"""P2-1461 : vidéo commencée en cours de match (tableau 4–3 dès la première image, puis 5–4) et codage des seuls
moments filmés (+1 / +1) : « Écart à vérifier … au-dessus pour chaque équipe » alors que le codage correspond
exactement aux buts vus (sonde du passage 543)."""
from analytics.app_bridge import score_check
from services.analysis_diagnostics import analysis_diagnostics
from tests.test_goals_before_video_start_p2_1460 import _capture, _obs

START = {"left": 4, "right": 3, "second": 0.0}
LAST = {"left": 5, "right": 4, "second": 60.0}


def test_codage_egal_aux_buts_vus_pendant_la_video():
    check = score_check({"A": 1, "B": 1}, LAST, missing_periods=[1, 2, 4], a_side="left", start_score=START)
    assert check["status"] == "concordant"
    assert check["message"] == (
        "Le score codé (1–1) correspond aux buts marqués pendant la vidéo : le tableau affichait déjà 4–3 à sa première "
        "lecture (0,0 s : vidéo commencée en cours de match), puis 5–4 à 60 s, soit +1 / +1 (équipes placées d'après "
        "leurs noms lus sur le bandeau) ; les 7 buts marqués avant le début de la vidéo ne sont pas dans le codage : "
        "score du match au dernier relevé du tableau, 5–4.")


def test_ordre_des_equipes_et_ecarts_restent_signales():
    # équipes placées : buts vus +1 (gauche) / +2 (droite), codés 2–1 pour A (à gauche) → écart, pas concordant
    last = {"left": 5, "right": 5, "second": 60.0}
    assert score_check({"A": 2, "B": 1}, last, missing_periods=[1, 2], a_side="left", start_score=START)["status"] == "ecart"
    # sans côtés prouvés : paire non ordonnée
    assert score_check({"A": 2, "B": 1}, last, missing_periods=[1, 2], start_score=START)["status"] == "concordant"
    # un but vu non codé : écart comme avant
    assert score_check({"A": 1, "B": 0}, LAST, missing_periods=[1, 2], a_side="left", start_score=START)["status"] == "ecart"
    # feuille de totaux : jamais comparée aux seuls buts vus
    assert score_check({"A": 1, "B": 1}, LAST, source="feuille", a_side="left", start_score=START)["status"] != "concordant"
    # sans score de départ : message d'avant
    assert "au-dessus" in score_check({"A": 1, "B": 1}, LAST, missing_periods=[1, 2, 4], a_side="left")["message"]


def test_score_de_depart_lu_des_la_premiere_image_seulement():
    diag = analysis_diagnostics(_capture(1, 0.0, _obs(0))["automatic"], [])
    assert diag["video_start_score"] == {"left": 4, "right": 3, "second": 0.0}
    assert analysis_diagnostics(_capture(1, 0.0, _obs(9))["automatic"], [])["video_start_score"] is None  # lu à 9 s
    assert analysis_diagnostics(_capture(1, 0.0, _obs(0, start=(0, 0)))["automatic"], [])["video_start_score"] is None
