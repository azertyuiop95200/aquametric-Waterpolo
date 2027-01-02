"""P3-2821 (suite de P3-2820) : tableau d'équipes d'une période DÉCLARÉE (« Q1.csv ») au-dessous des buts codés de cette période,
dont deux buts de la même équipe au même instant : le doublon probable est rappelé dans l'avis d'import (seulement dans la période)."""
from analytics.app_bridge import team_sheet_conflicts


def _goal(team, period, chrono):
    return {"_tir": True, "_but": True, "_equipe": team, "periode": str(period), "chrono": chrono}


def test_doublon_de_la_periode_declaree():
    kept = [_goal("A", 1, "6:15"), _goal("A", 1, "6:15"), _goal("B", 1, "3:00")]
    out = team_sheet_conflicts([("Q1.csv", {"A": 1, "B": 1})], kept, {"Q1.csv": 1})
    assert len(out) == 1 and "déclaré P1" in out[0], out
    assert out[0].endswith("; parmi les buts codés, 2 buts de l'équipe A au même instant (P1 6:15) : doublon probable, "
                           "qui explique cet écart — à vérifier"), out


def test_doublon_d_une_autre_periode_ignore():
    kept = [_goal("A", 1, "5:00"), _goal("A", 2, "6:15"), _goal("A", 2, "6:15"), _goal("B", 1, "3:00")]
    out = team_sheet_conflicts([("Q1.csv", {"A": 2, "B": 1})], kept, {"Q1.csv": 1})
    assert len(out) == 1 and "doublon" not in out[0], out
