"""P1-1150 : colonne PASSEUSE (« Passeur », « Assist », « Assisted by », « Assist # »…) sur une ligne « passe » : jamais lue
comme la receveuse (sens de la passe inventé) ; JSON « players: [{role: passer}, {role: receiver}] » : passeuse lue."""
import json

import pytest

from analytics.app_bridge import merge_csv_files


def _merge(header, pass_player, pass_value, extra_header='', extra_value=''):
    extra_h = f',{extra_header}' if extra_header else ''
    extra_v = f',{extra_value}' if extra_header else ''
    extra_shot = ',' if extra_header else ''
    csv = (f'Periode,Chrono,Equipe,Type,Issue,Joueur,{header}{extra_h}\n'
           f'1,7:00,A,passe,reussie,{pass_player},{pass_value}{extra_v}\n'
           f'1,6:50,A,tir,but,4,9{extra_shot}\n').encode()
    _, rows, errors, _ = merge_csv_files([('m.csv', csv)])
    return [(r['type'], r['joueur'], r['joueur2']) for r in rows], errors


HEADERS = ['Passeur', 'Passeuse', 'Assist', 'Assisted by', 'Assist #', 'Passe décisive']


@pytest.mark.parametrize('header', HEADERS)
def test_other_player_in_passer_column_is_never_the_receiver(header):
    # avant : [('passe', '5', '4'), …] = « 5 passe à 4 » alors que la colonne dit que 4 est la PASSEUSE
    rows, errors = _merge(header, '5', '4')
    assert rows == [('tir', '4', '9')]  # passe rejetée, tir (passe décisive de 9) inchangé
    assert len(errors) == 1 and 'qui a passé à qui' in errors[0] and 'ligne 2' in errors[0]


@pytest.mark.parametrize('header', HEADERS)
def test_same_player_in_passer_column_adds_no_receiver(header):
    rows, errors = _merge(header, '5', '#5')
    assert not errors
    assert rows == [('passe', '5', ''), ('tir', '4', '9')]  # avant : 5 « passe à elle-même »


@pytest.mark.parametrize('header', HEADERS)
def test_passer_column_alone_names_the_passer(header):
    rows, errors = _merge(header, '', '4')
    assert not errors
    assert rows == [('passe', '4', ''), ('tir', '4', '9')]  # avant : passe sans passeuse, reçue par 4


def test_passer_and_receiver_columns_side_by_side():
    # avant : « colonnes Passeur et Receveur contradictoires » (5 / 4) = passe rejetée
    rows, errors = _merge('Passeur', '5', '5', 'Receveur', '4')
    assert not errors
    assert rows == [('passe', '5', '4'), ('tir', '4', '9')]


@pytest.mark.parametrize('header', ['Joueur 2', 'Player2', 'joueur2', 'Receveuse', 'Pass to'])
def test_neutral_or_receiver_columns_unchanged(header):
    rows, errors = _merge(header, '5', '4')
    assert not errors
    assert rows[0] == ('passe', '5', '4')


@pytest.mark.parametrize('roles', [('passer', 'receiver'), ('passeuse', 'receveuse'), ('Passer', 'Receiver')])
def test_json_passer_role_next_to_receiver(roles):
    events = [{'period': 1, 'clock': '7:00', 'team': 'A', 'event': 'Pass', 'result': 'Complete',
               'players': [{'role': roles[0], 'number': 5}, {'role': roles[1], 'number': 4}]}]
    _, rows, errors, _ = merge_csv_files([('m.json', json.dumps({'events': events}).encode())])
    assert not errors
    assert [(r['type'], r['joueur'], r['joueur2']) for r in rows] == [('passe', '5', '4')]  # avant : ('passe', '', '4')


def test_json_assist_object_on_pass_is_not_the_receiver():
    events = [{'period': 1, 'clock': '7:00', 'team': 'A', 'event': 'Pass', 'result': 'Complete',
               'player': {'number': 5}, 'assist': {'number': 5}},
              {'period': 1, 'clock': '6:50', 'team': 'A', 'event': 'Shot', 'result': 'Goal',
               'player': {'number': 4}, 'assist': {'number': 5}}]
    _, rows, errors, _ = merge_csv_files([('m.json', json.dumps({'events': events}).encode())])
    assert not errors
    assert [(r['type'], r['joueur'], r['joueur2']) for r in rows] == [('passe', '5', ''), ('tir', '4', '5')]


@pytest.mark.parametrize('player, passer, kept', [('5 Durand', 'Durand', True), ('5 Durand', '#5', True),
                                                  ('Marie Durand', 'DURAND Marie', True), ('Durand', '5', False),
                                                  ('Durand', 'Martin', False), ('5', '6', False)])
def test_same_passer_written_by_cap_or_name(player, passer, kept):
    csv = f'Periode,Chrono,Equipe,Type,Issue,Joueur,Passeur\n1,7:00,A,passe,reussie,{player},{passer}\n'.encode()
    _, rows, errors, _ = merge_csv_files([('m.csv', csv)])
    # bonnet seul d'un côté, nom seul de l'autre : même joueuse ? jamais deviné, ligne rejetée avec la raison
    assert bool(rows) is kept and bool(errors) is not kept
    assert all(r['joueur2'] == '' for r in rows)
