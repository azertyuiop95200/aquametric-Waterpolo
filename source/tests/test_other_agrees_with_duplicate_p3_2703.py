"""P3-2703 (lacune 708) : contrôle par période — « (le tableau d'équipes de P1 en compte 2, comme le codage) » dit comme une
confirmation alors que ces 2 buts codés sont au même instant (doublon probable, P2-2672, dit juste après)."""
from analytics.box_score import period_goal_checks

NAMES = {"A": "Granville", "B": "Lille"}
EVENTS = [{"type": "tir", "issue": "but", "equipe": "A", "periode": 1, "chrono": 105.0, "joueur": "4"},
          {"type": "tir", "issue": "but", "equipe": "A", "periode": 1, "chrono": 105.0, "joueur": "7"},
          {"type": "tir", "issue": "but", "equipe": "B", "periode": 1, "chrono": 60.0, "joueur": "9"}]


def test_agreement_not_a_confirmation_with_duplicate():
    msg = period_goal_checks({1: {"A": 1, "B": 1}}, EVENTS, NAMES, other={1: {"A": 2, "B": 1}})[0]
    assert msg == ("P1 : Granville 1 but sur la feuille de P1, 2 codés (le tableau d'équipes de P1 en compte 2, comme le codage "
                   "— mais deux buts de la même équipe au même chrono sont très improbables : ce fichier est aussi à vérifier)"
                   " — dont 2 buts codés au même instant (P1 1:45) : doublon probable, qui explique cet écart (feuille de la "
                   "période comparée aux buts codés de cette période).")


def test_plain_agreement_without_duplicate():
    other_events = [dict(EVENTS[1], chrono=90.0), EVENTS[0], EVENTS[2]]
    msg = period_goal_checks({1: {"A": 1, "B": 1}}, other_events, NAMES, other={1: {"A": 2, "B": 1}})[0]
    assert "(le tableau d'équipes de P1 en compte 2, comme le codage)" in msg and "improbables" not in msg
