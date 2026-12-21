"""P0-910 à P1-913 : journaux tenus dans un tableur (lignes « Quart 1 », cases fusionnées, une colonne par action, passeuse dans la case)."""
import io

import pytest

from analytics import box_score
from analytics.app_bridge import merge_csv_files, team_aliases
from analytics.xlsx_import import xlsx_sheets

ALIASES = team_aliases('Granville', 'Cherbourg')
HEAD = 'Quart;Chrono;Équipe;Bonnet;Action\n'


def _read(raw, name='f.csv'):
    out = merge_csv_files([(name, raw.encode() if isinstance(raw, str) else raw)], aliases=ALIASES)
    return [(r['periode'], r['equipe'], r['joueur'], r['type'], r['issue'] or '') for r in out[1]], out[2], out[1]


GOAL, FOUL = ('tir', 'but'), ('exclusion', '')


# --- P0-910
@pytest.mark.parametrize('again', [True, False])
@pytest.mark.parametrize('titles', [('Quart 1', 'Quart 2'), ('Q1', 'Q2'), ('1er quart-temps', '2e quart-temps :')])
def test_period_lines_between_the_actions(titles, again):
    head = 'Chrono;Équipe;Bonnet;Action\n'
    text = head * (not again) + f'{titles[0]}\n{head * again}7:30;Granville;5;But\n{titles[1]}\n{head * again}7:00;Cherbourg;4;Exclusion\n'
    rows, errors, _ = _read(text)
    assert not errors and rows == [(1, 'A', '5', *GOAL), (2, 'B', '4', *FOUL)]


def test_action_before_the_first_period_line_stays_refused():
    rows, errors, _ = _read('Chrono;Équipe;Bonnet;Action\n7:30;Granville;5;But\nQuart 2\n7:00;Cherbourg;4;But\n')
    assert not rows and 'periode' in errors[0]


def test_error_lines_are_those_of_the_file():
    errors = _read('Chrono;Équipe;Bonnet;Action\nQuart 1\n7:30;Granville;5;But\nQuart 2\n7:00;Cherbourg;4;Zzz\n')[1]
    assert len(errors) == 1 and 'ligne 5' in errors[0]


# --- P0-911
def test_period_written_once_per_period():
    rows, errors, _ = _read(HEAD + '1;7:30;Granville;5;But\n;7:00;Cherbourg;4;But\n2;7:30;Granville;5;But\n;7:00;Cherbourg;4;But\n')
    assert not errors and [r[0] for r in rows] == [1, 1, 2, 2]


@pytest.mark.parametrize('body', [
    '1;7:30;Granville;5;But\n1;7:00;Granville;5;But\n;6:30;Granville;5;But\n2;7:30;Granville;5;But\n',  # case oubliée
    '1;7:30;Granville;5;But\n;5:00;Granville;5;But\n;7:30;Granville;5;But\n3;7:00;Granville;5;But\n'])  # le chrono repart
def test_forgotten_period_is_never_guessed(body):
    assert any('periode manquante' in e for e in _read(HEAD + body)[1])


def _book(rows, merges):
    openpyxl = pytest.importorskip('openpyxl')
    wb = openpyxl.Workbook()
    for r in rows:
        wb.active.append(r)
    for m in merges:
        wb.active.merge_cells(m)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _raw_xlsx(rows, merges):
    """Classeur minimal sans dépendance : fusions ajoutées à la feuille écrite par l'aide des tests."""
    import zipfile
    from tests.test_workbook_team_sheet_with_actions_p2_799 import _xlsx
    src, out = zipfile.ZipFile(io.BytesIO(_xlsx([('Feuil1', rows)]))), io.BytesIO()
    with zipfile.ZipFile(out, 'w') as z:
        for n in src.namelist():
            data = src.read(n)
            if n.endswith('sheet1.xml'):
                data = data.replace(b'</sheetData>', b'</sheetData><mergeCells>' + b''.join(
                    b'<mergeCell ref="%s"/>' % m.encode() for m in merges) + b'</mergeCells>')
                assert b'mergeCells' in data
            z.writestr(n, data)
    return out.getvalue()


@pytest.mark.parametrize('make', [_book, _raw_xlsx])
def test_merged_cells_of_a_workbook(make):
    rows = [['Quart', 'Chrono', 'Équipe', 'Bonnet', 'Action'], [1, '7:30', 'Granville', 5, 'But'], ['', '7:00', '', 7, 'But'],
            ['', '6:30', 'Cherbourg', 4, 'Exclusion'], [2, '7:10', 'Granville', 5, 'But']]
    got, errors, _ = _read(make([[c if c != '' else None for c in r] if make is _book else r for r in rows], ['A2:A4', 'C2:C3']), 'm.xlsx')
    assert not errors and got == [(1, 'A', '5', *GOAL), (1, 'A', '7', *GOAL), (1, 'B', '4', *FOUL), (2, 'A', '5', *GOAL)]


def test_merged_statistic_is_never_counted_twice():
    raw = _raw_xlsx([['Équipe', 'Bonnet', 'Buts', 'Tirs'], ['Granville', 5, 3, 6], ['', 7, '', 2]], ['A2:A3', 'C2:C3'])
    rows, errors = box_score.parse_files([('m.xlsx', xlsx_sheets(raw)[0][1])], ALIASES)
    assert not errors and [(r['equipe'], r['joueur'], r.get('buts')) for r in rows] == [('A', '5', 3), ('A', '7', None)]


def test_web_table_with_rowspan_is_not_shifted():
    html = ('<table><tr><th>Quart</th><th>Chrono</th><th>Équipe</th><th>Bonnet</th><th>Action</th></tr>'
            '<tr><td rowspan="2">1</td><td>7:30</td><td rowspan="2">Granville</td><td>5</td><td>But</td></tr>'
            '<tr><td>7:00</td><td>7</td><td>But</td></tr>'
            '<tr><td>2</td><td>7:00</td><td>Cherbourg</td><td>4</td><td>Exclusion</td></tr></table>')
    rows, errors, _ = _read(html, 'm.xls')
    assert not errors and rows == [(1, 'A', '5', *GOAL), (1, 'A', '7', *GOAL), (2, 'B', '4', *FOUL)]


# --- P1-912
def test_one_column_per_action_with_a_cross():
    rows, errors, _ = _read('Quart;Chrono;Équipe;Bonnet;But;Tir arrêté;Exclusion;Perte\n1;7:30;Granville;5;x;;;\n'
                            '1;7:00;Granville;5;;X;;\n1;6:30;Cherbourg;4;;;oui;\n1;6:00;Cherbourg;4;;;;1\n')
    assert not errors and [r[1:] for r in rows] == [('A', '5', *GOAL), ('A', '5', 'tir', 'arret'), ('B', '4', *FOUL), ('B', '4', 'perte', '')]


def test_one_column_per_action_with_the_cap():
    rows, errors, _ = _read('Quart;Chrono;Équipe;But;Tir arrêté;Exclusion\n1;7:30;Granville;5;;\n1;7:00;Granville;;1;\n1;6:30;Cherbourg;;;4\n')
    assert not errors and [r[1:] for r in rows] == [('A', '5', *GOAL), ('A', '1', 'tir', 'arret'), ('B', '4', *FOUL)]


def test_two_crosses_are_refused_except_shot_and_goal():
    rows, errors, _ = _read('Quart;Chrono;Équipe;Bonnet;Tir;But;Exclusion\n1;7:30;Granville;5;x;x;\n1;7:00;Granville;5;;x;x\n')
    assert rows == [(1, 'A', '5', *GOAL)] and len(errors) == 1 and 'ligne 3' in errors[0]


def test_numbers_that_are_not_crosses_are_not_actions():
    from analytics.journal_layout import action_columns
    text = 'Quart;Chrono;Équipe;Bonnet;Buts;Exclusion\n1;7:30;Granville;5;2;1\n'
    assert action_columns(text) == text


# --- P1-913
@pytest.mark.parametrize('cell, situation', [
    ('But (passe 7)', 'jeu_place'), ('But, passe décisive n°7', 'jeu_place'), ('But passe de 7', 'jeu_place'), ('Goal (assist #7)', 'jeu_place'),
    ('But 6c5 (PD 7)', 'superiorite'), ('But en contre-attaque, passe du 7', 'contre_attaque')])
def test_assist_written_in_the_action_cell(cell, situation):
    rows, errors, raw = _read(HEAD + f'1;7:30;Granville;5;{cell}\n')
    assert not errors and rows == [(1, 'A', '5', *GOAL)] and (raw[0]['joueur2'], raw[0]['situation']) == ('7', situation)


def test_assist_on_something_else_than_a_goal_or_contradicted_is_refused():
    assert not _read(HEAD + '1;7:30;Granville;5;Tir (passe 7)\n')[0]
    assert not _read('Quart;Chrono;Équipe;Bonnet;Action;Passeuse\n1;7:30;Granville;5;But (passe 7);8\n')[0]


@pytest.mark.parametrize('cell', ['5 (7)', '7->5', '5 ← 7'])
def test_two_caps_never_make_a_new_player(cell):
    rows, _, raw = _read(HEAD + f'1;7:30;Granville;{cell};But\n')
    assert rows == [(1, 'A', '', *GOAL)] and 'deux bonnets' in raw[0]['note']


@pytest.mark.parametrize('text', [
    'periode,chrono,equipe,joueur,type,issue\n1,7:00,A,5,tir,but\n2,6:00,B,4,perte,\n',
    'Équipe;Bonnet;Buts\nGranville;5;1\n', '', 'Quart 1\n', 'Quart;Chrono;Granville;Cherbourg\n1;7:30;1;0\n'])
def test_usual_files_are_untouched(text):
    from analytics.journal_layout import normalize
    assert normalize(text) == text
