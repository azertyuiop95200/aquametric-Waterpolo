"""P1-257 : « Après temps mort » avec buts seuls codés pour l'équipe qui demande le temps mort : « suivi d'un tir : 1 »
sous-comptait (tirs manqués non codés) ; seuls les buts qui suivent sont donnés."""
import re

from analytics.cli import generate_report

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation,gardienne,x,y\n'
B_GOALS = ''.join(f'{p},{m}:00,B,3,tir,but,,1,3,10\n' for p, m in [(1, 7), (2, 6), (3, 4)])
B_TIMEOUTS = '1,7:20,B,,temps_mort,,,,,\n3,5:00,B,,temps_mort,,,,,\n'
A_SHOTS = '1,6:30,A,7,tir,but,,1,3,10\n1,4:30,A,7,tir,arret,,1,3,10\n2,5:30,A,7,tir,hors_cadre,,,3,10\n'
A_TIMEOUT = '2,6:00,A,,temps_mort,,,,,\n'


def _para(html):
    m = re.search(r'id="apresTempsMort".*?</p>', html, re.S)
    return re.sub(r'\s+', ' ', re.sub('<[^>]+>', ' ', m.group(0)))


def test_goals_only_team_timeouts_shot_follow_unknown():
    txt = _para(generate_report(HEAD + B_GOALS + B_TIMEOUTS + A_SHOTS + A_TIMEOUT)[0])
    b = txt.split('Équipe B')[1]
    assert "d'un but dans les 35 s : 1" in b and "d'un tir dans les 35 s" not in b
    assert 'suite en tir non mesurée' in b
    # L'équipe A (tirs manqués codés) garde le compte des tirs.
    assert "Équipe A : 1 temps mort, suivi d'un tir dans les 35 s : 1, d'un but : 0" in txt


def test_complete_coding_keeps_shot_follow():
    rows = HEAD + B_GOALS.replace('B,3,tir,but', 'B,3,tir,arret', 1) + B_TIMEOUTS + A_SHOTS
    txt = _para(generate_report(rows)[0])
    assert "d'un tir dans les 35 s" in txt.split('Équipe B')[1]
