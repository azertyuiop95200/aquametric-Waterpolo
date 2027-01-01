"""P2-2672 (sonde 707 `sonde_deux_fichiers.py --doublon xml2 --chevauchement --chevauchement-variante joueur --feuilles juste
--tableaux ecart --duree 8:00`) : deux fichiers qui se recouvrent, le même but de Granville codé dans les deux (P1 1:45, joueuses
différentes). Feuille de P1 : « Granville 1 but sur la feuille de P1, 2 codés » sans rappeler le doublon probable (dit ailleurs
dans les contrôles de cohérence) qui explique exactement l'écart. Rien n'est retiré."""
from analytics.box_score import period_goal_checks

NAMES = {"A": "Granville", "B": "Lille"}
EVENTS = [{"type": "tir", "issue": "but", "equipe": "A", "periode": 1, "chrono": 105.0, "joueur": "4"},
          {"type": "tir", "issue": "but", "equipe": "A", "periode": 1, "chrono": 105.0, "joueur": "7"},
          {"type": "tir", "issue": "but", "equipe": "B", "periode": 1, "chrono": 60.0, "joueur": "9"}]


def test_duplicate_named_in_period_check():
    msg = period_goal_checks({1: {"A": 1, "B": 1}}, EVENTS, NAMES)[0]
    assert msg == ("P1 : Granville 1 but sur la feuille de P1, 2 codés — dont 2 buts codés au même instant (P1 1:45) : doublon "
                   "probable, qui explique cet écart (feuille de la période comparée aux buts codés de cette période).")


def test_partial_or_absent():
    msg = period_goal_checks({1: {"A": 0, "B": 1}}, EVENTS, NAMES)[0]
    assert "— dont 2 buts codés au même instant (P1 1:45) : doublon probable (feuille" in msg  # écart de 2 : n'explique pas tout
    other = [dict(EVENTS[1], chrono=90.0)] + [EVENTS[0], EVENTS[2]]
    assert "doublon" not in period_goal_checks({1: {"A": 1, "B": 1}}, other, NAMES)[0]
