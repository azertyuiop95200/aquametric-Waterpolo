"""P3-1701 (sonde du passage 610) : feuille de totaux importée, vidéo arrêtée en Q3 7:00, tableau 3–1 contre une feuille 2–2 :
« Écart à vérifier : … des buts manquent ou sont attribués à la mauvaise équipe » sans dire que la vidéo s'arrête avant la fin
(P2-1615 ne le disait que pour un statut partiel / concordant). Désormais : ce que les buts marqués après l'arrêt peuvent
expliquer (une feuille au-dessus du tableau) et ce qu'ils n'expliquent pas (un tableau déjà au-dessus de la feuille)."""
from analytics.app_bridge import score_check

END = {"period": 3, "clock": 420.0, "second": 209.8, "later_periods": [4]}
OCR = {"left": 3, "right": 1, "second": 209.8}
STOP = "La vidéo s'arrête avant la fin du match (dernier chrono lu au tableau : Q3 7:00, à 209,8 s) : "


def test_cotes_connus_une_equipe_au_dessus_l_autre_en_dessous():
    c = score_check({"A": 2, "B": 2}, OCR, source="feuille", a_side="left", video_end=END,
                    sheet_period_goals={1: {"A": 1, "B": 0}, 2: {"A": 1, "B": 1}, 3: {"A": 0, "B": 1}, 4: {"A": 0, "B": 0}})
    assert c["status"] == "ecart" and c.get("video_end")
    assert (STOP + "des buts marqués ensuite, non filmés, peuvent expliquer l'écart de l'équipe à 1 au tableau et 2 sur la "
            "feuille, pas celui de l'équipe à 3 au tableau et 2 sur la feuille (un score ne redescend pas).") in c["message"]
    assert "Buts des feuilles de P1 à P3 : 2–2, alors que le tableau affichait déjà 3–1 à ce moment" in c["message"]


def test_tableau_seulement_au_dessus_rien_ajoute_et_cotes_inconnus():
    plain = score_check({"A": 2, "B": 1}, OCR, source="feuille", a_side="left")
    assert score_check({"A": 2, "B": 1}, OCR, source="feuille", a_side="left", video_end=END) == plain  # P2-1615 gardé
    c = score_check({"A": 2, "B": 2}, OCR, source="feuille", video_end=END)
    assert c["status"] == "ecart" and c["message"].endswith(
        STOP + "des buts marqués ensuite, non filmés, peuvent expliquer qu'une équipe ait plus de buts sur la feuille qu'au "
        "tableau, pas que l'autre en ait déjà plus au tableau que sur la feuille (quel que soit l'ordre des équipes ; un "
        "score ne redescend pas)."), c["message"]
    assert score_check({"A": 0, "B": 1}, OCR, source="feuille", video_end=END) == score_check({"A": 0, "B": 1}, OCR,
                                                                                               source="feuille")


def test_captures_du_lien_en_attente_et_inchange_sans_arret():
    c = score_check({"A": 2, "B": 2}, OCR, source="feuille", a_side="left", video_end=dict(END, uncaptured_parts=[3]))
    assert ("Les captures du lien s'arrêtent avant la fin du match (dernier chrono lu au tableau : Q3 7:00, à 209,8 s ; "
            "partie 3 du lien pas encore capturée) : des buts marqués ensuite, pas encore vus, peuvent expliquer") in c["message"]
    plain = score_check({"A": 2, "B": 2}, OCR, source="feuille", a_side="left")
    assert plain["message"].endswith("attribués à la mauvaise équipe dans la feuille de totaux."), plain["message"]
    coded = score_check({"A": 2, "B": 2}, OCR, a_side="left", video_end=END)  # codage : non concerné (P2-1484 / P2-1538)
    assert "ne redescend pas" not in coded["message"]
