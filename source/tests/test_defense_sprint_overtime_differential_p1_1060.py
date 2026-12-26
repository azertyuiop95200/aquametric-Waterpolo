"""P1-1060 : essai différentiel des contres, interceptions et sprints (équipe, période, joueuse), avec prolongations.

Matchs tirés au hasard (graines fixes) : sprint d'engagement à chaque période (prolongations comprises), interceptions
(avec la perte adverse codée ou non), tirs contrés codés de plusieurs façons, buts, remplacements, prolongations de durée
réglée ou non. Écrits sous plusieurs formes de codage, comparés à la vérité du tirage.
"""
import random

from analytics.events import load_events, compute

FORMS = ('complet', 'tirs_seuls', 'lignes_seules', 'melange', 'desordre')


def other(T):
    return 'B' if T == 'A' else 'A'


def gen(rng, form):
    ot_len = rng.choice([None, 180, 240])  # None = durée des prolongations non réglée -> 8 min (period_s)
    n_periods = 4 + (2 if rng.random() < 0.5 else 0)
    plen = {p: (ot_len or 480) if p >= 5 else 480 for p in range(1, n_periods + 1)}
    block_mode = {p: (form if form in ('complet', 'tirs_seuls', 'lignes_seules')
                      else rng.choice(['complet', 'tirs_seuls', 'lignes_seules'])) for p in plen}
    rows = []
    truth = dict(contres={}, interceptions={}, sprints={}, buts={}, pertes={}, joueuse={}, minutes={}, pm={})

    def add(key, T, p, n=1):
        truth[key][(T, p)] = truth[key].get((T, p), 0) + n

    def padd(T, j, key):
        d = truth['joueuse'].setdefault((T, j), {})
        d[key] = d.get(key, 0) + 1

    def row(p, t, T, j, typ, issue='', j2=''):
        rows.append((p, t, T, j, typ, issue, j2))

    on = {T: {str(i) for i in range(1, 8)} for T in 'AB'}
    bench = {T: [str(i) for i in range(8, 13)] for T in 'AB'}
    start = {}
    played = {}
    pm = {}
    abs0 = {p: sum(plen[q] for q in range(1, p)) for p in plen}
    for T in 'AB':
        for j in sorted(on[T]):
            row(1, 0, T, j, 'entree')
            start[(T, j)] = 0
            pm[(T, j)] = 0
    def score(T):
        return sum(v for (TT, _), v in truth['buts'].items() if TT == T)

    def goal(p, t, T):
        row(p, t, T, rng.choice(sorted(on[T] - {'1'})), 'tir', 'but')
        add('buts', T, p)
        for k in [k for k in start if k[0] == T]:
            pm[k] += 1
        for k in [k for k in start if k[0] == other(T)]:
            pm[k] -= 1

    for p in plen:
        L = plen[p]
        T0 = rng.choice('AB')
        sj = rng.choice(sorted(on[T0] - {'1'}))
        row(p, 0, T0, sj, 'sprint')
        add('sprints', T0, p)
        padd(T0, sj, 'sprint')
        t = rng.randint(4, 12)
        while t < (L - 140 if p == 4 and n_periods > 4 else L - 6):
            T = rng.choice('AB')
            O = other(T)
            field = sorted(on[T] - {'1'})
            dfield = sorted(on[O] - {'1'})
            r = rng.random()
            if r < 0.06 and bench[T]:  # remplacement
                out = rng.choice(field)
                inn = bench[T].pop(0)
                bench[T].append(out)
                on[T].discard(out)
                played[(T, out)] = played.get((T, out), 0) + abs0[p] + t - start.pop((T, out))
                on[T].add(inn)
                start[(T, inn)] = abs0[p] + t
                pm.setdefault((T, inn), 0)
                row(p, t, T, out, 'sortie')
                row(p, t, T, inn, 'entree')
            elif r < 0.30:  # interception par T (perte de O)
                j = rng.choice(field)
                loser = rng.choice(dfield)
                row(p, t, T, j, 'interception')
                add('interceptions', T, p)
                padd(T, j, 'interception')
                add('pertes', O, p)
                if form != 'desordre' or rng.random() < 0.5:
                    row(p, t, O, loser, 'perte')
                    padd(O, loser, 'perte')
                else:
                    # perte non codée : la vérité « pertes » n'est plus mesurable ; on la retire du contrôle
                    truth['pertes'][(O, p)] = None if truth['pertes'].get((O, p)) is None else truth['pertes'][(O, p)] - 1
                    truth.setdefault('pertes_non_codees', set()).add((O, p))
            elif r < 0.55:  # tir contré par O
                shooter = rng.choice(field)
                blocker = rng.choice(dfield)
                add('contres', O, p)
                mode = block_mode[p]
                if mode in ('complet', 'tirs_seuls'):
                    row(p, t, T, shooter, 'tir', 'contre')
                if mode in ('complet', 'lignes_seules'):
                    row(p, t, O, blocker, 'contre')
                    padd(O, blocker, 'contre')
            else:  # tir conclu
                issue = rng.choice(['but', 'but', 'arret', 'hors_cadre', 'poteau'])
                if issue == 'but':
                    goal(p, t, T)
                else:
                    row(p, t, T, rng.choice(field), 'tir', issue)
            t += rng.randint(6, 40)
        if p == 4 and n_periods > 4:  # prolongations seulement après une égalité : buts égalisateurs en fin de P4
            for k in range(abs(score('A') - score('B'))):
                T = 'A' if score('A') < score('B') else 'B'
                goal(p, L - 130 + 12 * k, T)
    end = abs0[n_periods] + plen[n_periods]
    for k, s0 in start.items():
        played[k] = played.get(k, 0) + end - s0
    truth['minutes'] = played
    truth['pm'] = pm
    if form == 'desordre':
        rng.shuffle(rows)

    def clock(p, t):
        rem = plen[p] - t
        return f'{rem // 60}:{rem % 60:02d}'

    lines = ['periode,chrono,equipe,joueur,type,issue,situation,x,y,joueur2,video_s,note']
    for p, t, T, j, typ, issue, j2 in rows:
        lines.append(f'{p},{clock(p, t)},{T},{j},{typ},{issue},,,,{j2},,')
    return '\n'.join(lines) + '\n', truth, ot_len, n_periods


def check(seed, form):
    rng = random.Random(seed * 31 + FORMS.index(form))
    text, truth, ot_len, n_periods = gen(rng, form)
    events, errors = load_events(text, 480, ot_len)
    assert not errors, errors[:3]
    S = compute(events)
    errs = []
    for T in 'AB':
        E = S['equipes'][T]
        for key, skey in (('contres', 'contres'), ('interceptions', 'interceptions'), ('sprints', 'sprints')):
            want = sum(v for (TT, p), v in truth[key].items() if TT == T)
            if E[skey] != want:
                errs.append(f'{T} {skey} {E[skey]} != {want}')
        for p in range(1, n_periods + 1):
            if E['buts_periode'].get(p, 0) != truth['buts'].get((T, p), 0):
                errs.append(f'{T} buts P{p} {E["buts_periode"].get(p)} != {truth["buts"].get((T, p), 0)}')
            row = E['par_periode'].get(p, {})
            if row.get('buts', 0) != truth['buts'].get((T, p), 0):
                errs.append(f'{T} par_periode P{p} buts {row.get("buts")}')
        if E['buts'] != sum(v for (TT, p), v in truth['buts'].items() if TT == T):
            errs.append(f'{T} buts {E["buts"]}')
        if 'pertes_non_codees' not in truth:
            want = sum(v for (TT, p), v in truth['pertes'].items() if TT == T)
            if E['pertes'] != want:
                errs.append(f'{T} pertes {E["pertes"]} != {want}')
    for k, d in truth['joueuse'].items():
        J = S['joueuses'].get(k, {})
        for key, v in d.items():
            if J.get(key, 0) != v:
                errs.append(f'{k} {key} {J.get(key)} != {v}')
    for k, sec in truth['minutes'].items():
        J = S['joueuses'].get(k)
        if J is None or J.get('minutes') is None or abs(J['minutes'] * 60 - sec) > 1e-6:
            errs.append(f'{k} minutes {J and J.get("minutes")} != {sec / 60}')
        elif J.get('plus_moins', J.get('pm')) != truth['pm'][k]:
            errs.append(f'{k} +/- {J.get("plus_moins", J.get("pm"))} != {truth["pm"][k]}')
    return errs


def test_defense_sprint_overtime_differential():
    bad = {}
    for seed in range(40):
        for form in FORMS:
            errs = check(seed, form)
            if errs:
                bad[(seed, form)] = errs[:4]
    assert not bad, list(bad.items())[:5]
