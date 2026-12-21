"""P1-762 : liste de DEUX joueuses dans une colonne joueuse / passeuse / gardienne d'un JSON : l'action est gardée
(score juste), la case n'est attribuée à personne. Avant : action entière rejetée (but perdu pour une passeuse)."""
import json

from analytics.app_bridge import merge_csv_files


def _json(items):
    conflicts = []
    _, parsed, errors, _ = merge_csv_files([('m.json', json.dumps(items).encode())], conflicts=conflicts)
    return parsed, errors, conflicts


def _goal(**extra):
    return {'period': 1, 'clock': '3:00', 'team': 'A', 'type': 'shot', 'result': 'goal', **extra}


def test_two_assists_keep_the_goal_without_a_passer():
    parsed, errors, _ = _json([_goal(player=7, assist=[8, 9])])
    assert not errors and len(parsed) == 1
    assert parsed[0]['joueur'] == '7' and parsed[0]['joueur2'] == ''
    assert 'passeuse non attribuée' in parsed[0]['note']


def test_two_scorers_or_keepers_keep_the_action_unattributed():
    parsed, errors, _ = _json([_goal(player=[7, 8]), _goal(player=5, result='saved', goalkeeper=['Martin', 'Leroy'])])
    assert not errors and len(parsed) == 2
    assert parsed[0]['joueur'] == '' and 'joueuse non attribuée' in parsed[0]['note']
    assert parsed[1]['gardienne'] == '' and 'gardienne non attribuée' in parsed[1]['note']


def test_three_players_or_non_player_lists_are_still_refused():
    _, errors, _ = _json([_goal(player=[7, 8, 9])])
    assert errors and 'plusieurs valeurs pour « player »' in errors[0]
    _, errors, _ = _json([_goal(player=7, period=[1, 2])])
    assert errors and 'plusieurs valeurs pour « period »' in errors[0]
