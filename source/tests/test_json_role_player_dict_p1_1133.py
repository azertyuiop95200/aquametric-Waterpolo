"""P1-1133 : JSON dont les joueuses de l'action sont rangées par rôle dans un objet (« players: {shooter: 5, assist: 4} »).

Avant : colonnes « players shooter / players assist » non lues : but sans tireuse, passe décisive perdue. Jamais choisi :
deux clés du même rôle, clé qui n'est pas un rôle de joueuse, rôle déjà écrit dans l'action, clé qui ne range pas des
joueuses (« details: {shooter: 5} » lu comme avant)."""
import json

from analytics.app_bridge import merge_csv_files

GOAL = {'period': 1, 'clock': '3:00', 'team': 'A', 'type': 'shot', 'result': 'goal'}


def _read(*items):
    conflicts = []
    _, parsed, errors, _ = merge_csv_files([('m.json', json.dumps(list(items)).encode())], conflicts=conflicts)
    assert not errors
    return parsed, conflicts


def test_players_by_role_read():
    parsed, _ = _read({**GOAL, 'players': {'shooter': 5, 'assist': 4}},
                      {**GOAL, 'clock': '2:00', 'result': 'saved',
                       'participants': {'shooter': {'number': 9}, 'goalkeeper': {'number': 1}}})
    assert (parsed[0]['joueur'], parsed[0]['joueur2']) == ('5', '4')
    assert (parsed[1]['joueur'], parsed[1]['gardienne'], parsed[1]['issue']) == ('9', '1', 'arret')


def test_ambiguous_or_unrelated_never_chosen():
    parsed, conflicts = _read(
        {**GOAL, 'players': {'shooter': 5, 'scorer': 6}},
        {**GOAL, 'clock': '2:00', 'player': 7, 'players': {'shooter': 5, 'assist': 4}},
        {**GOAL, 'clock': '1:00', 'players': {'shooter': 5, 'team': 'B'}},
        {**GOAL, 'clock': '0:30', 'details': {'shooter': 5}},
    )
    assert [p['joueur'] for p in parsed] == ['', '7', '', '']
    assert all(p['joueur2'] == '' for p in parsed)
    assert any('players shooter' in c for c in conflicts) and any('details shooter' in c for c in conflicts)
