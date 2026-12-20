import json

from analytics.app_bridge import merge_csv_files
from analytics.json_events import is_json_events, json_to_csv


def _raw(doc):
    return json.dumps(doc).encode('utf-8')


def test_list_of_objects_is_read_like_a_csv_p2_140():
    raw = _raw([
        {'period': 1, 'clock': '5:32', 'team': 'A', 'player': 7, 'type': 'shot', 'result': 'goal'},
        {'period': 1, 'clock': '4:10', 'team': 'B', 'player': 3, 'type': 'shot', 'result': 'saved'},
    ])
    assert is_json_events(raw)
    _, parsed, errors, _ = merge_csv_files([('match.json', raw)])
    assert not errors, errors
    assert [(e['equipe'], e['issue']) for e in parsed] == [('A', 'but'), ('B', 'arret')]


def test_events_key_and_nested_team_name_are_read():
    raw = _raw({'match': {'home': 'A', 'away': 'B'}, 'events': [
        {'period': 2, 'clock': '1:00', 'team': {'name': 'A', 'id': 9}, 'player': 4, 'type': 'shot', 'result': 'goal'}]})
    _, parsed, errors, _ = merge_csv_files([('m.json', raw)])
    assert not errors and parsed[0]['equipe'] == 'A' and parsed[0]['periode'] == 2


def test_two_values_in_one_field_reject_the_action_never_choose():
    rejects = []
    text = json_to_csv(_raw([{'period': 1, 'clock': '5:00', 'team': 'A', 'player': [3, 5], 'type': 'shot',
                              'result': 'goal'},
                             {'period': 1, 'clock': '4:00', 'team': 'A', 'player': [6], 'type': 'shot',
                              'result': 'goal'}]), rejects)
    # P1-762 : deux joueuses -> « 3 / 5 » transmis tel quel (jamais 3 ni 5) ; l'import n'attribue pas la case (P1-758).
    assert rejects == []
    assert [line.split(',')[3] for line in text.splitlines()[1:]] == ['3 / 5', '6']
    rejects = []
    json_to_csv(_raw([{'period': 1, 'clock': '5:00', 'team': 'A', 'player': [3, 5, 8], 'type': 'shot',
                       'result': 'goal'}, {'period': 1, 'clock': '4:00', 'team': 'A', 'player': 6, 'type': 'shot',
                                           'result': 'goal'}]), rejects)
    assert len(rejects) == 1 and 'plusieurs valeurs pour « player »' in rejects[0]


def test_unreadable_or_ambiguous_json_is_explained():
    _, parsed, errors, _ = merge_csv_files([('a.json', b'{"events": [1, 2'), ('b.json', _raw({'x': [{'a': 1}], 'y': [{'b': 2}]})),
                                            ('c.json', _raw({'version': 3}))])
    assert not parsed and len(errors) == 3
    assert 'JSON illisible' in errors[0] and 'JSON ambigu' in errors[1] and "sans liste d'actions" in errors[2], errors


def test_csv_is_not_taken_for_json():
    assert not is_json_events(b'periode,chrono\n1,5:00\n') and not is_json_events(b'<xml/>')


def test_round_trip_of_the_app_own_json_export():
    # GET /api/matches/{id}/codage renvoie {"events": [lignes du CSV], "equipes": [...], ...} : réimportable tel quel.
    import csv
    import io
    text = ('periode,chrono,equipe,joueur,joueur2,type,issue,situation,video_s\n'
            '1,7:40,A,5,,tir,but,jeu_place,12.5\n'
            '1,6:02,B,3,,exclusion,,,\n'
            '2,3:15,B,9,4,tir,arret,superiorite,\n')
    rows = [dict(r) for r in csv.DictReader(io.StringIO(text))]
    raw = _raw({'events': rows, 'equipes': ['Lyon', 'Nice'], 'revision': 3, 'duree_periode': 8})
    _, from_json, err_json, _ = merge_csv_files([('export.json', raw)])
    _, from_csv, err_csv, _ = merge_csv_files([('export.csv', text.encode())])
    assert not err_json and not err_csv
    assert from_json == from_csv and len(from_json) == 3


def test_camel_case_keys_are_read_p2_141():
    raw = _raw([{'quarter': 1, 'gameClock': '5:00', 'teamName': 'A', 'capNumber': 7, 'eventType': 'shot',
                 'outcome': 'goal', 'videoTime': 61.5}])
    _, parsed, errors, _ = merge_csv_files([('m.json', raw)])
    assert not errors, errors
    assert (parsed[0]['equipe'], parsed[0]['joueur'], parsed[0]['type'], parsed[0]['video_s']) == ('A', '7', 'tir', 61.5)


def test_camel_split_only_when_it_gives_a_known_column():
    from analytics.app_bridge import _header_map
    assert _header_map(['myCustomField', 'eventType'])['myCustomField'] == 'mycustomfield'


def _shot(**extra):
    return {'period': 1, 'clock': '5:00', 'team': 'A', 'player': 7, 'type': 'shot', 'result': 'goal', **extra}


def test_boolean_situation_flags_are_read_p2_142():
    raw = _raw([_shot(powerPlay=True), _shot(clock='4:00', isCounterAttack=True), _shot(clock='3:00', powerPlay=False),
                _shot(clock='2:00', manDown=True)])
    conflicts = []
    _, parsed, errors, _ = merge_csv_files([('m.json', raw)], conflicts=conflicts)
    assert not errors, errors
    assert [e['situation'] for e in parsed] == ['superiorite', 'contre_attaque', 'jeu_place', 'inferiorite']
    assert not any('powerPlay' in c for c in conflicts), conflicts  # colonne lue, plus listée « ignorée »


def test_flag_fills_the_existing_situation_column_and_never_overrides_it():
    raw = _raw([_shot(phase='6v5'), _shot(clock='4:00', powerPlay=True), _shot(clock='3:00', phase='5m', powerPlay=True)])
    _, parsed, errors, _ = merge_csv_files([('m.json', raw)])
    assert not errors, errors
    assert [e['situation'] for e in parsed] == ['superiorite', 'superiorite', 'penalty']


def test_contradictory_flags_reject_the_action_never_choose():
    rejects = []
    text = json_to_csv(_raw([_shot(powerPlay=True, counterAttack=True), _shot(clock='4:00', phase='even', powerPlay=True),
                             _shot(clock='3:00')]), rejects)
    assert len(rejects) == 2, rejects
    assert 'drapeaux de situation contradictoires' in rejects[0] and 'contredite par « powerPlay: true »' in rejects[1]
    assert len(text.splitlines()) == 2


def test_penalty_flag_is_read_on_shots_only_p2_143():
    conflicts = []
    raw = _raw([_shot(penalty=True), _shot(clock='4:00', isPenalty=True, powerPlay=True),
                {'period': 1, 'clock': '3:00', 'team': 'B', 'player': 4, 'type': 'exclusion', 'penalty': True}])
    _, parsed, errors, _ = merge_csv_files([('m.json', raw)], conflicts=conflicts)
    assert not errors, errors
    assert [e['situation'] for e in parsed[:2]] == ['penalty', 'penalty']
    # Sur une exclusion : provoqué ou concédé ? Non lu, la colonne reste listée ignorée.
    assert parsed[2]['type'] == 'exclusion' and any('penalty' in c for c in conflicts), conflicts


def test_penalty_flag_contradicting_written_situation_rejects():
    rejects = []
    json_to_csv(_raw([_shot(phase='even', penalty=True), _shot(clock='4:00', phase='5m', penalty=True)]), rejects)
    assert len(rejects) == 1 and 'contredite par « penalty: true »' in rejects[0], rejects


def test_iso_8601_durations_are_read_p2_144():
    raw = _raw([_shot(clock='PT5M32S', videoTime='PT1H2M3.5S'), _shot(clock='PT45.5S'), _shot(clock='PT2H')])
    elapsed = _raw([{'period': 2, 'elapsed': 'PT2M', 'team': 'B', 'player': 3, 'type': 'shot', 'result': 'saved'}])
    _, parsed, errors, _ = merge_csv_files([('m.json', raw), ('q2.json', elapsed)], period_s=480)
    assert [e['chrono'] for e in parsed] == [332.0, 45.5, 360.0]
    assert parsed[0]['video_s'] == 3723.5
    assert len(errors) == 1 and 'PT2H' in errors[0], errors


def test_clock_or_elapsed_per_action_in_one_file():
    raw = _raw([_shot(clock='5:00'), {'period': 2, 'elapsed': '2:00', 'team': 'B', 'player': 3, 'type': 'shot',
                                       'result': 'saved'}, _shot(clock='4:00', elapsed='9:59')])
    _, parsed, errors, _ = merge_csv_files([('m.json', raw)], period_s=480)
    assert not errors, errors
    assert sorted((e['periode'], e['chrono']) for e in parsed) == [(1, 240.0), (1, 300.0), (2, 360.0)]  # chrono porté = gardé


def test_nested_situation_flags_are_read_p2_146():
    conflicts = []
    raw = _raw([_shot(context={'powerPlay': True, 'id': 4}), _shot(clock='4:00', flags={'isCounterAttack': True}),
                _shot(clock='3:00', context={'powerPlay': False})])
    _, parsed, errors, _ = merge_csv_files([('m.json', raw)], conflicts=conflicts)
    assert not errors, errors
    assert [e['situation'] for e in parsed] == ['superiorite', 'contre_attaque', 'jeu_place']
    assert not any('powerPlay' in c or 'CounterAttack' in c for c in conflicts), conflicts


def test_nested_flags_contradictions_reject_never_choose_p2_146():
    rejects = []
    text = json_to_csv(_raw([_shot(context={'powerPlay': True, 'counterAttack': True}),
                             _shot(clock='4:00', phase='even', context={'manUp': True}), _shot(clock='3:00')]), rejects)
    assert len(rejects) == 2, rejects
    assert 'contradictoires' in rejects[0] and 'contredite par « manUp: true »' in rejects[1]
    assert len(text.splitlines()) == 2


def _tag_import(*actions):
    import json as _json
    from analytics.app_bridge import merge_csv_files
    base = {'chrono': '05:00', 'period': 1, 'team': 'A', 'player': 7}
    doc = [dict(base, chrono=f'0{6 - i}:00', **a) for i, a in enumerate(actions)]
    text, _rows, errors, _dup = merge_csv_files([('tags.json', _json.dumps(doc).encode())])[:4]
    return [line.split(',') for line in text.strip().splitlines()[1:]], errors


def test_tag_list_is_split_into_type_issue_and_situation():
    """P2-147 : « tags: [Shot, Goal, 6v5] » -> tir, but, supériorité (une seule répartition possible)."""
    rows, errors = _tag_import({'tags': ['Shot', 'Goal', '6v5']}, {'tags': ['Exclusion', 'Drawn']},
                               {'tags': ['Goal', 'Man Up']})
    assert errors == []
    assert rows[0][4:7] == ['tir', 'but', 'superiorite']
    assert rows[1][4] == 'exclusion' and rows[1][2] == 'B' and rows[1][9] == '7'   # exclusion provoquée par la 7
    assert rows[2][4:7] == ['tir', 'but', 'superiorite']                          # type obligatoire : Goal = tir réussi


def test_tag_list_never_guessed():
    """Étiquette inconnue, deux étiquettes pour une colonne, colonne déjà écrite : action rejetée et listée."""
    rows, errors = _tag_import({'tags': ['Shot', 'Banana']}, {'tags': ['Shot', 'Pass']},
                               {'type': 'Pass', 'tags': ['Shot', '6v5']}, {'tags': ['6v5', 'Man Down']},
                               {'type': 'Shot', 'result': 'Goal'})
    assert len(rows) == 1 and rows[0][4:6] == ['tir', 'but']                     # seule l'action sans étiquettes
    assert len(errors) == 4 and all('plusieurs valeurs pour « tags »' in e for e in errors)
    assert 'étiquette inconnue « Banana »' in errors[0]
    assert 'plus d\'une étiquette pour la même colonne' in errors[1]


def test_other_multi_value_lists_still_rejected():
    rows, errors = _tag_import({'player': [7, 9, 4], 'type': 'Shot', 'result': 'Goal'}, {'type': 'Shot', 'result': 'Goal'})
    assert len(rows) == 1 and 'plusieurs valeurs pour « player »' in errors[0]
    # P1-762 : deux joueuses : action gardée, joueuse non attribuée (jamais 7 ni 9).
    rows, errors = _tag_import({'player': [7, 9], 'type': 'Shot', 'result': 'Goal'}, {'type': 'Shot', 'result': 'Goal'})
    assert len(rows) == 2 and not errors and '7' not in rows[0][3] and '9' not in rows[0][3]


def test_goal_with_contradictory_issue_explained():
    """P2-148 : « [Goal, Saved] » / « Goal + Banana » : message clair au lieu de « type inconnu 'but' », jamais tranché."""
    rows, errors = _tag_import({'tags': ['Goal', 'Saved']}, {'type': 'Goal', 'result': 'Banana'},
                               {'type': 'Goal', 'result': 'Penalty'})
    assert len(rows) == 1 and rows[0][4:7] == ['tir', 'but', 'penalty']
    assert len(errors) == 2 and not any("type inconnu" in e for e in errors)
    assert "issue de tir « arret » contradictoire" in errors[0]
    assert "issue « banana » inconnue" in errors[1]


def test_tags_reuse_existing_result_column():
    """P1-186 : étiquettes rangées dans la colonne « result » déjà présente, jamais dans une 2ᵉ colonne « issue »
    qui ferait ignorer « result: Saved » des autres actions (tir arrêté compté comme but)."""
    rows, errors = _tag_import({'tags': ['Shot', 'Goal']}, {'type': 'Shot', 'result': 'Saved'})
    assert errors == []
    assert [r[4:6] for r in rows] == [['tir', 'but'], ['tir', 'arret']]


def test_objects_with_different_key_names_are_aligned():
    """P2-149 : « type / result » dans un objet, « action / outcome / quarter » dans un autre : chaque objet est lu
    avec ses propres clés (avant : « type inconnu '' » pour le second)."""
    b = {'chrono': '05:00', 'team': 'A', 'player': 7}
    doc = [dict(b, period=1, type='Shot', result='Goal'),
           dict(b, chrono='04:00', quarter=2, action='Shot', outcome='Saved')]
    text, _rows, errors = merge_csv_files([('mix.json', json.dumps(doc).encode())])[:3]
    rows = [line.split(',') for line in text.strip().splitlines()[1:]]
    assert errors == []
    assert [r[0] for r in rows] == ['1', '2'] and [r[4:6] for r in rows] == [['tir', 'but'], ['tir', 'arret']]


def test_csv_second_issue_column_fills_and_contradictions_rejected():
    """P2-150 : « issue » ET « result » dans le même CSV : la 2ᵉ colonne complète les cases vides, une contradiction
    rejette la ligne (avant : « result » listée non lue, tir sans issue rejeté, contradiction jamais vue)."""
    text, _rows, errors = merge_csv_files([('x.csv', b'periode,chrono,equipe,joueur,type,issue,result\n'
                                                     b'1,5:00,A,7,tir,but,\n1,4:00,A,7,tir,,Saved\n'
                                                     b'1,3:00,A,7,tir,but,arret\n1,2:00,A,7,tir,but,Goal\n')])[:3]
    rows = [line.split(',') for line in text.strip().splitlines()[1:]]
    assert [r[5] for r in rows] == ['but', 'arret', 'but']
    assert len(errors) == 1 and 'ligne 4' in errors[0] and 'contradictoires' in errors[0]
