"""P1-247 : feuille de totaux comparée à un codage partiel. Équipe sans aucune action codée : ses buts / tirs /
exclusions ne sont pas déclarés « 0 dans le codage » (codage absent, pas erreurs) ; aucun tir codé : buts non comparés ;
aucune exclusion codée : exclusions non comparées. Les écarts réels restent signalés."""
from analytics import box_score
from analytics import events as ev

SHEET = ('equipe,joueur,buts,exclusions\n'
         'A,4,2,1\nA,7,1,0\n'
         'B,3,3,2\nB,5,1,1\n')
HEAD = 'periode,chrono,equipe,joueur,type,issue,situation\n'


def _sheet():
    rows, errors = box_score.parse_files([('feuille.csv', SHEET)])
    assert not errors, errors
    return rows


def _events(text):
    rows, errors = ev.load_events(HEAD + text)
    assert not errors, errors
    return rows


def test_team_without_any_coded_action_is_not_compared():
    coded = _events('1,7:00,A,4,tir,but,\n1,6:00,A,4,tir,but,\n1,5:00,A,7,tir,but,\n1,4:00,A,4,exclusion,,\n')
    out = box_score.compare_with_coding(_sheet(), coded, {'A': 'Lyon', 'B': 'Nice'})
    assert not any(m.startswith('Nice') for m in out), out
    assert out == []  # Lyon concorde exactement


def test_real_gap_of_the_coded_team_still_reported():
    coded = _events('1,7:00,A,4,tir,but,\n1,5:00,A,7,tir,but,\n1,4:00,A,4,exclusion,,\n')
    out = box_score.compare_with_coding(_sheet(), coded, {'A': 'Lyon', 'B': 'Nice'})
    assert 'Lyon #4 : 2 buts sur la feuille, 1 dans le codage.' in out
    assert any(m.startswith('Lyon : 3 buts') for m in out)


def test_fouls_only_coding_does_not_compare_goals_and_goals_only_does_not_compare_exclusions():
    fouls = _events('1,7:00,A,4,exclusion,,\n1,6:00,B,3,exclusion,,\n1,5:00,B,3,exclusion,,\n1,4:00,B,5,exclusion,,\n')
    out = box_score.compare_with_coding(_sheet(), fouls)
    assert not any('buts' in m for m in out), out
    assert out == []
    goals = _events('1,7:00,A,4,tir,but,\n1,6:00,A,4,tir,but,\n1,5:00,A,7,tir,but,\n'
                    '2,7:00,B,3,tir,but,\n2,6:00,B,3,tir,but,\n2,5:00,B,3,tir,but,\n2,4:00,B,5,tir,but,\n')
    out = box_score.compare_with_coding(_sheet(), goals)
    assert not any('exclusion' in m for m in out), out
    assert out == []
