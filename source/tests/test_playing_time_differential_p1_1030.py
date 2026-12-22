"""P1-1030 : essai différentiel du temps de jeu et du +/- (entrées, sorties, changements à l'instant d'un but, 3e faute
personnelle remplacée 20 s plus tard, titulaires recodés à chaque période, sorties/entrées aux bornes des périodes).

Matchs tirés au hasard (graines fixes), vérité calculée par le générateur, comparée à compute. Avant le correctif,
une remplaçante entrée au même instant que SON but (codé à la même seconde) n'avait pas ce but dans son +/-.
"""
import random

from analytics.events import load_events, compute, lineup_order


def clock(t):
    r = 480 - t
    return f"{r // 60}:{r % 60:02d}"

def gen(rng, form):
    rows = []  # (p, t, team, type, issue, joueur, order)
    on = {T: set(range(1, 8)) for T in 'AB'}
    bench = {T: set(range(8, 14)) for T in 'AB'}
    sec = {}; pm = {}; start = {}
    fouls = {}
    for T in 'AB':
        for j in on[T]:
            rows.append((1, 0, T, 'entree', '', j)); start[(T, j)] = 0; pm[(T, j)] = 0
    def out(T, j, t):
        sec[(T, j)] = sec.get((T, j), 0) + t - start.pop((T, j)); on[T].discard(j); bench[T].add(j)
    def inn(T, j, t):
        start[(T, j)] = t; on[T].add(j); bench[T].discard(j); pm.setdefault((T, j), 0)
    for p in range(1, 5):
        base = (p - 1) * 480
        if p > 1 and form == 'recode':
            for T in 'AB':
                for j in sorted(on[T]):
                    rows.append((p, 0, T, 'entree', '', j))
        times = sorted(rng.sample(range(5, 476), 14))
        for t in times:
            T = rng.choice('AB'); O = 'B' if T == 'A' else 'A'
            r = rng.random()
            live = {j for j in on[T] if start[(T, j)] <= base + t} - {1}
            if r < 0.4:
                scorer = rng.choice(sorted(live))
                rows.append((p, t, T, 'tir', 'but', scorer))
                for (tm, j), s0 in list(start.items()):
                    # entrée au même instant que le but : comptée seulement pour la buteuse (P1-1030 ; sinon actions d'abord, P1-213)
                    if s0 < base + t or (tm, j) == (T, scorer):
                        pm[(tm, j)] += 1 if tm == T else -1
                if rng.random() < 0.4:  # changement à l'instant du but
                    a = rng.choice(sorted(j for j in live if start[(T, j)] < base + t)); b = rng.choice(sorted(bench[T]))
                    pair = [(p, t, T, 'sortie', '', a), (p, t, T, 'entree', '', b)]
                    if rng.random() < 0.5: pair.reverse()
                    rows += pair
                    out(T, a, base + t); inn(T, b, base + t)
            elif r < 0.75:
                a = rng.choice(sorted(j for j in live if start[(T, j)] < base + t)); b = rng.choice(sorted(bench[T]))
                pair = [(p, t, T, 'sortie', '', a), (p, t, T, 'entree', '', b)]
                if rng.random() < 0.5: pair.reverse()
                rows += pair
                out(T, a, base + t); inn(T, b, base + t)
            else:
                j = rng.choice(sorted(live))
                rows.append((p, t, T, 'exclusion', '', j))
                fouls[(T, j)] = fouls.get((T, j), 0) + 1
                if fouls[(T, j)] == 3:
                    out(T, j, base + t)
                    b = rng.choice(sorted(bench[T] - {j}))
                    t2 = min(t + 20, 479)
                    rows.append((p, t2, T, 'entree', '', b)); inn(T, b, base + t2)
        if form == 'fin_periode':
            for T in 'AB':
                for j in sorted(on[T]):
                    rows.append((p, 480, T, 'sortie', '', j))
                    if p < 4: rows.append((p + 1, 0, T, 'entree', '', j))
    for k in list(start):
        sec[k] = sec.get(k, 0) + 4 * 480 - start[k]
    rows.sort(key=lambda r: (r[0], r[1]))  # stable
    return rows, sec, pm

def csv(rows):
    o = ['periode,chrono,equipe,joueur,type,issue']
    for p, t, T, ty, iss, j in rows:
        o.append(f"{p},{clock(t)},{T},{j},{ty},{iss}")
    return '\n'.join(o) + '\n'

def check(seed, form):
    rows, sec, pm = gen(random.Random(seed), form)
    ev, err = load_events(csv(rows))
    assert not err, err[:3]
    S = compute(ev)
    diffs = []
    for k in set(sec) | set(pm):
        got = S['joueuses'].get((k[0], str(k[1])), {})
        gm, gp = got.get('minutes'), got.get('plus_moins')
        if gm is None or abs(gm * 60 - sec.get(k, 0)) > 0.5 or gp != pm.get(k):
            diffs.append((form, seed, k, gm and round(gm * 60), sec.get(k), gp, pm.get(k)))
    return diffs


def test_differential_playing_time_and_plus_minus():
    bad = [d for form in ('simple', 'recode', 'fin_periode') for seed in range(200) for d in check(seed, form)]
    assert not bad, bad[:5]


def _ev(text):
    ev, err = load_events('periode,chrono,equipe,joueur,type,issue\n' + text)
    assert not err, err
    return ev


def test_scorer_entering_at_her_goal_instant_counts_it():
    ev = _ev('1,8:00,A,5,entree,\n1,8:00,A,1,entree,\n1,8:00,B,4,entree,\n'
             '1,5:00,A,9,entree,\n1,5:00,A,5,sortie,\n1,5:00,A,9,tir,but\n')
    S = compute(ev)
    assert S['joueuses'][('A', '9')]['plus_moins'] == 1
    assert S['joueuses'][('A', '5')]['plus_moins'] == 0  # changement : la sortante n'était plus dans l'eau
    assert S['joueuses'][('B', '4')]['plus_moins'] == -1


def test_goal_then_unrelated_substitution_keeps_actions_first():
    ev = _ev('1,8:00,A,5,entree,\n1,8:00,A,6,entree,\n1,5:00,A,9,entree,\n1,5:00,A,5,sortie,\n1,5:00,A,6,tir,but\n')
    order = [(e['type'], e['joueur']) for e in lineup_order(ev)]
    assert order.index(('tir', '6')) < order.index(('sortie', '5')) < order.index(('entree', '9'))
    S = compute(ev)
    assert S['joueuses'][('A', '5')]['plus_moins'] == 1 and S['joueuses'][('A', '9')]['plus_moins'] == 0
