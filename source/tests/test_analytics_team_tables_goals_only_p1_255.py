"""P1-255 : tableaux d'équipe « par zone » et « par situation » : buts seuls codés (une équipe ou le match) -> « n/– » et
« – » au lieu de « 3/3 · 100 % » ; l'équipe codée complètement garde ses buts/tirs et pourcentages."""
import re

from analytics.cli import generate_report

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation,gardienne,x,y\n'
B_GOALS = ''.join(f'{p},{m}:00,B,3,tir,but,,1,3,10\n' for p, m in [(1, 7), (2, 6), (3, 4)])
A_SHOTS = '1,6:30,A,7,tir,but,,1,3,10\n1,4:30,A,7,tir,arret,,1,3,10\n2,5:30,A,7,tir,hors_cadre,,,3,10\n'


def _text(html, ident):
    m = re.search(rf'<section id="{ident}".*?</section>', html, re.S)
    return re.sub(r'\s+', ' ', re.sub('<[^>]+>', ' ', m.group(0)))


def test_goals_only_team_zone_and_situation_tables():
    html, _ = generate_report(HEAD + B_GOALS + A_SHOTS)
    tirs = _text(html, 'tirs')
    assert '2-5 m axe 3/– –' in tirs and '2-5 m axe 1/3 33 %' in tirs
    sits = _text(html, 'situations')
    assert 'Jeu placé (6c6) 3/– –' in sits and 'Jeu placé (6c6) 1/3 33 %' in sits
    assert '100 %' not in tirs


def test_goals_only_match_tables():
    html, _ = generate_report(HEAD + B_GOALS)
    assert '100 %' not in _text(html, 'tirs') and '3/– –' in _text(html, 'situations')
