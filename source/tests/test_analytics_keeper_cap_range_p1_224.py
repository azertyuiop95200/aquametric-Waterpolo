"""P1-224 : bonnet de gardienne (colonne « gardienne ») hors 1–14 signalé comme les autres bonnets."""
from analytics.consistency import checks
from analytics.events import load_events

HEAD = "periode,chrono,equipe,joueur,type,issue,gardienne\n"
NAMES = {"A": "Lyon", "B": "Nice"}


def _issues(body):
    rows, errors = load_events(HEAD + body)
    assert not errors
    return checks(rows, names=NAMES)


def test_keeper_cap_out_of_range_is_reported_for_defending_team():
    issues = _issues("1,7:00,A,5,tir,arret,99\n1,6:00,A,5,tir,but,99\n")
    hit = [i for i in issues if "Bonnet #99" in i]
    assert hit == ["Bonnet #99 (Nice) utilisé 2 fois : les bonnets vont de 1 à 14."]


def test_valid_keeper_caps_not_reported():
    issues = _issues("1,7:00,A,5,tir,arret,1\n1,6:00,B,4,tir,but,13\n")
    assert not [i for i in issues if i.startswith("Bonnet #")]
