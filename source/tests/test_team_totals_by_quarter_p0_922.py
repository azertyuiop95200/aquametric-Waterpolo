"""P0-922 / P1-923 : totaux par équipe ET par quart dans un seul fichier (avant : 1er ou dernier quart pris pour le match, ou refus)."""
import pytest

from analytics.app_bridge import team_aliases, team_goal_sheet
from analytics.team_sheet import read_team_sheet

ALIASES = team_aliases('Granville', 'Cherbourg')
QUARTS = ((1, 2, 1), (2, 3, 1), (3, 1, 2), (4, 4, 2))
PERIODS = {p: {'A': a, 'B': b} for p, a, b in QUARTS}


def _read(text):
    sheet = read_team_sheet(text, ALIASES)
    return sheet and (sheet['A'], sheet['B'], sheet.get('periodes'))


FULL = ({'buts': 10, 'tirs': 26}, {'buts': 6, 'tirs': 24}, PERIODS)
ROWS = 'Buts;2;3;1;4;1;1;2;2\nTirs;6;7;5;8;6;6;7;5\n'
LONG = [('Granville', 1, 2, 6), ('Cherbourg', 1, 1, 6), ('Granville', 2, 3, 7), ('Cherbourg', 2, 1, 6),
        ('Granville', 3, 1, 5), ('Cherbourg', 3, 2, 7), ('Granville', 4, 4, 8), ('Cherbourg', 4, 2, 5)]


@pytest.mark.parametrize('text', [
    ';' + ';'.join(f'{t} Q{q}' for t in ('Granville', 'Cherbourg') for q in range(1, 5)) + '\n' + ROWS,
    'Match du 20/12\n;Granville;;;;Cherbourg;;;\n;Q1;Q2;Q3;Q4;Q1;Q2;Q3;Q4\n' + ROWS,
    ';Granville;;;;Cherbourg;;;\nQuart;1;2;3;4;1;2;3;4\n' + ROWS,
    ';Q1;;Q2;;Q3;;Q4;\n;' + ';'.join(['Granville;Cherbourg'] * 4) + '\nTirs (buts/total);2/6;1/6;3/7;1/6;1/5;2/7;4/8;2/5\n',
    'Quart;Équipe;Buts;Tirs\n' + ''.join(f'{q};{t};{b};{s}\n' for t, q, b, s in LONG),
    'Équipe;Quart;Buts;Tirs\nGranville;1;2;6\n;2;3;7\n;3;1;5\n;4;4;8\nCherbourg;1;1;6\n;2;1;6\n;3;2;7\n;4;2;5\n',
    'Équipe;Buts;Tirs\n' + ''.join(f'{t} Q{q};{b};{s}\n' for t, q, b, s in LONG),
], ids=['colonnes', 'deux lignes', 'quarts en chiffres', 'quart au-dessus', 'une ligne par quart', 'equipe fusionnee', 'Granville Q1 en ligne'])
def test_every_quarter_is_added(text):
    assert _read(text) == FULL
    assert team_goal_sheet(text, ALIASES) == {'A': 10, 'B': 6, 'periodes': PERIODS}


@pytest.mark.parametrize('block', ['Quart {q}\n;Granville;Cherbourg\nButs;{a};{b}\nTirs;6;5\n', 'Quart {q};Granville;Cherbourg\nButs;{a};{b}\nTirs;6;5\n',
                                   'Quart {q}\nÉquipe;Buts;Tirs\nGranville;{a};6\nCherbourg;{b};5\n'])
def test_one_small_table_per_quarter(block):
    text = ''.join(block.format(q=q, a=a, b=b) for q, a, b in QUARTS)
    assert _read(text) == ({'buts': 10, 'tirs': 24}, {'buts': 6, 'tirs': 20}, PERIODS)
    assert _read(text.split('Quart 4')[0]) is None  # un quart manquant n'est jamais compté zéro


def test_written_total_is_a_check_only():
    text = ';Granville;;;;;Cherbourg;;;;\n;Q1;Q2;Q3;Q4;Total;Q1;Q2;Q3;Q4;Total\nButs;2;3;1;4;10;1;1;2;2;6\nTirs;6;7;5;8;26;6;6;7;5;23\n'
    sheet = read_team_sheet(text, ALIASES)
    assert (sheet['A'], sheet['B']) == FULL[:2] and any('total écrit 23, somme des quarts 24' in c for c in sheet['verifier'])


def test_empty_cell_is_never_zero():
    head = ';Granville;;;;Cherbourg;;;\n;Q1;Q2;Q3;Q4;Q1;Q2;Q3;Q4\n'
    assert _read(head + 'Buts;2;3;1;;1;1;2;2\n') is None
    sheet = read_team_sheet(head + 'Buts;2;3;1;4;1;1;2;2\nTirs;6;7;;8;6;6;7;5\n', ALIASES)
    assert 'tirs' not in sheet['A'] and sheet['B']['tirs'] == 24 and any('absent de P3' in n for n in sheet['non_lus'])


def test_two_quarters_only_never_give_the_last_line_as_the_match():
    text = 'Quart;Équipe;Buts;Tirs\n1;Granville;2;6\n1;Cherbourg;1;6\n2;Granville;3;7\n2;Cherbourg;1;6\n'
    sheet = read_team_sheet(text, ALIASES)
    assert sheet['A'] == {'buts': 5} and any('seuls les buts sont lus' in n for n in sheet['non_lus'])


@pytest.mark.parametrize('text', [
    'Quart;Granville;Cherbourg\n1;2;1\n2;3;1\n3;1;2\n4;4;2\n', 'Score;Granville;Cherbourg\nQ1;2;1\nQ2;5;2\nQ3;6;4\nQ4;10;6\nFinal;10;6\n',
    'Score cumulé\nQuart;Granville;Cherbourg\n1;2;1\n2;5;2\n3;6;4\n4;10;6\n', 'Quart;Granville;Cherbourg\n1;2;1\n2;3;1\n3;1;2\n4;4;2\nTotal;10;6\n'])
def test_score_by_quarter_in_lines(text):
    assert _read(text) == ({'buts': 10}, {'buts': 6}, PERIODS)


@pytest.mark.parametrize('text', [
    'Quart;Granville;Cherbourg\n1;2;1\n2;5;2\n3;6;4\n4;10;6\n',  # cumulé ou par quart : indécidable
    'Tirs par quart\nQuart;Granville;Cherbourg\n1;2;1\n2;3;1\n3;1;2\n4;4;2\n', 'Quart;Granville;Cherbourg\n1;2;1\n2;3;1\n3;1;2\n'])
def test_doubt_is_not_read(text):
    assert _read(text) is None


def test_shootout_line_is_not_in_the_score():
    text = 'Quart;Granville;Cherbourg\n1;2;1\n2;3;1\n3;1;2\n4;0;2\nTAB;4;3\n'
    for t in (text, text + 'Total;10;9\n'):
        sheet = read_team_sheet(t, ALIASES)
        assert (sheet['A']['buts'], sheet['B']['buts']) == (6, 6) and any('tirs au but (4 – 3)' in n for n in sheet['non_lus'])
