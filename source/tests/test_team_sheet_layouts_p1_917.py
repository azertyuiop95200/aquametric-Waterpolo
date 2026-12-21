"""P1-917 : tableaux de totaux par équipe tenus à la main (titre, « Nous / Adversaire », indicateur au milieu, « 9/25 »)."""
import pytest

from analytics.app_bridge import team_aliases, team_goal_sheet
from analytics.team_layout import normalize
from analytics.team_sheet import read_team_sheet

ALIASES = team_aliases('Granville', 'Cherbourg')
WANT = ({'buts': 9, 'tirs': 25}, {'buts': 7, 'tirs': 22})


@pytest.mark.parametrize('text', [
    'Statistique;Granville;Cherbourg\nButs;9;7\nTirs;25;22\n',
    'Granville - Cherbourg 20/12\n\nStatistique;Granville;Cherbourg\nButs;9;7\nTirs;25;22\n',
    ';Nous;Adversaire\nButs marqués;9;7\nTirs tentés;25;22\n',
    'Équipe;Granville;Cherbourg\nButs;9;7\nTirs;25;22\n',
    'Granville;;Cherbourg\n9;Buts;7\n25;Tirs;22\n',
    'Adversaire;Statistique;Nous\n7;Buts;9\n22;Tirs;25\n',
    'Statistique;Granville;Cherbourg\nTirs (buts/total);9/25;7/22\n',
    'Statistique;Granville;Cherbourg\nButs;9;7\nTirs;9/25 (36%);7/22 (32%)\n',
    'Match du 20/12\nÉquipe;Buts;Tirs\nGranville;9;25\nCherbourg;7;22\n',
    ';Buts;Tirs\nNous;9;25\nAdversaire;7;22\n'])
def test_hand_kept_layouts(text):
    sheet = read_team_sheet(text, ALIASES)
    assert sheet and (sheet['A'], sheet['B']) == WANT


def test_penalties_are_read_and_other_fractions_are_said():
    sheet = read_team_sheet('Statistique;Granville;Cherbourg\nButs;9;7\nPenaltys;1/2;0/1\nZone +;4/8;2/6\n', ALIASES)
    assert (sheet['A']['buts_pen'], sheet['A']['tirs_pen'], sheet['B']['tirs_pen']) == (1, 2, 1)
    assert 'buts_sup' not in sheet['A'] and '« Zone + » (4/8 / 2/6) non lu' in sheet['non_lus'][0]


def test_contradictory_fraction_is_not_read():
    sheet = read_team_sheet('Statistique;Granville;Cherbourg\nButs;9;7\nTirs;8/25;7/22\n', ALIASES)
    assert 'tirs' not in sheet['A'] and sheet['non_lus']


@pytest.mark.parametrize('text', [
    'Quart;Chrono;Granville;Cherbourg\n1;7:30;1;0\n', 'Granville;Cherbourg;Action\n5;;But\n', 'Granville;Cherbourg\n9;7\n',
    'Granville;;Cherbourg\n5;But;\n;But;4\n', 'Équipe;Bonnet;Buts\nGranville;5;1\nCherbourg;4;1\n', 'Statistique;Lille;Nice\nButs;1;2\n', ''])
def test_other_files_are_not_team_sheets(text):
    assert read_team_sheet(text, ALIASES) is None and team_goal_sheet(text, ALIASES) is None


def test_normalize_is_stable():
    text = normalize(';Nous;Adversaire\nTirs (buts/total);9/25;7/22\n', ALIASES)
    assert normalize(text, ALIASES) == text
