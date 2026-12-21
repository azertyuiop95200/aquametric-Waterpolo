"""P0-906 à P1-909 : feuilles de totaux par joueuse ET par période, tableaux croisés actions × joueuses, bâtons, sigles."""
import pytest

from analytics import box_score
from analytics.app_bridge import merge_csv_files, team_aliases
from analytics.xlsx_import import xlsx_sheets
from tests.test_workbook_team_sheet_with_actions_p2_799 import _xlsx

ALIASES = team_aliases('Granville', 'Cherbourg')


def _read(text, name='f.csv'):
    ignored, warnings = [], []
    assert box_score.is_box_score(text)
    rows, errors = box_score.parse_files([(name, text)], ALIASES, ignored=ignored, warnings=warnings)
    return [(r['equipe'], r['joueur'], r.get('buts'), r.get('tirs')) for r in rows], errors, ' '.join(ignored + warnings), rows


# --- P0-906
def _blocks(titles):
    return 'Granville\n' + ''.join(f'{t}\nBonnet;Buts;Tirs\n5;{g};3\n7;0;1\n' for t, g in zip(titles, (1, 2, 0, 1)))


@pytest.mark.parametrize('titles', [('Quart 1', 'Quart 2', 'Quart 3', 'Quart 4'), ('Q1', 'Q2', 'Q3', 'Q4'),
                                    ('1er quart', '2e quart', '3e quart', '4e quart')])
def test_one_block_per_quarter_is_the_sum_not_the_first_quarter(titles):
    rows, errors, said, _ = _read(_blocks(titles))
    assert not errors and rows == [('A', '5', 4, 12), ('A', '7', 0, 4)] and 'somme des périodes' in said


@pytest.mark.parametrize('order', ['team', 'period'])
def test_blocks_of_two_teams(order):
    head = 'Bonnet;Buts;Tirs\n'
    if order == 'team':
        text = ''.join(f'{t}\n' + ''.join(f'Quart {p}\n{head}{cap};1;2\n' for p in range(1, 5)) for t, cap in (('Granville', 5), ('Cherbourg', 4)))
    else:
        text = ''.join(f'Quart {p}\nGranville\n{head}5;1;2\nCherbourg\n{head}4;1;2\n' for p in range(1, 5))
    rows, errors, _, _ = _read(text)
    assert not errors and rows == [('A', '5', 4, 8), ('B', '4', 4, 8)]


def test_period_column_merged_cells_and_absent_player_said():
    rows, errors, said, _ = _read('Quart-temps;Bonnet;Nom;Buts;Tirs\nGranville\n1;5;Ana;1;2\n;7;Zoé;1;1\n2;5;Ana;1;2\n3;7;Zoé;1;2\n'
                                  '4;5;Ana;0;2\n;7;Zoé;0;1\n')
    assert not errors and rows == [('A', '5', 2, 6), ('A', '7', 2, 4)]
    assert 'Ana : absente de la feuille P3 — comptée 0' in said and 'Zoé : absente de la feuille P2' in said


def test_missing_period_is_refused_never_counted_zero():
    text = 'Équipe;Période;Bonnet;Buts;Tirs\nGranville;1;5;1;2\nGranville;2;5;2;3\nGranville;3;5;0;1\n'
    rows, errors, _, _ = _read(text)
    assert not rows and 'P4 manquante' in errors[0]


def test_match_total_written_in_the_sheet_wins():
    text = 'Équipe;Période;Bonnet;Buts;Tirs\n' + ''.join(f'Granville;Q{p};5;1;2\n' for p in range(1, 5)) + 'Granville;Total;5;4;9\n'
    rows, errors, said, _ = _read(text)
    assert not errors and rows == [('A', '5', 4, 9)] and 'lus tels quels' in said


def test_errors_keep_the_line_of_the_file():
    text = 'Équipe;Période;Bonnet;Buts;Tirs\n' + ''.join(f'Granville;{p};5;{"x" if p == 3 else 1};2\n' for p in range(1, 5))
    _, errors, _, _ = _read(text)
    assert any('ligne 4' in e and '« x »' in e for e in errors)


def test_personal_fouls_by_period_are_kept():
    rows = _read('Équipe;Période;Bonnet;Buts;Fautes personnelles\n' + ''.join(f'Granville;{p};5;1;{p % 2}\n' for p in range(1, 5)))[3]
    assert (rows[0]['fautes_perso'], rows[0]['fautes_perso_p1'], rows[0]['fautes_perso_p2']) == (2, 1, 0)


def test_workbook_with_one_sheet_per_team():
    rows = [['Bonnet', 'Buts', 'Tirs'], [5, 1, 2]]
    sheet = [r for p in range(1, 5) for r in [[f'Quart {p}']] + rows]
    parts = xlsx_sheets(_xlsx([('Nous', sheet), ('Adversaire', sheet)]))
    out, errors = box_score.parse_files([(f'm.xlsx › {n}', t) for n, t in parts], ALIASES)
    assert not errors and [(r['equipe'], r['buts'], r['tirs']) for r in out] == [('A', 4, 8), ('B', 4, 8)]


@pytest.mark.parametrize('text', [
    'periode,chrono,equipe,joueur,type\n1,7:00,A,5,but\n2,7:00,A,5,but\n',
    'Period,Time,Team,Player,Event,Assist\n1,7:00,A,5,Shot,7\n2,6:00,A,5,Shot,7\n',
    'Période;Équipe;Bonnet;But\n1;Granville;5;1\n1;Granville;5;1\n2;Granville;7;1\n',  # un but par ligne
    'Équipe;Période;Buts;Tirs\nGranville;1;2;5\nGranville;2;1;4\n',  # totaux d'équipe
    'Équipe;Bonnet;Buts\nGranville;5;1\n', '', 'Quart 1'])
def test_other_files_are_not_split(text):
    assert box_score._split_by_period(text) is None


# --- P1-907
def test_actions_by_players_table():
    text = 'Granville;5 - Ana;7 - Zoé;Total\nBut;3;1;4\nTir raté;2;1;3\nTir arrêté;1;0;1\nPerte de balle;2;1;3\n'
    rows, errors, said, raw = _read(text)
    assert not errors and rows == [('A', '5', 3, 6), ('A', '7', 1, 2)]
    assert [(r['nom'], r['pertes']) for r in raw] == [('Ana', 2), ('Zoé', 1)] and 'tirs = « But » + « Tir raté » + « Tir arrêté »' in said


def test_actions_by_players_two_teams():
    rows, errors, _, _ = _read('Granville;1;5;7\nButs;0;3;1\nTirs;0;5;2\n\nCherbourg;1;4;9\nButs;0;2;1\nTirs;0;5;2\n')
    assert not errors and [r[:3] for r in rows] == [('A', '1', 0), ('A', '5', 3), ('A', '7', 1), ('B', '1', 0), ('B', '4', 2), ('B', '9', 1)]


def test_columns_one_to_four_may_be_periods():
    assert not box_score.is_box_score('Statistique;1;2;3;4;Total\nButs;2;3;1;3;9\nTirs;5;6;4;7;22\n')
    assert not box_score.is_box_score('Statistique;Granville;Cherbourg\nButs;9;7\nTirs;25;22\n')


def test_shots_are_the_sum_of_outcomes_only_when_complete():
    rows, _, said, _ = _read('Équipe;Bonnet;Buts;Tirs arrêtés;Tirs à côté;Poteaux\nGranville;5;3;1;1;1\nGranville;7;;;;\n')
    assert rows == [('A', '5', 3, 6), ('A', '7', None, None)] and 'non lues' not in said
    rows, _, said, _ = _read('Équipe;Bonnet;Buts;Tirs arrêtés\nGranville;5;3;1\n')
    assert rows == [('A', '5', 3, None)] and '« Tirs arrêtés »' in said
    rows, _, _, _ = _read('Équipe;Bonnet;Buts;Tirs;Tirs arrêtés;Tirs ratés\nGranville;5;3;9;1;1\n')
    assert rows == [('A', '5', 3, 9)]


# --- P1-908
@pytest.mark.parametrize('cell, goals', [('III', 3), ('IIIII I', 6), ('|||', 3), ('I', 1), ('3 buts', 3), ('3 (dont 1 pen.)', 3),
                                         ('2 (1 pen)', 2), ('4 (2 en sup)', 4)])
def test_written_counts(cell, goals):
    rows, errors, _, _ = _read(f'Équipe;Bonnet;Buts;Tirs\nGranville;5;{cell};8\n')
    assert not errors and rows == [('A', '5', goals, 8)]


def test_detail_in_brackets_and_priority_of_the_column():
    raw = _read('Équipe;Bonnet;Buts;Tirs\nGranville;5;3 (dont 1 pen.);6\nGranville;7;4 (2 zone +);6\n')[3]
    assert raw[0]['buts_pen'] == 1 and raw[1]['buts_sup'] == 2
    assert _read('Équipe;Bonnet;Buts;Buts penalty\nGranville;5;3 (1 pen);2\n')[3][0]['buts_pen'] == 2


@pytest.mark.parametrize('cell', ['3 (1)', 'IV', 'x', '3 (5 pen)', '3 tirs', '3 (1 poteau)'])
def test_uncertain_cells_stay_refused(cell):
    rows, errors, _, _ = _read(f'Équipe;Bonnet;Buts;Tirs\nGranville;5;{cell};8\n')
    assert not rows and 'entier' in errors[0]


def test_lone_bar_counts_only_in_a_sheet_of_bars():
    assert _read('Équipe;Bonnet;Buts;Tirs\nGranville;5;|;3\n')[0] == [('A', '5', None, 3)]
    assert _read('Équipe;Bonnet;Buts;Tirs\nGranville;5;|;|||\n')[0] == [('A', '5', 1, 3)]


# --- P1-909
@pytest.mark.parametrize('header', ['Tirs (buts/total)', 'Tirs (B/T)', 'Tirs marqués/tentés', 'Tirs réussis / tentés'])
def test_shots_column_announced_as_a_fraction(header):
    assert _read(f'Équipe;Bonnet;{header};Pertes\nGranville;5;3/6 (50%);2\n')[0] == [('A', '5', 3, 6)]


def test_shots_as_a_fraction_confirmed_by_the_goals():
    rows, errors, _, _ = _read('Équipe;Bonnet;Buts;Tirs\nGranville;5;3;3/6\nGranville;7;2;3/6\n')
    assert rows == [('A', '5', 3, 6)] and 'ligne 3' in errors[0]


def test_dotted_acronyms_have_the_same_doubts():
    raw = _read('Équipe;N°;NOM Prénom;Buts;P.D.;B.P.\nGranville;5;MARTIN Ana;3;2;4\n')
    assert 'penalties_obtenus' not in raw[3][0] and 'passes décisives ou penalties obtenus' in raw[2] and 'ballons perdus ou' in raw[2]
    assert _read('Équipe;Bonnet;Goals;S.O.G.\nGranville;5;3;4\n')[3][0]['tirs_cadres'] == 4


def test_unread_situation_columns_say_how_to_write_them():
    said = _read('Équipe;Bonnet;Buts;Zone +;Penalty\nGranville;5;3;1/2;1/1\n')[2]
    assert '« Zone + (buts/tirs) »' in said and '« Buts penalty »' in said


def test_team_title_under_a_column_without_header():
    assert _read(';Bonnet;Buts;Tirs\nGranville\n;5;3;6\nCherbourg\n;4;1;2\n')[0] == [('A', '5', 3, 6), ('B', '4', 1, 2)]


def test_event_journal_is_still_a_journal():
    out = merge_csv_files([('x.csv', b'periode,chrono,equipe,joueur,type,issue\n1,7:00,A,5,tir,but\n2,6:00,B,4,perte,\n')], aliases=ALIASES)
    assert len(out[1]) == 2 and not out[2]
