"""P1-252 : feuille de totaux comparée à un codage de buts seuls (pour une équipe ou pour le match) : ni « n tirs sur la
feuille, m dans le codage » ni « n arrêts sur la feuille, 0 dans le codage » inventés par le codage partiel."""
from analytics import events as ev
from analytics.box_score import compare_with_coding

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation,gardienne\n'
GOALS = HEAD + ('1,7:00,A,7,tir,but,,1\n1,6:00,A,7,tir,but,,1\n2,6:00,A,7,tir,but,,1\n'
                '1,5:00,B,3,tir,but,,1\n2,5:00,B,3,tir,but,,1\n3,5:00,B,3,tir,but,,1\n')
BOX = [dict(equipe='A', joueur='7', buts=3, tirs=5), dict(equipe='A', joueur='1', arrets=3),
       dict(equipe='B', joueur='3', buts=3, tirs=6), dict(equipe='B', joueur='1', arrets=6)]


def _compare(text):
    rows, errors = ev.load_events(text)
    assert not errors
    return compare_with_coding(BOX, rows)


def test_goals_only_match_compares_goals_only():
    assert _compare(GOALS) == []


def test_goals_only_team_keeps_other_side_checks():
    out = _compare(GOALS + '1,4:00,B,3,tir,arret,,1\n1,3:00,B,3,tir,hors_cadre,,\n')
    assert 'Équipe B #3 : 6 tirs sur la feuille, 5 dans le codage.' in out
    assert 'Équipe A #1 : 3 arrêts sur la feuille, 1 dans le codage.' in out
    assert not any('A #7' in m or 'B #1' in m for m in out), out


def test_goal_discrepancy_still_reported():
    out = _compare(HEAD + '1,7:00,A,7,tir,but,,1\n1,5:00,B,3,tir,but,,1\n')
    assert 'Équipe A #7 : 3 buts sur la feuille, 1 dans le codage.' in out
    # Un ou deux buts seuls (sous le seuil) : les tirs restent comparés (test historique conservé).
    assert 'Équipe A #7 : 5 tirs sur la feuille, 1 dans le codage.' in out


def test_team_total_shots_without_player_not_compared_for_goals_only_team():
    rows, _ = ev.load_events(GOALS + '1,4:00,A,,tir,but,,\n1,3:00,B,3,tir,arret,,1\n')
    out = compare_with_coding([dict(equipe='A', joueur='7', buts=4, tirs=9)], rows)
    assert not any('tirs' in m for m in out), out
