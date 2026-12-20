"""P1-752 : drapeaux « shootout: true » (tir de la séance, hors score) et « ownGoal: true » (refusé, jamais deviné)."""
import json

from analytics.app_bridge import merge_csv_files


def _json(**action):
    raw = json.dumps([{'period': 1, 'clock': '5:00', 'team': 'A', 'player': 7, **action}]).encode()
    conflicts = []
    _, parsed, errors, _ = merge_csv_files([('m.json', raw)], conflicts=conflicts)
    return parsed, errors, conflicts


def test_shootout_flag_puts_the_goal_out_of_the_match_score():
    parsed, errors, conflicts = _json(type='shot', result='goal', penaltyShootout=True)
    assert not errors and not conflicts and parsed[0]['situation'] == 'tirs_au_but'


def test_shootout_wins_over_the_penalty_flag():
    parsed, errors, _ = _json(type='shot', result='goal', shootout=True, penalty=True)
    assert not errors and parsed[0]['situation'] == 'tirs_au_but'


def test_shootout_flag_contradicting_a_written_situation_rejects():
    parsed, errors, _ = _json(type='shot', result='goal', situation='even', shootout=True)
    assert not parsed and 'contredite' in errors[0]


def test_own_goal_flag_is_refused_like_the_own_goal_type():
    parsed, errors, _ = _json(type='shot', result='goal', ownGoal=True)
    assert not parsed and 'contre son camp' in errors[0]


def test_false_flags_change_nothing_and_are_not_listed_unread():
    parsed, errors, conflicts = _json(type='shot', result='goal', isOwnGoal=False, shootout=False)
    assert not errors and not conflicts and parsed[0]['situation'] == 'jeu_place'


def test_csv_own_goal_column():
    text = 'periode,chrono,equipe,joueur,type,issue,Own goal\n1,5:00,A,7,tir,but,1\n1,4:00,A,7,tir,but,0\n'
    _, parsed, errors, _ = merge_csv_files([('m.csv', text.encode())])
    assert len(parsed) == 1 and len(errors) == 1 and 'contre son camp' in errors[0]
