"""P1-256 : « Moment du tir dans la possession » avec buts seuls codés pour une équipe (feuille de buteuses à côté
d'un codage complet) : plus de « 1/1 (100 %) » par tranche ni de verdict « tirs forcés » — « n/– »."""
import re

from analytics.cli import generate_report

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation,gardienne,x,y\n'


def _rows():
    rows = []
    # Équipe B : possessions codées, seuls ses buts (6) — tirs manqués inconnus.
    for i, (m, d) in enumerate([(7, 5), (6, 12), (5, 25), (4, 25), (3, 8), (2, 10)]):
        rows.append(f'1,{m}:{d + 5:02d},B,,possession,,,,,\n')
        rows.append(f'1,{m}:00,B,3,tir,but,,1,3,10\n')
    # Équipe A : tirs manqués codés, possessions codées.
    for m in (2, 1):
        rows.append(f'2,{m}:30,A,,possession,,,,,\n')
        rows.append(f'2,{m}:20,A,7,tir,arret,,1,3,10\n')
    rows.append('2,0:50,A,,possession,,,,,\n')
    rows.append('2,0:40,A,7,tir,but,,1,3,10\n')
    return ''.join(rows)


def _section(html):
    m = re.search(r'id="momentTir".*?</p>', html, re.S)
    return re.sub(r'\s+', ' ', re.sub('<[^>]+>', ' ', m.group(0)))


def test_goals_only_team_shot_timing_not_100_percent():
    html, _ = generate_report(HEAD + _rows())
    sec = _section(html)
    b_row = sec.split('Équipe B')[1]
    assert '(100 %)' not in b_row
    assert '/–' in b_row
    assert 'seuls les buts sont codés pour cette équipe' in sec
    # L'équipe A garde ses ratios mesurés.
    assert re.search(r'Équipe A [^B]*\d/\d \(\d+ %\)', sec)


def test_goals_only_team_no_forced_shot_verdict():
    html, _ = generate_report(HEAD + _rows())
    assert 'Équipe B prend' not in html


def test_complete_coding_unchanged():
    rows = _rows().replace('B,3,tir,but', 'B,3,tir,arret', 1)  # B a un tir manqué : tout redevient mesuré
    html, _ = generate_report(HEAD + rows)
    assert 'seuls les buts sont codés pour cette équipe' not in _section(html)
