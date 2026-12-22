"""P1-1162 : issue rangée dans l'objet de l'action (JSON « shot: {outcome: Goal} », StatsBomb « shot: {outcome: {id: 97,
name: Goal}} », « pass: {outcome: Complete} ») et colonnes « Shot outcome » / « Pass outcome » : avant, colonne non lue et
l'action REJETÉE « issue manquante » (but perdu du score). Deux issues différentes sur la même ligne : toujours rejetée."""
import json

from analytics.app_bridge import merge_csv_files


def _json(**fields):
    item = {'period': 1, 'clock': '7:00', 'team': 'A', **fields}
    conflicts = []
    _, rows, errors, _ = merge_csv_files([('m.json', json.dumps({'events': [item]}).encode())], conflicts=conflicts)
    return [(r['type'], r['issue'], r['joueur'], r['joueur2']) for r in rows], errors, conflicts


def test_shot_outcome_scalar():
    rows, errors, _ = _json(type='Shot', player=5, shot={'outcome': 'Goal'})
    assert rows == [('tir', 'but', '5', '')] and not errors


def test_statsbomb_like_shot():
    rows, errors, conflicts = _json(type={'id': 16, 'name': 'Shot'}, player={'id': 9, 'name': 'Durand'},
                                    shot={'outcome': {'id': 97, 'name': 'Goal'}})
    assert rows == [('tir', 'but', 'Durand', '')] and not errors
    assert any('shot outcome id' in c for c in conflicts)   # identifiant listé, jamais lu


def test_pass_outcome_with_recipient():
    rows, errors, _ = _json(type='Pass', player=5, **{'pass': {'outcome': 'Complete', 'recipient': {'number': 4}}})
    assert rows == [('passe', 'reussie', '5', '4')] and not errors


def test_outcome_object_without_name_stays_unread():
    rows, errors, conflicts = _json(type='Shot', player=5, shot={'outcome': {'id': 97}})
    assert not rows and errors and any('shot outcome' in c for c in conflicts)


def test_csv_shot_and_pass_outcome_columns():
    csv = (b'Period,Clock,Team,Event,Player,Shot outcome,Pass outcome\n'
           b'1,7:00,A,Shot,5,Goal,\n1,6:50,A,Pass,5,,Complete\n1,6:40,A,Shot,5,Goal,Complete\n')
    _, rows, errors, _ = merge_csv_files([('m.csv', csv)])
    assert [(r['type'], r['issue']) for r in rows] == [('tir', 'but'), ('passe', 'reussie')]
    assert len(errors) == 1 and 'contradictoires' in errors[0]


def test_result_and_shot_outcome_disagree_rejected():
    csv = b'Period,Clock,Team,Event,Player,Result,Shot outcome\n1,7:00,A,Shot,5,Goal,Saved\n1,6:40,A,Shot,5,,Goal\n'
    _, rows, errors, _ = merge_csv_files([('m.csv', csv)])
    assert [(r['type'], r['issue']) for r in rows] == [('tir', 'but')] and len(errors) == 1
