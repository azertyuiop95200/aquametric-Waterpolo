"""P0-918 à P1-921 : titres de bloc jamais attribués à l'équipe d'avant, noms de fichiers « Granville Q1 », « buts.csv », même action
relevée par deux personnes à quelques secondes près."""
import pytest

from analytics import box_score
from analytics.app_bridge import merge_csv_files, team_aliases, team_and_period_in_name, type_from_name

ALIASES = team_aliases('Granville', 'Cherbourg')
HEAD = 'Quart;Chrono;Équipe;Bonnet;Action\n'


def _box(text, name='f.csv'):
    rows, errors = box_score.parse_files([(name, text)], ALIASES)
    return [(r['equipe'], r['joueur'], r.get('buts')) for r in rows], errors


def _events(files):
    conflicts = []
    out = merge_csv_files([(n, t.encode()) for n, t in files], aliases=ALIASES, conflicts=conflicts)
    return [(r['periode'], r['equipe'], r['joueur'], r['type'], r['issue'] or '') for r in out[1]], out[2], ' '.join(conflicts)


@pytest.mark.parametrize('ours, theirs', [
    ('Granville', 'Equipe: Cherbourg (bleus)'), ('Statistiques Granville', 'Statistiques de Cherbourg'),
    ('GRANVILLE - bonnets blancs', 'CHERBOURG - bonnets bleus'), ('Joueuses de Granville', 'Club : Cherbourg')])
def test_second_block_title_with_other_words(ours, theirs):
    assert _box(f'{ours}\nBonnet;Buts\n5;3\n{theirs}\nBonnet;Buts\n4;1\n') == ([('A', '5', 3), ('B', '4', 1)], [])


def test_unknown_title_is_never_the_previous_team():
    rows, errors = _box('Granville\nBonnet;Buts\n5;3\nLille\nBonnet;Buts\n4;1\nCherbourg\nBonnet;Buts\n4;2\n')
    assert rows == [('A', '5', 3), ('B', '4', 2)] and len(errors) == 1 and 'ligne 6' in errors[0] and '« Lille »' in errors[0]


@pytest.mark.parametrize('title', ['Remplaçantes', 'Gardiennes', 'Note : blessure'])
def test_section_title_keeps_the_team(title):
    assert _box(f'Granville\nBonnet;Buts\n5;3\n{title}\nBonnet;Buts\n8;1\n') == ([('A', '5', 3), ('A', '8', 1)], [])


@pytest.mark.parametrize('name, want', [
    ('Granville Q1.csv', ('A', '1')), ('Q2_Cherbourg.csv', ('B', '2')), ('Granville - 3e quart.csv', ('A', '3')),
    ('Stats Granville 20-12-2026.csv', ('A', None)), ('match_Cherbourg_20-12.csv', ('B', None)), ('Granville - Cherbourg Q4.csv', (None, '4')),
    ('match_q2.csv', (None, None)), ('Granville 2.csv', (None, None)), ('Granville U15 Q1.csv', (None, None)), ('Q1-Q2 Granville.csv', (None, None)),
    ('Granville 1ere mi-temps.csv', (None, None)), ('Q1 Lille.csv', (None, None))])
def test_names_made_only_of_a_team_and_a_period(name, want):
    assert team_and_period_in_name(name, ALIASES) == want
    assert team_and_period_in_name(name, {}) == (None, None)


def test_one_file_per_team_and_quarter():
    rows, errors, _ = _events([(f'{t} Q{q}.csv', 'Chrono;Bonnet;Action\n7:30;5;But\n') for t in ('Granville', 'Cherbourg') for q in (1, 2)])
    assert not errors and sorted(r[:3] for r in rows) == [(1, 'A', '5'), (1, 'B', '5'), (2, 'A', '5'), (2, 'B', '5')]


def test_totals_of_one_quarter_are_not_the_match():
    assert _box('Bonnet;Buts\n5;3\n', 'Stats Granville.csv') == ([('A', '5', 3)], [])
    assert not _box('Bonnet;Buts\n5;3\n', 'Granville Q1.csv')[0]


def test_one_file_per_action():
    rows, errors, _ = _events([('buts.csv', 'Quart;Chrono;Équipe;Bonnet\n1;7:30;Granville;5\n'),
                               ('Exclusions.csv', 'Quart;Chrono;Équipe;Bonnet\n1;7:00;Cherbourg;4\n')])
    assert not errors and rows == [(1, 'A', '5', 'tir', 'but'), (1, 'B', '4', 'exclusion', '')]
    assert type_from_name('match.csv') is None and type_from_name('tirs.csv') is None and type_from_name('Q1.csv') is None
    assert not _events([('tirs.csv', 'Quart;Chrono;Équipe;Bonnet\n1;7:30;Granville;5\n')])[0]


def test_same_action_a_few_seconds_apart_in_two_files_is_said():
    one, two = HEAD + '1;7:30;Granville;5;But\n1;7:00;Cherbourg;4;Exclusion\n', HEAD + '1;7:28;Granville;5;But\n1;7:01;Cherbourg;4;Exclusion\n'
    rows, _, said = _events([('coach1.csv', one), ('coach2.csv', two)])
    assert len(rows) == 4 and '2 actions codées dans deux fichiers' in said and '1 but de trop' in said


@pytest.mark.parametrize('two', ['1;7:20;Granville;5;But\n', '1;7:28;Granville;7;But\n', '1;7:28;Cherbourg;5;But\n', '2;7:28;Granville;5;But\n'])
def test_different_actions_are_not_flagged(two):
    assert 'deux fichiers à' not in _events([('a.csv', HEAD + '1;7:30;Granville;5;But\n'), ('b.csv', HEAD + two)])[2]
    assert 'deux fichiers à' not in _events([('a.csv', HEAD + '1;7:30;Granville;5;Tir arrêté\n1;7:28;Granville;5;Tir arrêté\n')])[2]
