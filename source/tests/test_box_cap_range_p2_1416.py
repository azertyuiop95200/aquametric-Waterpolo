"""P2-1416 : feuille de totaux — bonnet hors 1–14 (« 0 », « 21 », « 15 ») signalé « à vérifier », comme pour le codage ;
jamais corrigé ni retiré. Avant : accepté sans un mot."""
from analytics.app_bridge import team_aliases
from analytics.box_score import cap_checks, parse_files

NAMES = {"A": "Lille", "B": "Nice"}


def test_out_of_range_caps_flagged_rows_kept():
    rows, errors = parse_files([("f.csv", "Équipe,Bonnet,Buts\nLille,21,2\nLille,0,1\nLille,7,1\nNice,15,0\nNice,14,1\n")],
                               aliases=team_aliases("Lille", "Nice"))
    assert not errors and len(rows) == 5
    msgs = cap_checks(rows, NAMES)
    assert msgs[0].startswith("Lille : bonnets #0, #21 sur la feuille, hors 1–14 — à vérifier"), msgs
    assert msgs[1].startswith("Nice : bonnet #15") and "3e gardienne" in msgs[1]
    assert len(msgs) == 2


def test_valid_caps_and_names_not_flagged():
    rows, _ = parse_files([("f.csv", "Équipe,Bonnet,Nom,Buts\nLille,1,MARTIN Léa,0\nLille,14,PETIT Inès,2\nNice,13,ROUX Clara,0\n")],
                          aliases=team_aliases("Lille", "Nice"))
    assert cap_checks(rows, NAMES) == []
