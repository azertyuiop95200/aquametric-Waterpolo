"""P1-904 : journal avec une colonne par équipe (feuille de marque « Blancs ; Bleus », tableau « Nous ; Adversaire »)."""
import pytest

from analytics.app_bridge import _action_and_cap, _two_team_columns, merge_csv_files, team_aliases


def _read(text, venue=''):
    out = merge_csv_files([('x.csv', text.encode())], aliases=team_aliases('Granville', 'Cherbourg', venue))
    return [(r['equipe'], r['joueur'], r['type'], r['issue'] or '', r['situation'] or '') for r in out[1]], ' '.join(out[2])


WANT = [('A', '5', 'tir', 'but', 'superiorite'), ('B', '3', 'exclusion', '', ''), ('A', '', 'temps_mort', '', '')]


@pytest.mark.parametrize('left, right', [('Granville', 'Cherbourg'), ('Nous', 'Adversaire'), ('Équipe A', 'Équipe B'),
                                         ('N° Granville', 'N° Cherbourg')])
def test_official_layout_cap_under_its_team(left, right):
    text = (f'Quart;Chrono;{left};{right};Action;Situation;Score\n1;7:30;5;;But;Zone +;1-0\n1;7:00;;3;Exclusion;;1-0\n'
            '1;6:30;x;;Temps mort;;1-0\n')
    rows, errors = _read(text)
    assert [(a, b, c, d, e if c == 'tir' else '') for a, b, c, d, e in rows] == WANT, errors


def test_white_and_dark_caps_need_our_colour():
    text = 'Période;Temps restant;Bonnets blancs;Bonnets bleus;Action\n1;7:30;5;;But\n1;7:00;;3;Exclusion\n'
    rows, errors = _read(text)
    assert not rows and 'champ « Notre équipe »' in errors
    assert [r[:2] for r in _read(text, 'blanc')[0]] == [('A', '5'), ('B', '3')]
    assert [r[:2] for r in _read(text, 'fonce')[0]] == [('B', '5'), ('A', '3')]


def test_action_and_cap_in_the_team_column():
    text = ('Stage ligue\nQuart;Chrono;Nous;Adversaire\n1;7:30;But 6c5 n°5;\n1;7:00;;Exclusion 3\n1;6:00;Temps mort;-\n'
            '2;5:00;Perte 7;Interception (4)\n')
    rows, errors = _read(text)
    assert not errors
    assert sorted((a, b, c) for a, b, c, _d, _e in rows) == [
        ('A', '', 'temps_mort'), ('A', '5', 'tir'), ('A', '7', 'perte'), ('B', '3', 'exclusion'), ('B', '4', 'interception')]


def test_two_caps_for_one_action_is_refused():
    rows, errors = _read('Quart;Chrono;Nous;Adversaire;Action\n1;7:30;5;;But\n1;7:00;5;3;But\n')
    assert len(rows) == 1 and 'ligne 3' in errors and 'une seule action' in errors


@pytest.mark.parametrize('text', [
    'Quart;Chrono;Action;Joueuse;Granville;Cherbourg\n1;7:30;But;Ana;1;0\n',  # score courant, joueuse à part
    'Quart;Chrono;Action;Granville;Cherbourg\n1;7:30;But;1;0\n1;7:00;But;1;1\n',  # score courant sans joueuse
    'Quart;Chrono;Granville;Cherbourg\n1;7:30;1;0\n',  # score seul
    'Quart;Chrono;Équipe;Adversaire;Action\n1;7:30;A;Cherbourg;But\n',
    'periode,chrono,equipe,joueur,type\n1,7:00,A,5,but\n', 'Granville;Cherbourg\n3;2\n', ''])
def test_other_layouts_are_untouched(text):
    assert _two_team_columns(text, team_aliases('Granville', 'Cherbourg')) == text


@pytest.mark.parametrize('cell, want', [
    ('But 5', ('But', '5')), ('5 - But', ('But', '5')), ('But 6c5 7', ('But 6c5', '7')), ('But 6 contre 5', ('But 6 contre 5', '')),
    ('6 contre 5', ('6 contre 5', '')), ('Exclusion 20', ('Exclusion 20', '')), ('5m but', ('5m but', '')),
    ('But 6c5', ('But 6c5', '')), ('Penalty 5m 7', ('Penalty 5m', '7'))])
def test_cell_split(cell, want):
    assert _action_and_cap(cell) == want
