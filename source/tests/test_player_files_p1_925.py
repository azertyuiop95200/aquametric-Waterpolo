"""P1-924 / P1-925 : un fichier ou une feuille par joueuse (« 5 Ana.csv »), bonnet écrit sur la seule 1re ligne de ses quarts."""
import pytest

from analytics import box_score
from analytics.app_bridge import import_questions, merge_csv_files, team_aliases
from analytics.player_file import as_box, player_in_name

ALIASES = team_aliases('Granville', 'Cherbourg')


@pytest.mark.parametrize('name, want', [
    ('5 Ana.csv', ('5', 'Ana')), ('05_Ana Martin.xlsx', ('5', 'Ana Martin')), ('n°7.csv', ('7', '')), ('Bonnet 7 - Zoé.csv', ('7', 'Zoé')),
    ('match.xlsx › 12 Léa', ('12', 'Léa')), ('#3 Eva (1).csv', ('3', 'Eva')),
    *[(n, (None, '')) for n in ('Match 5.csv', '5.csv', 'Granville 5.csv', '5 Granville.csv', '5 décembre.csv', '2e quart.csv', '3 matchs.csv', 'J5.csv',
                                '20-12-2026.csv', '5 Ana U15.csv', '2 mi-temps.csv', 'Q2.csv', '4 buts.csv', 'stats.csv')]])
def test_player_in_name(name, want):
    assert player_in_name(name, ALIASES) == want


@pytest.mark.parametrize('text', ['Buts;Tirs;Pertes\n3;5;1\n', 'Buts;3\nTirs;5\nPertes;1\n', 'Ana\nButs;Tirs;Pertes\n3;5;1\n',
                                  'Quart;Buts;Tirs;Pertes\n1;1;2;0\n2;0;1;0\n3;1;1;1\n4;1;1;0\n', ';Q1;Q2;Q3;Q4\nButs;1;0;1;1\nTirs;2;1;1;1\nPertes;0;0;1;0\n'])
def test_totals_of_one_player(text):
    rows, errors = box_score.parse_files([('5 Ana.csv', as_box('5 Ana.csv', text, ALIASES))], ALIASES, file_team='A')
    assert not errors and [(r['joueur'], r['nom'], r['buts'], r['tirs'], r['pertes']) for r in rows] == [('5', 'Ana', 3, 5, 1)]


@pytest.mark.parametrize('name, text', [
    ('5 Ana.csv', 'Bonnet;Buts;Tirs\n7;3;5\n'), ('5 Ana.csv', 'Buts;Tirs\n1;2\n2;3\n'), ('stats.csv', 'Buts;Tirs\n3;5\n'),
    ('5 Ana.csv', 'Quart;Chrono;Action\n1;7:30;But\n')])
def test_not_the_totals_of_one_player(name, text):
    assert as_box(name, text, ALIASES) is None


def test_journal_of_one_player():
    files = [('5 Ana.csv', b'Quart;Chrono;Action\n1;7:30;But\n'), ('7 Zo.csv', b'Quart;Chrono;Action\n1;6:30;But\n')]
    rows = merge_csv_files(files, aliases=ALIASES, file_team='A')[1]
    assert [(r['joueur'], r['issue']) for r in rows] == [('5', 'but'), ('7', 'but')]
    both = merge_csv_files([('5 Ana.csv', b'Quart;Chrono;Equipe;Action\n1;7:30;Granville;But\n1;7:00;Cherbourg;But\n')], aliases=ALIASES)[1]
    assert [r['joueur'] for r in both] == ['', '']


def test_team_question_is_asked_before_sending():
    assert import_questions([('5 Ana.csv', b'Buts;Tirs\n3;5\n')], ALIASES, check_team=True)['equipe'] == ['5 Ana.csv']


def test_cap_written_on_the_first_quarter_only():
    text = 'Bonnet;Nom;Quart;Buts\n5;Ana;1;1\n;;2;0\n;;3;1\n;;4;1\n7;Zoé;1;0\n;;2;0\n;;3;1\n;;4;1\n'
    rows, errors = box_score.parse_files([('s.csv', text)], ALIASES, file_team='A')
    assert not errors and [(r['joueur'], r['buts']) for r in rows] == [('5', 3), ('7', 2)]
    unsure = 'Bonnet;Nom;Quart;Buts\n5;Ana;1;1\n;;2;0\n;;3;1\n;;4;1\n;;1;0\n;;2;0\n;;3;1\n;;4;1\n'  # 2e joueuse sans nom : jamais donnée à Ana
    assert [(r['joueur'], r['buts']) for r in box_score.parse_files([('s.csv', unsure)], ALIASES, file_team='A')[0]] == [('5', 3)]
