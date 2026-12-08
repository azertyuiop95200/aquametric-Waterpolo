"""P1-234 : drapeau de situation écrit 1 / 0 ou « true » / « oui » (pas un booléen JSON) : avant, listé non lu et le
but de supériorité compté en jeu placé. Lu seulement si toute la colonne est faite de drapeaux (« counter: 0, 1, 2 »,
numéro d'action, n'est jamais une contre-attaque)."""
import json

import pytest

from analytics.app_bridge import merge_csv_files


def _situations(events):
    _, parsed, errors, _ = merge_csv_files([("m.json", json.dumps(events).encode())])
    return [r["situation"] for r in parsed], errors


def _ev(i=0, **extra):
    return {"period": 1, "clock": f"{5 - i}:00", "team": "A", "type": "shot", "result": "goal", "player": 7, **extra}


@pytest.mark.parametrize("value", [1, "1", "true", "yes", "oui"])
def test_truthy_flag_values_read(value):
    assert _situations([_ev(powerPlay=value)]) == (["superiorite"], [])


def test_false_values_and_nested_flags():
    assert _situations([_ev(powerPlay=0), _ev(1, powerPlay="false")]) == (["jeu_place", "jeu_place"], [])
    assert _situations([_ev(context={"manDown": "oui"})]) == (["inferiorite"], [])


def test_counter_column_is_not_a_flag():
    sits, errors = _situations([_ev(i, counter=i) for i in range(3)])
    assert errors == [] and sits == ["jeu_place"] * 3


def test_contradiction_with_written_situation_still_rejected():
    sits, errors = _situations([_ev(situation="even", powerPlay="1")])
    assert sits == [] and "contredite" in errors[0]
