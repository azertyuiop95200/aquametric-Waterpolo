"""P2-436 : export JSON en Windows-1252 / 1250 (accents remplacés par « � » sans alerte avant) ou en UTF-16 avec BOM
(PowerShell « Out-File », Bloc-notes : fichier non reconnu comme JSON avant)."""
import json

import pytest

from analytics.app_bridge import merge_csv_files
from analytics.json_events import is_json_events

DOC = [{'period': 1, 'clock': '5:32', 'team': 'A', 'player': 7, 'name': 'Léa Hébert', 'type': 'shot', 'result': 'goal'},
       {'period': 1, 'clock': '4:10', 'team': 'B', 'player': 3, 'name': 'Chloé Müller', 'type': 'shot',
        'result': 'saved'}]
DOC_CE = [{'period': 2, 'clock': '3:00', 'team': 'A', 'player': 5, 'name': 'Đorđe Petrović', 'type': 'shot',
           'result': 'goal'}]


@pytest.mark.parametrize('doc, enc', [(DOC, 'cp1252'), (DOC, 'utf-16'), (DOC, 'utf-8'), (DOC, 'utf-8-sig'),
                                      (DOC_CE, 'cp1250'), (DOC_CE, 'utf-16')])
def test_json_names_kept(doc, enc):
    raw = json.dumps(doc, ensure_ascii=False).encode(enc)
    assert is_json_events(raw)
    csv, parsed, errors, _ = merge_csv_files([('match.json', raw)])
    assert not errors, errors
    assert len(parsed) == len(doc)
    assert '�' not in csv
    for item in doc:
        assert item['name'] in csv
