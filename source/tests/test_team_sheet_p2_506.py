"""P2-506 : lecture pure d'un tableau de totaux par équipe importé seul (jamais converti en actions)."""
from analytics.app_bridge import team_aliases
from analytics.team_sheet import comparison_html, from_json, read_team_sheet, score, to_json

AL = team_aliases('Granville', 'Lille')
TRANSPOSED = ('Statistique;Granville;Lille\nButs;9;7\nTirs;25;30\nTirs cadrés;14;12\nExclusions;5;-\n'
              'Q1;2;1\nQ2;3;2\nQ3;2;2\nQ4;2;2\nPasses;10;12\n')


def test_transposed_sheet_reads_score_periods_and_indicators():
    s = read_team_sheet(TRANSPOSED, AL)
    assert s['A'] == {'buts': 9, 'tirs': 25, 'tirs_cadres': 14, 'exclusions': 5}
    assert s['B'] == {'buts': 7, 'tirs': 30, 'tirs_cadres': 12}  # « - » : non lu, jamais 0
    assert s['periodes'][2] == {'A': 3, 'B': 2}
    assert s['verifier'] == [] and score(s) == '9 – 7'


def test_ambiguous_passes_row_is_not_read():
    s = read_team_sheet(TRANSPOSED, AL)
    assert 'passes_tot' not in s['A'] and 'passes' not in s['A']


def test_row_per_team_sheet_flags_inconsistencies_without_correcting():
    t = 'Équipe,Buts,Tirs,Exclusions provoquées,Q1,Q2,Q3,Q4\nGranville,9,8,4,2,3,2,2\nLille,7,30,x,1,2,2,1\n'
    s = read_team_sheet(t, AL)
    assert s['A']['buts'] == 9 and s['A']['tirs'] == 8  # gardé tel quel
    assert 'excl_provoquees' not in s['B']
    assert any('illisible' in u for u in s['non_lus'])
    assert any('buts > tirs' in v for v in s['verifier'])
    assert any('somme des buts par période 6' in v for v in s['verifier'])


def test_action_file_or_unknown_teams_is_not_a_team_sheet():
    assert read_team_sheet('periode,chrono,equipe,type\n1,7:00,A,but\n', AL) is None
    assert read_team_sheet('Statistique;Nice;Lyon\nButs;9;7\n', AL) is None


def test_duplicate_indicator_row_is_not_chosen():
    s = read_team_sheet('Statistique;A;B\nButs;3;2\nTirs;10;9\nTirs;11;9\n', {})
    assert 'tirs' not in s['A'] and 'tirs' not in s['B']


def test_json_round_trip_and_comparison():
    s = read_team_sheet(TRANSPOSED, AL)
    back = from_json(to_json(s))
    assert back['A'] == s['A'] and back['periodes'][1] == {'A': 2, 'B': 1}
    html = comparison_html(back, {'A': 'Granville', 'B': 'Lille'})
    assert 'Réussite au tir %' in html and 'Tirs cadrés' in html
    assert from_json('pas du json') is None


def test_teams_csv_round_trip_with_situation_columns():
    from analytics.team_sheet import teams_csv
    t = 'Statistique;Granville;Lille\nButs;9;7\nTirs;25;30\nButs sup;3;2\nTirs sup;6;5\nButs pen;1;0\nQ1;2;1\nQ2;3;2\nQ3;2;2\nQ4;2;2\n'
    s = read_team_sheet(t, AL)
    back = read_team_sheet(teams_csv(s, {'A': 'Granville', 'B': 'Lille'}).lstrip('﻿'), AL)
    assert back['A'] == s['A'] and back['B'] == s['B'] and back['periodes'] == s['periodes']
