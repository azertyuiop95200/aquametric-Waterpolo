"""P1-230 : objets JSON imbriqués portant le bonnet (« player: {cap: 7} », « player: [{number: 7}] »,
« goalkeeper: {cap: 1} ») ; avant, joueuse / gardienne perdues (et la liste d'objets même pas listée non lue)."""
import json

from analytics.app_bridge import merge_csv_files

BASE = {"period": 1, "clock": "5:00", "team": "A", "type": "shot", "result": "saved"}


def _read(extra):
    conflicts = []
    _, parsed, errors, _ = merge_csv_files([("m.json", json.dumps([{**BASE, **extra}]).encode())], conflicts=conflicts)
    assert errors == []
    return parsed[0], conflicts


def test_player_cap_sub_object_read():
    row, _ = _read({"player": {"cap": 7}})
    assert row["joueur"] == "7"


def test_one_object_list_read_like_the_object():
    row, _ = _read({"player": [{"number": 7}]})
    assert row["joueur"] == "7"


def test_several_objects_never_chosen_and_listed_unread():
    row, conflicts = _read({"player": [{"number": 7}, {"number": 3}]})
    assert row["joueur"] == ""
    assert any("player [2 objets]" in c for c in conflicts)


def test_goalkeeper_cap_read_and_preferred_over_name():
    row, _ = _read({"goalkeeper": {"name": "Dupont", "cap": 1}})
    assert row["gardienne"] == "1"
    row, _ = _read({"goalkeeper": "Dupont", "goalkeeper number": 13})
    assert row["gardienne"] == "13"
