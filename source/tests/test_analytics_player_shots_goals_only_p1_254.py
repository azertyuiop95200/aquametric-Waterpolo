"""P1-254 : tableaux « tirs par joueuse et par situation / par zone » : avec buts seuls codés (match ou équipe), plus de
« 3/3 (100 %) » de tirs cadrés ni de « 3/3 » buts/tirs : « 3/– » et cadrés « – »."""
import re

from analytics.cli import generate_report

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation,gardienne,x,y\n'
B_GOALS = ''.join(f'{p},{m}:00,B,3,tir,but,,1,3,10\n' for p, m in [(1, 7), (2, 6), (3, 4)])
A_SHOTS = '1,6:30,A,7,tir,but,,1,3,10\n1,4:30,A,7,tir,arret,,1,3,10\n2,5:30,A,7,tir,hors_cadre,,,3,10\n'


def _section(html, ident):
    m = re.search(rf'id="{ident}".*?</table>', html, re.S)
    return re.sub(r'\s+', ' ', re.sub('<[^>]+>', ' ', m.group(0)))


def test_goals_only_team_player_tables():
    html, _ = generate_report(HEAD + B_GOALS + A_SHOTS)
    sit = _section(html, 'tirsJoueuseSituation')
    assert 'Équipe B #3 3/– –' in sit and '(100 %)' not in sit
    assert 'Équipe A #7 1/3 2/3 (67 %)' in sit
    zone = _section(html, 'tirsJoueuseZone')
    assert 'Équipe B #3 3/–' in zone and 'Équipe A #7 1/3' in zone
    assert 'seuls les buts sont codés pour cette équipe' in html


def test_goals_only_match_player_tables():
    html, _ = generate_report(HEAD + B_GOALS)
    assert '3/3 (100 %)' not in _section(html, 'tirsJoueuseSituation')
