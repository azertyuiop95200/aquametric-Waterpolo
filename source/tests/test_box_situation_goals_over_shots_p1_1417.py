"""P1-1417 : feuille de totaux — buts > tirs DANS une situation (« Buts sup. 2 / Tirs sup. 1 », penalty, contre-attaque) :
ligne refusée avec le motif, comme buts > tirs au total. Avant : acceptée sans un mot (situation ≤ total seulement)."""
from analytics.app_bridge import team_aliases
from analytics.box_score import parse_files

ALIASES = team_aliases("Lille", "Nice")


def test_situation_goals_over_shots_rejected():
    text = ("Équipe,Bonnet,Buts,Tirs,Buts sup.,Tirs sup.,Buts penalty,Tirs penalty\n"
            "Lille,4,3,5,2,1,,\nLille,7,2,4,1,2,1,0\nLille,9,1,3,1,1,0,1\n")
    rows, errors = parse_files([("f.csv", text)], aliases=ALIASES)
    assert [r["joueur"] for r in rows] == ["9"]
    assert any("ligne 2" in e and "2 buts pour 1 tirs en supériorité" in e for e in errors), errors
    assert any("ligne 3" in e and "1 buts pour 0 tirs en penalty" in e for e in errors), errors


def test_situation_columns_from_two_files_checked_together():
    rows, errors = parse_files([("buts.csv", "Équipe,Bonnet,Buts,Tirs,Buts sup.\nLille,4,3,5,2\n"),
                                ("tirs.csv", "Équipe,Bonnet,Tirs sup.\nLille,4,1\n")], aliases=ALIASES)
    assert "tirs_sup" not in rows[0]
    assert any("supériorité" in e for e in errors), errors
