"""P2-1062 : séance de tirs au but arrêtée trop tôt ou prolongée après que le vainqueur était acquis.

World Aquatics (CR 2026, annexe 3 art. 1.4) : 5 tirs par équipe en alternance, la séance s'arrête dès qu'une équipe ne
peut plus être égalée ; ensuite mort subite par paire de tirs. Avant : « 3–2 après 4 tirs chacune » (séance incomplète)
ou un 6e tir codé après un 3–0 acquis n'étaient pas signalés.
"""
import random

from analytics.consistency import checks, shootout_decided
from analytics.events import compute, load_events

HEAD = 'periode,chrono,equipe,joueur,type,issue,situation,x,y,joueur2,video_s,note\n'
MATCH = '1,5:00,A,4,tir,but,,,,,,\n2,5:00,B,4,tir,but,,,,,,\n4,1:00,A,3,tir,arret,,,,,,\n'


def _issues(seance):
    text = HEAD + MATCH + ''.join(f'TAB,,{T},{j},tir,{i},,,,,,\n' for T, j, i in seance)
    ev, errors = load_events(text)
    assert not errors
    match = [e for e in ev if e['situation'] != 'tirs_au_but']
    so = [e for e in ev if e['situation'] == 'tirs_au_but']
    return [i for i in checks(match, shootout=so) if 'tirs au but' in i.lower()], compute(ev)['tirs_au_but']


def _alt(a, b):
    out = []
    for k in range(max(len(a), len(b))):
        if k < len(a):
            out.append(('A', str(k + 2), a[k]))
        if k < len(b):
            out.append(('B', str(k + 2), b[k]))
    return out


def test_rule():
    assert shootout_decided(3, 3, 3, 0)          # 3–0 après 3 tirs chacune
    assert not shootout_decided(3, 2, 3, 0)      # B peut encore arriver à 3
    assert not shootout_decided(4, 4, 3, 2)
    assert shootout_decided(5, 5, 4, 3)
    assert not shootout_decided(6, 5, 5, 5) and shootout_decided(6, 6, 6, 5)


def test_valid_shootouts_never_flagged():
    for seed in range(200):
        rng = random.Random(seed)
        seq, n, g = [], {'A': 0, 'B': 0}, {'A': 0, 'B': 0}
        order = rng.choice([('A', 'B'), ('B', 'A')])
        while not shootout_decided(n['A'], n['B'], g['A'], g['B']):
            T = order[len(seq) % 2]
            ok = rng.random() < 0.7
            n[T] += 1
            g[T] += ok
            seq.append((T, str((n[T] - 1) % 5 + 2), 'but' if ok else 'arret'))
        issues, so = _issues(seq)
        assert issues == [], (seed, seq, issues)
        assert so['vainqueur'] == ('A' if g['A'] > g['B'] else 'B')


def test_incomplete_shootout_flagged():
    issues, so = _issues(_alt(['but', 'but', 'arret', 'but'], ['but', 'arret', 'but', 'arret']))  # 3–2 après 4 tirs
    assert so['vainqueur'] == 'A'
    assert len(issues) == 1 and 'pas encore acquis' in issues[0]


def test_extra_throw_after_decision_flagged():
    issues, _ = _issues(_alt(['but', 'but', 'but', 'but'], ['arret', 'arret', 'arret']))  # acquis au 6e tir (3–0)
    assert len(issues) == 1 and '1 tir codé après le tir n° 6' in issues[0]


def test_grouped_by_team_not_judged_on_order():
    seq = [('A', str(j), 'but') for j in range(2, 5)] + [('B', str(j), 'arret') for j in range(2, 5)]  # 3–0 acquis
    assert _issues(seq)[0] == []


def test_goals_only_shootout_not_judged():
    assert _issues([('A', '2', 'but'), ('B', '2', 'but'), ('A', '3', 'but')])[0] == []
