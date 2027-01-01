"""P2-2290 (sonde 669 : `sonde_deux_fichiers.py --duree 8:00 --sans-chrono --dater --sup-trou --lille-goal-unfilmed
--code-lille 6:10 --feuilles mt-juste --tableaux mt-ecart`) : 2 buts du journal (Granville, Lille) rejetés à l'import (instant
non daté, au début de la partie 2) ; le contrôle avec le tableau de score disait « Écart à vérifier : le tableau affiche 3–1 …
score codé (2–0) … des buts des moments filmés manquent au codage ou y sont attribués à la mauvaise équipe », sans nommer ces
buts rejetés qui expliquent exactement l'écart."""
from analytics.app_bridge import rejected_goals_note

NAMES = {"A": "Granville", "B": "Lille"}
ECART = {"status": "ecart", "message": "Écart à vérifier : le tableau affiche 3–1 à 180 s."}


def test_rejected_goals_explain_exactly_the_gap():
    got = rejected_goals_note(ECART, {"A": 2, "B": 0}, {"left": 3, "right": 1, "second": 180}, "left",
                              {"A": 1, "B": 1}, NAMES)
    assert got["status"] == "ecart" and got["rejected_goals"]  # le score codé reste faux tant qu'ils ne sont pas recodés
    assert got["message"].startswith(ECART["message"])
    assert ("1 but de Granville et 1 but de Lille rejetés au dernier import, non comptés dans le score codé : ils peuvent "
            "expliquer exactement l'écart avec le tableau — les recoder (période, chrono) avant de conclure à un but "
            "oublié.") in got["message"]


def test_rejected_goal_explains_part_of_the_gap_with_sides_from_names():
    # bandeau « LILLE a - b GRANVILLE » : Granville (A) à droite ; tableau 1–3 → Granville 3, Lille 1 ; codé 1–0
    got = rejected_goals_note(ECART, {"A": 1, "B": 0}, {"left": 1, "right": 3}, "right", {"A": 1}, NAMES)
    assert ("1 but de Granville rejeté au dernier import, non compté dans le score codé : il peut expliquer tout ou partie "
            "de l'écart avec le tableau — le recoder") in got["message"]


def test_nothing_added_when_the_rejected_goal_cannot_explain_the_gap():
    # but rejeté de Lille, mais seul Granville est sous le tableau
    assert rejected_goals_note(ECART, {"A": 2, "B": 1}, {"left": 3, "right": 1}, "left", {"B": 1}, NAMES) is ECART
    assert rejected_goals_note(ECART, {"A": 2, "B": 0}, {"left": 3, "right": 1}, "left", {}, NAMES) is ECART
    # côtés non prouvés par les noms lus : rien n'est affirmé
    assert rejected_goals_note(ECART, {"A": 2, "B": 0}, {"left": 3, "right": 1}, None, {"A": 1, "B": 1}, NAMES) is ECART
    partiel = {"status": "partiel", "message": "x"}
    assert rejected_goals_note(partiel, {"A": 2, "B": 0}, {"left": 3, "right": 1}, "left", {"A": 1}, NAMES) is partiel


def test_exact_rejection_softens_the_missing_goals_claim_p2_2605():
    """P2-2605 (sonde 700) : « Le codage s'arrête avec la vidéo : des buts des moments filmés manquent au codage ou y sont
    attribués à la mauvaise équipe. 1 but de Lille rejeté … peut expliquer exactement l'écart » : la 1re phrase affirmait
    une autre cause ; elle dit seulement d'où vient l'écart quand le but rejeté l'explique exactement."""
    msg = ("Écart à vérifier : le tableau affiche 2–1 à 180 s ; périodes 3, 4 non filmées : elles n’expliquent pas cet "
           "écart. Le codage s'arrête avec la vidéo : des buts des moments filmés manquent au codage ou y sont attribués "
           "à la mauvaise équipe.")
    check = {"status": "ecart", "message": msg}
    got = rejected_goals_note(check, {"A": 2, "B": 0}, {"left": 2, "right": 1}, "left", {"B": 1}, NAMES)
    assert "Le codage s'arrête avec la vidéo : l'écart vient des moments filmés. 1 but de Lille rejeté" in got["message"]
    assert "manquent au codage" not in got["message"]
    part = rejected_goals_note(check, {"A": 1, "B": 0}, {"left": 2, "right": 1}, "left", {"B": 1}, NAMES)
    assert "des buts des moments filmés manquent au codage" in part["message"]  # écart plus grand : phrase gardée
