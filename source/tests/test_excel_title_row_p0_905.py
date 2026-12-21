"""P0-905 : classeur Excel avec une ligne de TITRE au-dessus d'une feuille de totaux (ou d'un journal sans colonne période) :
avant, la ligne de titre était prise pour l'en-tête et toutes les colonnes sauf la première disparaissaient."""
from analytics import box_score
from analytics.app_bridge import merge_csv_files, team_aliases
from analytics.xlsx_import import xlsx_sheets
from tests.test_workbook_team_sheet_with_actions_p2_799 import _xlsx

ALIASES = team_aliases('Granville', 'Cherbourg')
TITLE = [['Granville - Cherbourg, 20/12/2026'], []]


def _totals(*sheets):
    parts = xlsx_sheets(_xlsx(list(sheets)))
    assert all(box_score.is_box_score(t) for _, t in parts), parts
    rows, errors = box_score.parse_files([(f'm.xlsx › {n}', t) for n, t in parts], ALIASES)
    assert not errors
    return [(r['equipe'], r['joueur'], r.get('buts'), r.get('tirs')) for r in rows]


def test_totals_under_a_title():
    rows = TITLE + [['Équipe', 'Bonnet', 'Buts', 'Tirs'], ['Granville', 5, 3, 6], ['Cherbourg', 4, 1, 5]]
    assert _totals(('Feuil1', rows)) == [('A', '5', 3, 6), ('B', '4', 1, 5)] == _totals(('Feuil1', rows[2:]))


def test_one_sheet_per_team_merged_header_and_one_column_per_player():
    ours = TITLE + [['N° de bonnet', 'Buts', '', 'Tirs', ''], ['', '6c6', '6c5', '6c6', '6c5'], [5, 2, 1, 4, 2]]
    theirs = [['Bonnet', 1, 4], ['Buts', 0, 2], ['Tirs', 0, 5]]
    assert _totals(('Nous', ours), ('Adversaire', theirs)) == [('A', '5', None, None), ('B', '1', 0, 0), ('B', '4', 2, 5)]


def test_no_column_is_dropped_when_the_header_is_unknown():
    text = xlsx_sheets(_xlsx([('Feuil1', [['Titre'], ['Date', 'Lieu', 'Arbitre'], ['20/12', 'Caen', 'X']])]))[0][1]
    assert 'Arbitre' in text and '20/12,Caen,X' in text


def test_journal_without_period_column_under_a_title():
    rows = [['Quart 1'], ['Chrono', 'Équipe', 'Bonnet', 'Action'], ['7:30', 'Granville', 5, 'But']]
    for name, sheet in (('QT1.xlsx', 'Feuil1'), ('match.xlsx', 'QT1')):
        out = merge_csv_files([(name, _xlsx([(sheet, rows)]))], aliases=ALIASES)
        assert [(r['periode'], r['chrono'], r['equipe'], r['joueur']) for r in out[1]] == [(1, 450, 'A', '5')], out[2]


def test_two_team_columns_in_a_workbook():
    rows = TITLE + [['Quart', 'Chrono', 'Nous', 'Adversaire'], [1, '7:30', 'But 5', ''], [1, '6:10', '', 'Exclusion 3']]
    out = merge_csv_files([('match.xlsx', _xlsx([('Feuil1', rows)]))], aliases=ALIASES)
    assert [(r['equipe'], r['joueur'], r['type']) for r in out[1]] == [('A', '5', 'tir'), ('B', '3', 'exclusion')], out[2]


def test_same_journal_as_csv():
    text = 'Quart 1\n\nChrono;Équipe;Bonnet;Action\n7:30;Granville;5;But\n'
    out = merge_csv_files([('QT1.csv', text.encode())], aliases=ALIASES)
    assert [(r['periode'], r['chrono'], r['joueur']) for r in out[1]] == [(1, 450, '5')], out[2]
