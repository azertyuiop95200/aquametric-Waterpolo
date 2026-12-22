"""P2-757 : bonnet de la passeuse dans un objet JSON (« assist: {number: 8} ») ; objet de 2e niveau listé non lu."""
import json

from analytics.app_bridge import merge_csv_files


def _read(**extra):
    raw = json.dumps([{'period': 1, 'clock': '5:00', 'team': 'A', 'player': 7, 'type': 'shot', 'result': 'goal',
                       **extra}]).encode()
    conflicts = []
    _, parsed, errors, _ = merge_csv_files([('m.json', raw)], conflicts=conflicts)
    return parsed, errors, conflicts


def test_assist_number_object_is_the_passer():
    parsed, errors, conflicts = _read(assist={'number': 8})
    assert not errors and parsed[0]['joueur2'] == '8' and not conflicts


def test_assist_name_and_number_keeps_cap_and_name():
    parsed, errors, conflicts = _read(assist={'name': 'Durand', 'number': 8})
    assert not errors and parsed[0]['joueur2'] == '8' and parsed[0]['nom_joueur2'] == 'Durand'
    assert not any('assist' in c for c in conflicts)


def test_csv_assist_cap_column_wins_over_name_column():
    raw = ('periode,chrono,equipe,joueur,type,issue,assist,assist number\n'
           '1,5:00,A,7,tir,but,Durand,8\n').encode()
    _, parsed, errors, _ = merge_csv_files([('m.csv', raw)], conflicts=[])
    assert not errors and parsed[0]['joueur2'] == '8' and parsed[0]['nom_joueur2'] == 'Durand'


def test_second_level_object_is_listed_never_silently_lost():
    # P1-1152 : « assist: {player: {number: 8}} » est maintenant LU (passeuse 8) ; un objet plus profond reste listé non lu.
    parsed, errors, conflicts = _read(assist={'player': {'number': 8}})
    assert parsed[0]['joueur2'] == '8' and not any('assist' in c for c in conflicts)
    parsed, errors, conflicts = _read(assist={'player': {'cap': {'number': 8}}})
    assert parsed[0]['joueur2'] == '' and any('assist player [objet]' in c for c in conflicts)
