"""P1-1414 : feuille de totaux buts / tirs / arrêts (sans « tirs cadrés ») : arrêts des gardiennes + buts adverses > tirs
adverses = impossible (chaque arrêt et chaque but est un tir). Avant : « aucune incohérence » et un % d'arrêts affiché sur
un dénominateur supérieur aux tirs adverses, sans un mot. Signalé « à vérifier », rien n'est corrigé."""
from analytics.app_bridge import team_aliases
from analytics.box_score import conceded_checks, key_points, parse_files

ALIASES = team_aliases("Lille", "Nice")
NAMES = {"A": "Lille", "B": "Nice"}


def _rows(text):
    rows, errors = parse_files([("f.csv", text)], aliases=ALIASES)
    assert not errors, errors
    return rows


IMPOSSIBLE = ("Équipe,Bonnet,Buts,Tirs,Arrêts\n"
              "Lille,1,0,0,9\nLille,4,3,5,\nLille,7,3,7,\n"
              "Nice,1,0,0,7\nNice,5,2,6,\nNice,8,2,5,\n")


def test_saves_plus_goals_above_opponent_shots_flagged():
    msgs = conceded_checks(_rows(IMPOSSIBLE), NAMES)
    # Lille : 9 arrêts + 4 buts de Nice = 13 > 11 tirs de Nice ; Nice : 7 + 6 = 13 > 12 tirs de Lille.
    assert any("Lille : 9 arrêts + 4 buts de Nice = 13 tirs subis" in m and "11 tirs de Nice" in m for m in msgs), msgs
    assert any("Nice : 7 arrêts + 6 buts de Lille = 13" in m and "12 tirs de Lille" in m for m in msgs), msgs
    points = " ".join(key_points(_rows(IMPOSSIBLE), NAMES))
    assert "% d&#x27;arrêts non fiable" in points or "% d'arrêts non fiable" in points


def test_consistent_sheet_not_flagged():
    ok = ("Équipe,Bonnet,Buts,Tirs,Arrêts\n"
          "Lille,1,0,0,5\nLille,4,3,8,\nLille,7,3,7,\n"
          "Nice,1,0,0,6\nNice,5,2,6,\nNice,8,2,5,\n")
    assert conceded_checks(_rows(ok), NAMES) == []
    assert "non fiable" not in " ".join(key_points(_rows(ok), NAMES))


def test_partial_opponent_shots_not_checked():
    # Une ligne de Nice sans tirs : total partiel, jamais comparé.
    partial = ("Équipe,Bonnet,Buts,Tirs,Arrêts\n"
               "Lille,1,0,0,9\nLille,4,3,5,\n"
               "Nice,1,0,0,7\nNice,5,2,,\nNice,8,2,5,\n")
    assert not any("Lille :" in m for m in conceded_checks(_rows(partial), NAMES))


def test_goals_against_column_used_when_given():
    text = ("Équipe,Bonnet,Buts,Tirs,Arrêts,Buts encaissés\n"
            "Lille,1,0,0,8,4\nLille,4,3,9,,\n"
            "Nice,1,0,0,3,3\nNice,5,4,10,,\n")
    msgs = conceded_checks(_rows(text), NAMES)
    assert any("Lille : 8 arrêts + 4 buts encaissés = 12 tirs subis" in m and "10 tirs de Nice" in m for m in msgs), msgs
    assert not any(m.startswith("Nice : 3 arrêts") for m in msgs)
