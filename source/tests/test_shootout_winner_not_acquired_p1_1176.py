"""P1-1176 : séance de tirs au but codée 3–2 après 4 tirs par équipe. La cohérence disait « résultat pas encore acquis »
(l'équipe menée avait encore un tir pour égaliser) mais l'en-tête affirmait « vainqueur : Lyon ». Le vainqueur n'est
affirmé que s'il est acquis selon le règlement (5 tirs, puis mort subite par paire) ; séance codée avec ses seuls buts :
inchangé (nombre de tirs inconnu, P1-258)."""
import re

from analytics.cli import generate_report

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation,x,y,joueur2,video_s,note\n'
MATCH = ['1,7:00,A,5,tir,but,,,,,,', '2,6:00,B,4,tir,but,,,,,,']


def _report(shots):
    rows = MATCH + [f'5,0:00,{t},{i + 2},tir,{iss},tirs_au_but,,,,,' for i, (t, iss) in enumerate(shots)]
    html, errors = generate_report(HEAD + '\n'.join(rows) + '\n', team_names=('Lyon', 'Nice'))
    assert not errors
    banner = re.search(r'<p class="sub" id="tirsAuBut"[^>]*>(.*?)</p>', html, re.S).group(1)
    return banner, html


def _alt(a, b):
    out = []
    for x, y in zip(a, b):
        out += [('A', x), ('B', y)]
    return out


def test_three_two_after_four_shots_each_is_not_a_winner():
    banner, html = _report(_alt(['but', 'arret', 'but', 'but'], ['but', 'but', 'poteau', 'arret']))
    assert 'vainqueur : Lyon' not in banner
    assert 'Lyon en tête, vainqueur non acquis' in banner
    assert 'pas encore acquis' in html  # la cohérence le dit toujours


def test_decided_within_five_shots_keeps_winner():
    # 3–1 après 4 tirs chacune : Nice ne peut plus égaliser (1 + 1 < 3)
    banner, _ = _report(_alt(['but', 'but', 'but', 'arret'], ['but', 'arret', 'arret', 'arret']))
    assert 'vainqueur : Lyon' in banner and 'non acquis' not in banner


def test_full_five_and_sudden_death():
    five = _alt(['but'] * 5, ['but'] * 5)
    banner, _ = _report(five + [('A', 'but'), ('B', 'arret')])
    assert 'vainqueur : Lyon' in banner
    banner, _ = _report(five + [('A', 'arret'), ('B', 'but')])
    assert 'vainqueur : Nice' in banner
    banner, _ = _report(five + [('A', 'but'), ('B', 'but'), ('A', 'arret'), ('B', 'but')])
    assert 'vainqueur : Nice' in banner
    # mort subite : Lyon a marqué, Nice n'a pas encore tiré sa paire
    four = _alt(['but', 'but', 'arret', 'but', 'but'], ['but', 'poteau', 'but', 'but', 'but'])
    banner, _ = _report(four + [('A', 'but'), ('B', 'but'), ('A', 'but')])
    assert 'Lyon en tête, vainqueur non acquis' in banner


def test_goals_only_shootout_keeps_coded_winner():
    banner, _ = _report([('A', 'but'), ('B', 'but'), ('A', 'but')])
    assert 'vainqueur : Lyon' in banner
