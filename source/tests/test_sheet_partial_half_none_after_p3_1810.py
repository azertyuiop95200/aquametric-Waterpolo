"""P3-1810 (lacune du passage 620) : contrôle « partiel » feuille / tableau de score, vidéo (ou captures du lien) arrêtée en P1,
fichier de MI-TEMPS de MT2 sans aucun but : « les buts marqués ensuite n'ont pas été filmés » laissait croire que l'écart pouvait
venir de P3 / P4 ; d'après ce fichier, seuls des buts de la fin de P1 ou de P2 (MT1) le peuvent. Rien n'est corrigé ni affirmé."""
from analytics.app_bridge import score_check

OCR = {"left": 1, "right": 1, "second": 89.9}
MT = {"halves": True, "doc": "tableau", 1: {"A": 2, "B": 1}, 2: {"A": 0, "B": 0}}
END = {"period": 1, "clock": 0.0, "second": 89.9, "later_periods": [2, 3, 4]}


def _check(q=MT, end=END, total=(2, 1), a_side="left", ocr=OCR):
    return score_check({"A": total[0], "B": total[1]}, ocr, source="feuille", a_side=a_side, video_end=end,
                       sheet_period_goals=q)


def test_mt2_sans_but_arret_en_fin_de_p1():
    chk = _check()
    msg = chk["message"]
    assert chk["status"] == "partiel", chk
    assert ("la vidéo s'arrête avant la fin du match (dernier chrono lu au tableau : Q1 0:00, à 89,9 s) ; d'après le tableau "
            "d'équipes de MT2, aucun but n'est marqué après P2 : seuls des buts marqués en P2 (non filmée) peuvent expliquer "
            "l'écart, sinon le tableau d'équipes ou la lecture du tableau de score ; le total de la feuille n'est donc pas vérifié par "
            "le tableau.") in msg, msg
    assert "les buts marqués ensuite n'ont pas été filmés" not in msg
    # côtés inconnus : même phrase
    assert "aucun but n'est marqué après P2" in _check(a_side=None)["message"]


def test_arret_en_cours_de_p1_captures_en_attente_et_feuille():
    q = {k: v for k, v in MT.items() if k != "doc"}
    msg = _check(q=q, end=dict(END, clock=30.0, uncaptured_parts=[2]))["message"]
    assert ("d'après la feuille de MT2, aucun but n'est marqué après P2 : seuls des buts marqués à la fin de P1 ou en P2 (pas "
            "encore capturées) peuvent expliquer l'écart, sinon la feuille ou la lecture du tableau") in msg, msg


def test_inchange_si_mt2_a_des_buts_ou_tableau_deja_au_dessus():
    q = dict(MT)
    q[2] = {"A": 1, "B": 0}
    msg = _check(q=q, total=(3, 1))["message"]
    assert "les buts marqués ensuite n'ont pas été filmés" in msg and "aucun but n'est marqué après" not in msg, msg
    # arrêt en P3 : MT2 couvre ce qui suit, aucune information nouvelle
    msg = _check(end=dict(END, period=3))["message"]
    assert "seuls des buts marqués" not in msg, msg
    # tableau de score déjà au-dessus de MT1 pour une équipe : un but non filmé ne l'explique pas, phrase non utilisée
    msg = _check(ocr={"left": 1, "right": 2, "second": 89.9})["message"]
    assert "seuls des buts marqués" not in msg, msg
