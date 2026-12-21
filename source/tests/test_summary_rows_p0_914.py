"""P0-914 à P1-916 : lignes de résumé d'une feuille de totaux jamais comptées comme des joueuses ; en-têtes et cases de l'application."""
import pytest

from analytics import box_score
from analytics.app_bridge import merge_csv_files, team_aliases

ALIASES = team_aliases('Granville', 'Cherbourg')


def _read(text, name='f.csv'):
    checks = []
    rows, errors = box_score.parse_files([(name, text)], ALIASES, total_checks=checks)
    return [(r['equipe'], r['joueur'], r.get('buts'), r.get('tirs')) for r in rows], errors, checks


SHEET = 'Bonnet;Nom;Buts;Tirs\nGranville\n5;Ana;3;6\n8;Eva;1;1\n'
PLAYERS = [('A', '5', 3, 6), ('A', '8', 1, 1)]


@pytest.mark.parametrize('label', ['Total Granville', 'Total équipe', 'TOTAL :', 'Somme', 'Ensemble', 'Équipe Granville', 'Granville', 'Total'])
@pytest.mark.parametrize('cells', ['{};', ';{}'])
def test_team_total_is_never_a_player_but_still_a_check(label, cells):
    rows, errors, checks = _read(SHEET + cells.format(label) + ';4;7\n')
    assert rows == PLAYERS and not errors and not checks
    assert '5 sur la ligne Total' in _read(SHEET + cells.format(label) + ';5;7\n')[2][0]


@pytest.mark.parametrize('line', ['Sous-total;;1;1', '%;;50;50', 'Moyenne;;0,5;2,5', '% réussite;;50%;', 'Efficacité;;57;', 'Titulaires;;;',
                                  'Remplaçantes;;;', 'Entraîneur : M. Dupont;;;', 'Observations : bon match;;;', 'MVP : Ana;;;'])
def test_rates_titles_and_notes_are_never_players(line):
    rows, errors, checks = _read(SHEET + line + '\n')
    assert rows == PLAYERS and not errors and not checks


def test_total_named_in_the_team_column():
    rows, errors, checks = _read('Équipe;Bonnet;Buts\nGranville;5;3\nTotal Granville;;4\nCherbourg;4;1\nTotal Cherbourg;;1\n')
    assert [r[:3] for r in rows] == [('A', '5', 3), ('B', '4', 1)] and not errors
    assert len(checks) == 1 and 'buts 4 sur la ligne Total, 3' in checks[0]


@pytest.mark.parametrize('line, want', [('Max;;2;3', ('A', 'Max', 2, 3)), ('12;Banc;0;1', ('A', '12', 0, 1)), ('9;Granville;1;2', ('A', '9', 1, 2)),
                                        ('Dupont;;;', ('A', 'Dupont', None, None))])
def test_real_players_are_kept(line, want):
    assert _read(SHEET + line + '\n')[0] == PLAYERS + [want]


def test_sheet_already_imported_with_a_false_player_is_repaired():
    rows = box_score.from_csv('equipe,joueur,nom,buts\nA,5,Ana,3\nA,Total Granville,Total Granville,3\n')
    assert [r['joueur'] for r in rows] == ['5']


# --- P1-915
def test_every_label_written_by_the_application_is_read_back():
    for stat, label in box_score.LABELS.items():
        if stat not in box_score.FOUL_PERIODS + ['passes_tot']:  # « Passes » seul : ambigu (P2-503)
            assert box_score._column(label) == stat, label


@pytest.mark.parametrize('header, stat', [('6c5 buts', 'buts_sup'), ('Zone + tirs', 'tirs_sup'), ('Penalty buts', 'buts_pen'),
                                          ('Contre-attaque tirs', 'tirs_ca')])
def test_reversed_headers(header, stat):
    assert box_score._column(header) == stat


def test_goals_by_quarter_named_by_the_title():
    text = 'Buts par quart-temps\nÉquipe;Bonnet;Q1;Q2;Q3;Q4{}\nGranville;5;1;0;2;0{}\n'
    assert box_score.is_box_score(text.format('', ''))
    assert _read(text.format('', ''))[0] == _read(text.format(';Total', ';3'))[0] == [('A', '5', 3, None)]
    assert not box_score.is_box_score(text.format('', '').replace('Buts par', 'Tirs par'))
    assert not box_score.is_box_score(text.format('', '').split('\n', 1)[1])


def test_saves_over_shots_faced():
    rows, errors = box_score.parse_files([('f.csv', 'Équipe;Bonnet;Arrêts\nGranville;1;8/15\nGranville;13;9/3\n')], ALIASES)
    assert [(r['joueur'], r['arrets']) for r in rows] == [('1', 8)] and 'ligne 3' in errors[0]


# --- P1-916
@pytest.mark.parametrize('who', ['Équipe', 'Banc', 'Coach'])
def test_team_or_bench_is_not_a_player(who):
    out = merge_csv_files([('f.csv', f'Quart;Chrono;Équipe;Bonnet;Action\n1;6:00;Granville;{who};Temps mort\n'.encode())], aliases=ALIASES)
    assert not out[2] and [(r['equipe'], r['joueur'], r['type']) for r in out[1]] == [('A', '', 'temps_mort')]
