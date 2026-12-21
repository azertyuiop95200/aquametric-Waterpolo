"""P1-233 : une liste de plusieurs valeurs dans une colonne SANS usage statistique (« location: [3, 4] ») faisait
rejeter l'action entière (un but perdu pour une coordonnée). Valeurs jointes, colonne listée non lue ; dans une
colonne lue (joueuse, issue, passeuse…) deux valeurs restent refusées (jamais choisi)."""
import json

import pytest

from analytics.app_bridge import merge_csv_files

BASE = {"period": 1, "clock": "5:00", "team": "A", "type": "shot", "result": "goal", "player": 7}


def _merge(extra):
    conflicts = []
    _, parsed, errors, _ = merge_csv_files([("m.json", json.dumps([{**BASE, **extra}]).encode())], conflicts=conflicts)
    return parsed, errors, conflicts


def test_coordinate_array_keeps_the_goal_and_is_listed_unread():
    parsed, errors, conflicts = _merge({"location": [3, 4]})
    assert errors == [] and [(r["type"], r["issue"]) for r in parsed] == [("tir", "but")]
    assert any("« location »" in c for c in conflicts)


@pytest.mark.parametrize("extra", [{"result": ["goal", "saved"]}, {"period": [1, 2]}])
def test_two_values_in_a_stat_column_still_rejected(extra):
    parsed, errors, _ = _merge(extra)
    assert parsed == [] and "plusieurs valeurs" in errors[0]


@pytest.mark.parametrize("extra,key", [({"player": [7, 3]}, "joueur"), ({"assist": [3, 4]}, "joueur2")])
def test_two_players_keep_the_goal_but_never_choose(extra, key):
    # P1-762 : avant, action rejetée (but perdu) ; maintenant gardée, la case n'est attribuée à personne (jamais tranché).
    parsed, errors, _ = _merge(extra)
    assert errors == [] and [(r["type"], r["issue"]) for r in parsed] == [("tir", "but")]
    assert parsed[0][key] == "" and "non attribuée" in parsed[0]["note"]
