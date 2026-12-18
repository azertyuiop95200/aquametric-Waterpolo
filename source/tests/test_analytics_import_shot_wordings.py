"""Import : écritures « tir + issue / effectifs » d'exports anglophones (P2-186)."""
import json

from analytics.app_bridge import merge_csv_files


def _one(ty, issue='', situation=''):
    text = f"periode,chrono,equipe,joueur,type,issue,situation\n1,7:00,A,5,{ty},{issue},{situation}\n"
    _, parsed, errors, _ = merge_csv_files([("m.csv", text)])
    return [(r['type'], r['issue'], r['situation']) for r in parsed], errors


def test_shot_blocked_and_post_wordings_are_shots_of_the_line_team():
    cases = {'Shot blocked': ('tir', 'contre', 'jeu_place'), 'Shot post': ('tir', 'poteau', 'jeu_place'),
             'Shot hit post': ('tir', 'poteau', 'jeu_place'), 'Crossbar': ('tir', 'poteau', 'jeu_place'),
             'Tir bloqué': ('tir', 'contre', 'jeu_place')}
    for ty, want in cases.items():
        parsed, errors = _one(ty)
        assert not errors and parsed == [want], (ty, parsed, errors)


def test_blocked_shot_stays_the_defender_block():
    assert _one('Blocked shot') == ([('contre', '', 'jeu_place')], [])


def test_player_counts_written_after_the_type():
    assert _one('Goal 6x5')[0] == [('tir', 'but', 'superiorite')]
    assert _one('Goal 5v6')[0] == [('tir', 'but', 'inferiorite')]
    assert _one('But 6c5')[0] == [('tir', 'but', 'superiorite')]
    assert _one('Shot 6 on 5', 'saved')[0] == [('tir', 'arret', 'superiorite')]
    assert _one('Exclusion 6x5')[0] == [('exclusion', '', 'superiorite')]


def test_contradictory_counts_are_rejected_not_guessed():
    parsed, errors = _one('Goal 6x5', '', '5x6')
    assert not parsed and errors


def test_shot_on_target_needs_goal_or_save_issue():
    assert _one('Shot on target', 'saved')[0] == [('tir', 'arret', 'jeu_place')]
    assert _one('Tir cadré', 'but')[0] == [('tir', 'but', 'jeu_place')]
    for issue in ('', 'missed', 'blocked', 'post'):
        parsed, errors = _one('Shot on target', issue)
        assert not parsed and errors and 'but ou arrêt' in errors[0], (issue, errors)


def test_json_export_with_these_wordings():
    events = [{'team': 'A', 'player': 7, 'event': 'Shot blocked', 'period': 1, 'clock': '07:00'},
              {'team': 'A', 'player': 7, 'event': 'Goal 6x5', 'period': 1, 'clock': '06:00'},
              {'team': 'B', 'player': 3, 'event': 'Shot post', 'period': 2, 'clock': '05:00'}]
    _, parsed, errors, _ = merge_csv_files([('m.json', json.dumps(events).encode())])
    assert not errors
    assert [(r['equipe'], r['type'], r['issue'], r['situation']) for r in parsed] == [
        ('A', 'tir', 'contre', 'jeu_place'), ('A', 'tir', 'but', 'superiorite'), ('B', 'tir', 'poteau', 'jeu_place')]


def test_penalty_shot_with_outcome_in_type():  # P2-187
    assert _one('Penalty marqué')[0] == [('tir', 'but', 'penalty')]
    assert _one('Penalty saved')[0] == [('tir', 'arret', 'penalty')]
    assert _one('Missed penalty')[0] == [('tir', 'hors_cadre', 'penalty')]
    assert _one('Penalty post')[0] == [('tir', 'poteau', 'penalty')]
    parsed, errors = _one('Penalty saved', 'goal')
    assert not parsed and errors


def test_failed_penalty_needs_the_issue():  # P2-187
    assert _one('Penalty raté', 'saved')[0] == [('tir', 'arret', 'penalty')]
    for issue in ('', 'goal'):
        parsed, errors = _one('Penalty manqué', issue)
        assert not parsed and 'penalty raté' in errors[0], (issue, errors)


def test_other_unambiguous_wordings():  # P2-187
    assert _one('Fast break goal')[0] == [('tir', 'but', 'contre_attaque')]
    assert _one('Goal from centre')[0] == [('tir', 'but', 'centre')]
    assert _one('Shot over')[0] == [('tir', 'hors_cadre', 'jeu_place')]
    assert _one('Turnover 30s')[0] == [('perte', 'fin_30s', 'jeu_place')]  # P2-661
    assert _one('Steal won')[0] == [('interception', '', 'jeu_place')]


def _note(ty, issue, note=''):
    text = f"periode,chrono,equipe,joueur,type,issue,note\n1,7:00,A,5,{ty},{issue},{note}\n"
    _, parsed, errors, _ = merge_csv_files([("m.csv", text)])
    return [(r['type'], r['issue'], r['note']) for r in parsed], errors


def test_shot_technique_as_type_becomes_a_shot_with_technique_in_note():  # P2-188
    assert _note('Lob', 'goal') == ([('tir', 'but', 'lob')], [])
    assert _note('Backhand', 'saved') == ([('tir', 'arret', 'revers')], [])
    assert _note('Skip shot', 'missed') == ([('tir', 'hors_cadre', 'tir à rebond')], [])
    assert _note('Tir en revers', 'poteau', 'beau geste') == ([('tir', 'poteau', 'revers — beau geste')], [])


def test_shot_technique_without_shot_issue_is_rejected():  # P2-188
    for issue in ('', 'reussie'):
        parsed, errors = _note('Lob', issue)
        assert not parsed and errors and 'lob' in errors[0] and "préciser l'issue" in errors[0], (issue, errors)


def test_shot_technique_keeps_situation():  # P2-188
    assert _one('Backhand', 'goal', '6x5')[0] == [('tir', 'but', 'superiorite')]


def test_situation_shot_types_need_shot_issue():  # P2-189
    assert _one('Action shot', 'saved')[0] == [('tir', 'arret', 'jeu_place')]
    assert _one('Extra man shot', 'goal')[0] == [('tir', 'but', 'superiorite')]
    assert _one('Man down shot', 'goal')[0] == [('tir', 'but', 'inferiorite')]
    assert _one('5m shot', 'saved')[0] == [('tir', 'arret', 'penalty')]
    assert _one('Centre shot', 'post')[0] == [('tir', 'poteau', 'centre')]
    assert _one('Counter attack shot', 'missed')[0] == [('tir', 'hors_cadre', 'contre_attaque')]
    parsed, errors = _one('Centre shot')
    assert not parsed and "préciser l'issue" in errors[0]
    parsed, errors = _one('Man up shot', 'goal', '5x6')
    assert not parsed and 'contredit' in errors[0]


def test_us_major_minor_fouls():  # P2-189
    assert _one('Major foul')[0] == [('exclusion', '', 'jeu_place')]
    assert _one('Minor foul')[0] == [('faute', '', 'jeu_place')]


def test_more_club_and_export_wordings():  # P2-190
    assert _one('Shot', 'Goal!')[0] == [('tir', 'but', 'jeu_place')]
    assert _one('Shot', 'Saved.')[0] == [('tir', 'arret', 'jeu_place')]
    assert _one('Shot', 'wide left')[0] == [('tir', 'hors_cadre', 'jeu_place')]
    assert _one('Shot', 'Blocked by defender')[0] == [('tir', 'contre', 'jeu_place')]
    assert _one('Faute de penalty')[0] == [('penalty_concede', '', 'jeu_place')]
    assert _one('Perte de balle 30s')[0] == [('perte', 'fin_30s', 'jeu_place')]  # P2-661
    assert _one('Interception réussie')[0] == [('interception', '', 'jeu_place')]


def test_question_mark_still_rejected():  # P2-190
    parsed, errors = _one('Shot', 'Goal?')
    assert not parsed and errors


def test_ordinary_foul_drawn_is_foul_of_the_other_team():  # P2-190
    text = "periode,chrono,equipe,joueur,type,issue\n1,7:00,A,5,Foul drawn,\n"
    _, parsed, errors, _ = merge_csv_files([("m.csv", text)])
    assert not errors
    assert [(r['equipe'], r['joueur'], r['type'], r['joueur2']) for r in parsed] == [('B', '', 'faute', '5')]


def test_shot_technique_column_kept_in_note():  # P2-191
    events = [{'team': 'A', 'player': 7, 'event': 'Shot', 'outcome': 'Goal', 'shotType': 'Lob', 'period': 1,
               'clock': '07:00'},
              {'team': 'A', 'player': 7, 'event': 'Lob', 'outcome': 'Saved', 'shot_type': 'Lob', 'period': 1,
               'clock': '06:00'},
              {'team': 'B', 'player': 3, 'event': 'Exclusion', 'shot_type': 'Lob', 'period': 1, 'clock': '05:00'}]
    _, parsed, errors, _ = merge_csv_files([('m.json', json.dumps(events).encode())])
    assert not errors
    assert [(r['type'], r['issue'], r['note']) for r in parsed] == [
        ('tir', 'but', 'Lob'), ('tir', 'arret', 'lob'), ('exclusion', '', '')]
    text = "periode,chrono,equipe,joueur,type,issue,type de tir,note\n1,7:00,A,5,tir,but,Revers,joli\n"
    _, parsed, errors, _ = merge_csv_files([("m.csv", text)])
    assert not errors and parsed[0]['note'] == 'Revers — joli'
