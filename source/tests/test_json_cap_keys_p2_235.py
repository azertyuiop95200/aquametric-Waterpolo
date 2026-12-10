"""P2-235 : export JSON dont le bonnet est nommé autrement selon l'objet (« player: {number: 7} » ici, « cap: 5 »
ailleurs ; « goalie_cap » / « goalkeeper_number ») : avant, la 2e clé était « colonne non lue » et la tireuse / la
gardienne de ces actions perdue. Une clé de NOM n'est jamais versée dans la colonne bonnet."""
import json
import os

from analytics.app_bridge import merge_csv_files
from analytics.events import load_events

os.environ.setdefault("DATABASE_URL", "sqlite:///./test_aquametric.db")


def _events(items):
    merged, _, errors, _ = merge_csv_files([("m.json", json.dumps({"events": items}))], conflicts=[])
    assert not errors, errors
    return load_events(merged)[0]


def test_player_cap_under_two_keys():
    events = _events([
        {"period": 1, "clock": "7:00", "team": "A", "player": {"number": 7}, "type": "shot", "result": "goal"},
        {"period": 1, "clock": "6:00", "team": "A", "cap": 5, "type": "shot", "result": "goal"},
    ])
    assert [e["joueur"] for e in events] == ["7", "5"]


def test_goalkeeper_cap_under_two_keys_and_name_kept_apart():
    events = _events([
        {"period": 1, "clock": "5:00", "team": "B", "player_number": 3, "type": "shot", "result": "saved",
         "goalie_cap": 2},
        {"period": 1, "clock": "4:00", "team": "B", "cap": 4, "name": "Zoe", "type": "shot", "result": "saved",
         "goalkeeper_number": 2},
    ])
    assert [(e["joueur"], e["gardienne"], e["nom"]) for e in events] == [("3", "2", ""), ("4", "2", "Zoe")]
