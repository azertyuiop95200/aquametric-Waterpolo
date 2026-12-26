"""P2-1478 : capture d'un lien YouTube + fichier de stats (sonde du passage 553) : bandeau 1–0 relu sûr, puis 1–1 relu
4 fois à 60–65 % ; codage 1–1. La page disait « 1–0 dans l'ordre du score codé (1–1), en dessous pour chaque équipe »
(faux : Granville est égale) et ne rapprochait jamais les lectures 1–1 moins sûres du score codé.
"""
from analytics.app_bridge import score_check

LATEST = {"left": 1, "right": 0, "second": 34.1, "left_team": "GRANVILLE", "right_team": "LILLE"}
LATER = [{"left": 1, "right": 1, "count": 4, "second": 59.8}]


def test_egal_pour_une_equipe_pas_en_dessous_pour_chacune():
    check = score_check({"A": 1, "B": 1}, LATEST, a_side="left")
    assert check["status"] == "partiel"
    assert "en dessous pour chaque équipe" not in check["message"]
    assert "égal pour une équipe, en dessous pour l'autre" in check["message"]
    both = score_check({"A": 2, "B": 1}, LATEST, a_side="left")
    assert "en dessous pour chaque équipe" in both["message"]


def test_lectures_moins_sures_egales_au_score_code_dites():
    check = score_check({"A": 1, "B": 1}, LATEST, a_side="left", later_uncertain=LATER)
    assert check["status"] == "partiel"  # jamais concordant : lecture moins sûre
    assert check.get("uncertain_match") is True
    assert "affichent 1–1 (4 fois, jusqu'à 59,8 s)" in check["message"]
    assert "correspond au score codé" in check["message"]
    feuille = score_check({"A": 1, "B": 1}, LATEST, source="feuille", a_side="left", later_uncertain=LATER)
    assert "correspond au total de la feuille importée" in feuille["message"]


def test_rien_si_aucune_lecture_ne_correspond_ou_cotes_inverses():
    plain = score_check({"A": 1, "B": 1}, LATEST, a_side="left")
    other = score_check({"A": 2, "B": 2}, LATEST, a_side="left", later_uncertain=LATER)
    assert "moins sûres" not in other["message"] and "uncertain_match" not in other
    once = score_check({"A": 1, "B": 1}, LATEST, a_side="left", later_uncertain=[dict(LATER[0], count=1)])
    assert once == plain
    # côtés prouvés : 2–1 lu (gauche = Granville) ne correspond pas à un codage Granville 1 – Lille 2
    swapped = score_check({"A": 1, "B": 2}, {"left": 1, "right": 0, "second": 10.0}, a_side="left",
                          later_uncertain=[{"left": 2, "right": 1, "count": 3, "second": 50.0}])
    assert "moins sûres" not in swapped["message"]
    # côtés non prouvés : paire non ordonnée
    unordered = score_check({"A": 1, "B": 2}, {"left": 1, "right": 0, "second": 10.0},
                            later_uncertain=[{"left": 2, "right": 1, "count": 3, "second": 50.0}])
    assert "affichent 2–1 (3 fois" in unordered["message"]
    # concordant / écart : inchangés
    same = score_check({"A": 1, "B": 0}, LATEST, a_side="left", later_uncertain=LATER)
    assert same["status"] == "concordant" and "moins sûres" not in same["message"]
