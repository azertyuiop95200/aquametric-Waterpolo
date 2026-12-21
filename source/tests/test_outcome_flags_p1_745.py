"""P1-745 : drapeaux booléens d'issue (« goal: true », « won: true », « success: false »…) en JSON et en colonnes CSV."""
import json

from analytics.app_bridge import merge_csv_files


def _json(*actions):
    base = {'period': 1, 'clock': '5:00', 'team': 'A', 'player': 7}
    return [('m.json', json.dumps([{**base, **a} for a in actions]).encode())]


def _csv(text):
    return [('m.csv', text.encode())]


def test_goal_flag_gives_the_goal_and_contradiction_rejects():
    _, parsed, errors, _ = merge_csv_files(_json({'type': 'shot', 'isGoal': True}, {'type': 'shot', 'scored': True}))
    assert not errors and [(e['type'], e['issue']) for e in parsed] == [('tir', 'but'), ('tir', 'but')]
    _, parsed, errors, _ = merge_csv_files(_json({'type': 'shot', 'result': 'goal', 'isGoal': False}))
    assert not parsed and 'contredite par « isGoal: false »' in errors[0]


def test_goal_false_never_invents_a_miss():
    _, parsed, errors, _ = merge_csv_files(_json({'type': 'shot', 'goal': False}))
    assert not parsed and 'issue du tir manquante' in errors[0]


def test_shot_marked_missed_but_written_goal_is_rejected():
    _, parsed, errors, _ = merge_csv_files(_json({'type': 'shot', 'result': 'goal', 'missed': True}))
    assert not parsed and 'contredite' in errors[0]


def test_turnover_won_is_never_counted_as_a_loss_of_the_row_team():
    _, parsed, errors, _ = merge_csv_files(_json({'type': 'turnover', 'won': True}))
    assert not parsed and 'récupéré par elle' in errors[0]
    _, parsed, errors, _ = merge_csv_files(_json({'type': 'turnover', 'lost': True}))
    assert not errors and [(e['type'], e['issue']) for e in parsed] == [('perte', '')]


def test_failed_interception_or_block_is_not_counted():
    _, parsed, errors, _ = merge_csv_files(_json({'type': 'interception', 'success': False},
                                                 {'type': 'block', 'failed': True}))
    assert not parsed and len(errors) == 2 and all('tentative ratée non comptée' in e for e in errors)
    _, parsed, errors, _ = merge_csv_files(_json({'type': 'interception', 'success': True}))
    assert not errors and parsed[0]['type'] == 'interception'


def test_pass_and_duel_flags_give_the_issue():
    _, parsed, errors, _ = merge_csv_files(_json({'type': 'pass', 'successful': True}, {'type': 'pass', 'successful': False},
                                                 {'type': 'duel', 'won': True}, {'type': 'duel', 'won': False}))
    assert not errors
    assert [(e['type'], e['issue']) for e in parsed] == [('passe', 'reussie'), ('passe', 'ratee'),
                                                       ('duel', 'gagne'), ('duel', 'perdu')]


def test_two_opposite_flags_reject():
    _, parsed, errors, _ = merge_csv_files(_json({'type': 'pass', 'successful': True, 'failed': True}))
    assert not parsed and "drapeaux d'issue contradictoires" in errors[0]


def test_csv_flag_columns_one_zero_are_read_and_contradictions_rejected():
    conflicts = []
    text = ('periode,chrono,equipe,joueur,type,issue,Successful\n1,5:00,A,7,Pass,,1\n1,4:00,A,7,Pass,réussie,0\n'
            '1,3:00,A,7,Duel,,oui\n')
    _, parsed, errors, _ = merge_csv_files(_csv(text), conflicts=conflicts)
    assert [(e['type'], e['issue']) for e in parsed] == [('passe', 'reussie'), ('duel', 'gagne')]
    assert len(errors) == 1 and 'contredite par « Successful: false »' in errors[0]
    assert not any('Successful' in c for c in conflicts)


def test_flag_on_a_type_that_does_not_read_it_stays_listed_unread():
    conflicts = []
    text = 'periode,chrono,equipe,joueur,type,issue,Goal\n1,5:00,A,7,Shot,,1\n1,3:00,A,7,Foul,,1\n'
    _, parsed, errors, _ = merge_csv_files(_csv(text), conflicts=conflicts)
    assert not errors and [(e['type'], e['issue']) for e in parsed] == [('tir', 'but'), ('faute', '')]
    assert any('« Goal »' in c for c in conflicts)


def test_non_boolean_column_named_like_a_flag_is_not_read():
    conflicts = []
    text = 'periode,chrono,equipe,joueur,type,issue,Won\n1,5:00,A,7,Pass,,3\n'
    _, parsed, errors, _ = merge_csv_files(_csv(text), conflicts=conflicts)
    assert not parsed and 'ratee ou reussie' in errors[0]
