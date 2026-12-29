"""P3-1780 (lacune du passage 617) : contrôle « partiel » feuille / tableau de score, vidéo arrêtée en P2, fichiers de période qui
ne comptent AUCUN but en P3 / P4 : « les buts marqués ensuite n'ont pas été filmés, le total … n'est donc pas vérifié » laissait
croire que l'écart venait des périodes non filmées, contredit par ces fichiers. Rien n'est corrigé ni affirmé sur la cause."""
from analytics.app_bridge import score_check

OCR = {"left": 2, "right": 1, "second": 120.0}
Q = {1: {"A": 2, "B": 0}, 2: {"A": 1, "B": 1}, 3: {"A": 0, "B": 0}, 4: {"A": 0, "B": 0}}
END = {"period": 2, "clock": 390.0, "second": 120.0, "later_periods": [3, 4]}


def _check(q=Q, end=END, total=(3, 1), a_side="left"):
    return score_check({"A": total[0], "B": total[1]}, OCR, source="feuille", a_side=a_side, video_end=end,
                       sheet_period_goals=q)


def test_aucun_but_apres_la_periode_de_l_arret():
    chk = _check()
    msg = chk["message"]
    assert chk["status"] == "partiel", chk
    assert ("la vidéo s'arrête avant la fin du match (dernier chrono lu au tableau : Q2 6:30, à 120,0 s) ; d'après les "
            "feuilles de P3, P4, aucun but n'est marqué après P2 : l'écart ne vient pas de P3, P4 (non filmées), le total de "
            "la feuille n'est pas vérifié par le tableau.") in msg, msg
    assert "les buts marqués ensuite n'ont pas été filmés" not in msg
    # le contrôle par période qui suit est inchangé
    assert "Buts des feuilles de P1 à P2 : 3–1, alors que le tableau affichait 2–1 à ce moment" in msg
    # côtés inconnus : même phrase
    assert "aucun but n'est marqué après P2" in _check(a_side=None)["message"]


def test_captures_en_attente_et_tableau_d_equipes():
    msg = _check(q=dict(Q, doc="tableau"), end=dict(END, uncaptured_parts=[3]))["message"]
    assert ("d'après le tableau d'équipes de P3, P4, aucun but n'est marqué après P2 : l'écart ne vient pas de P3, P4 (pas "
            "encore capturées)") in msg, msg
    assert "n'ont pas encore été vus" not in msg
    # arrêt en P3, feuille de P4 seule restante
    msg = _check(end=dict(END, period=3, later_periods=[4]))["message"]
    assert "d'après la feuille de P4, aucun but n'est marqué après P3 : l'écart ne vient pas de P4 (non filmée)" in msg, msg


def test_inchange_si_des_buts_suivent_ou_fichiers_incomplets():
    q = dict(Q)
    q[3] = {"A": 1, "B": 0}
    msg = _check(q=q, total=(4, 1))["message"]
    assert "les buts marqués ensuite n'ont pas été filmés" in msg and "aucun but n'est marqué après" not in msg, msg
    # feuilles de P1 à P3 seulement (P4 manquante) : rien ne dit qu'aucun but ne suit
    q = {k: v for k, v in Q.items() if k != 4}
    msg = _check(q=q)["message"]
    assert "les buts marqués ensuite n'ont pas été filmés" in msg, msg
    # sans fichiers de période : inchangé
    assert "les buts marqués ensuite n'ont pas été filmés" in _check(q=None)["message"]
