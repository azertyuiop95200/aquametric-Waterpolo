"""P1-253 : buts seuls codés (pour une équipe ou pour le match) -> ni « Finition : +1,4 but » ni « choix de tir » calculés
sur une référence de zones faussée (100 % de réussite là où l'adversaire n'a que des buts), ni « 3 tirs » pour des buts."""
import re

from analytics.cli import generate_report

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation,gardienne,x,y\n'
B_GOALS = [(1, 7, 3, 3, 10), (1, 5, 4, 4, 9), (2, 6, 3, 6, 8), (3, 4, 5, 3, 11), (4, 2, 3, 9, 10)]
A_SHOTS = [(1, 6, 7, 'but', 3, 10), (1, 4, 4, 'arret', 5, 10), (2, 5, 7, 'hors_cadre', 7, 9), (3, 3, 7, 'arret', 3, 12),
           (4, 1, 4, 'but', 4, 10)]
MIXED = (HEAD + ''.join(f'{p},{m}:00,B,{j},tir,but,,1,{x},{y}\n' for p, m, j, x, y in B_GOALS)
         + ''.join(f'{p},{m}:30,A,{j},tir,{i},,1,{x},{y}\n' for p, m, j, i, x, y in A_SHOTS))


def _keys(html):
    m = re.search(r'id="cles".*?</section>', html, re.S).group(0)
    return re.sub('<[^>]+>', '', m.replace('</li>', '\n'))


def test_no_finishing_against_corrupted_reference():
    html, _ = generate_report(MIXED)
    keys = _keys(html)
    assert 'Finition de' not in keys
    assert 'Choix de tir de Équipe B' not in keys
    assert 'Choix de tir de Équipe A' in keys  # part des tirs de A à faible rendement : mesurée
    assert 'zone la plus utilisée : 2-5 m axe (3 buts)' in keys
    assert 'attendus à la réussite des deux équipes' not in html
    assert 'seuls les buts de l\'adversaire sont codés' in html


def test_full_coding_keeps_finishing():
    full = MIXED + ''.join(f'{p},{m}:10,B,3,tir,arret,,1,{x},{y}\n' for p, m, x, y in [(1, 3, 5, 10), (2, 2, 7, 9), (3, 1, 3, 12)])
    keys = _keys(generate_report(full)[0])
    assert 'Finition de Équipe A' in keys and 'Finition de Équipe B' in keys
