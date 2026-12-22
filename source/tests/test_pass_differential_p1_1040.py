"""P1-1040 : essai différentiel des passes (réseau, plaque tournante, passes ratées / interceptées, passes décisives saisies
ou déduites, passes reçues), matchs tirés au hasard (graines fixes) écrits sous plusieurs formes de codage et comparés à
un comptage indépendant du tirage.
"""
import random
from collections import Counter, defaultdict

from analytics.events import load_events, compute
from analytics import advanced

MISS = ['arret', 'hors_cadre', 'contre', 'poteau']


def clock(t):
    rem = 480 - t
    return f"{rem // 60}:{rem % 60:02d}"


def gen(rng):
    """Lignes (periode, t, equipe, type, issue, situation, joueur, joueur2, assist_vraie_si_but, ecart_passe_but)."""
    rows = []
    for p in range(1, 5):
        t = 0
        team = rng.choice('AB')
        while t < 440:
            O = 'B' if team == 'A' else 'A'
            rows.append([p, t, team, 'possession', '', 'jeu_place', '', '', '', None])
            pidx = len(rows) - 1
            holder = str(rng.randint(2, 13))
            tt = t + rng.randint(1, 4)
            npass = rng.randint(0, 5)
            ended = False
            last_pass = None
            for _ in range(npass):
                if tt > t + 26:
                    break
                ok = rng.random() < 0.85
                to = str(rng.choice([c for c in range(2, 14) if str(c) != holder]))
                if ok:
                    rows.append([p, tt, team, 'passe', 'reussie', '', holder, to, '', None])
                    last_pass = (holder, tt)
                    holder = to
                    tt += rng.randint(1, 6)
                else:
                    recv = '' if rng.random() < 0.3 else to
                    rows.append([p, tt, team, 'passe', 'ratee', '', holder, recv, '', None])
                    if rng.random() < 0.5:
                        rows.append([p, tt, O, 'interception', '', '', str(rng.randint(2, 13)), '', '', None])
                    rows[pidx][4] = 'perte'
                    t = tt + 1
                    ended = True
                    break
            if ended:
                team = O
                continue
            pen = rng.random() < 0.05
            goal = rng.random() < (0.7 if pen else 0.4)
            iss = 'but' if goal else rng.choice(MISS)
            sit = 'penalty' if pen else 'jeu_place'
            assist = ''
            gap = None
            if last_pass and not pen and last_pass[0] != holder:
                gap = tt - last_pass[1]
                assist = last_pass[0] if goal and gap <= 5 else ''
                # passe plus ancienne que 5 s : la tireuse a joué seule, pas de passe décisive
            if pen:
                holder = str(rng.randint(2, 13))
            rows.append([p, tt, team, 'tir', iss, sit, holder, '', assist, gap])
            rows[pidx][4] = 'but' if goal else 'tir_rate'
            t = tt + (0 if goal else 1)
            team = O
    return rows


def truth(rows, with_assists):
    P = defaultdict(Counter)
    net = {T: Counter() for T in 'AB'}
    for p, t, T, ty, iss, sit, j, j2, a, gap in rows:
        if ty == 'passe':
            P[(T, j)]['passes'] += 1
            P[(T, j)]['passes_ok'] += iss == 'reussie'
            if iss == 'reussie':
                P[(T, j2)]['passes_recues'] += 1
                net[T][(j, j2)] += 1
        elif ty == 'tir' and iss == 'but' and a:
            P[(T, a)]['passes_dec'] += 1
    return P, net


def to_csv(rows, form):
    out = ['periode,chrono,equipe,joueur,type,issue,situation,joueur2']
    for p, t, T, ty, iss, sit, j, j2, a, gap in rows:
        if ty == 'tir':
            j2 = a if form in ('complet', 'diese') else ''
        if form == 'diese':
            j = f'#{j}' if j and ty == 'passe' else (j.zfill(2) if j else j)
            j2 = f'# {j2}' if j2 and ty == 'passe' else j2
        if form == 'sans_possessions' and ty == 'possession':
            continue
        out.append(f"{p},{clock(t)},{T},{j},{ty},{iss},{sit if ty in ('tir', 'possession') else ''},{j2}")
    return '\n'.join(out) + '\n'


FORMS = ['complet', 'sans_passeuse', 'sans_possessions', 'diese']


def check(seed, forms=FORMS):
    rows = gen(random.Random(seed))
    bad = []
    for form in forms:
        ev, err = load_events(to_csv(rows, form))
        if err:
            bad.append((seed, form, 'erreurs', err[:2]))
            continue
        S = compute(ev)
        Pt, net = truth(rows, True)
        for k in set(Pt) | {k for k in S['joueuses']}:
            got = S['joueuses'].get(k, {})
            for f in ('passes', 'passes_ok', 'passes_recues', 'passes_dec'):
                if got.get(f, 0) != Pt.get(k, Counter())[f]:
                    bad.append((seed, form, k, f, got.get(f, 0), Pt[k][f]))
        for T in 'AB':
            ps = S['equipes'][T]['passes']
            if dict(ps['reseau']) != dict(net[T]):
                bad.append((seed, form, T, 'reseau'))
            npass = sum(1 for r in rows if r[3] == 'passe' and r[2] == T)
            if ps['passes'] != npass or ps['reussies'] != sum(net[T].values()):
                bad.append((seed, form, T, 'totaux', ps['passes'], npass))
            inv = Counter()
            for (a, b), n in net[T].items():
                inv[a] += n
                inv[b] += n
            top = inv.most_common()
            hub = top[0][0] if top and (len(top) == 1 or top[0][1] > top[1][1]) else None
            if ps['plaque_tournante'] != hub:
                bad.append((seed, form, T, 'plaque', ps['plaque_tournante'], hub))
        # passeuses dans la chronologie des buts
        goals = [r for r in rows if r[3] == 'tir' and r[4] == 'but']
        tl = S['timeline']
        if len(tl) != len(goals):
            bad.append((seed, form, 'buts', len(tl), len(goals)))
        else:
            for g, x in zip(goals, tl):
                if (x['passeuse'] or '') != g[8]:
                    bad.append((seed, form, 'passeuse', g[0], g[1], x['passeuse'], g[8]))
    return bad


def test_pass_differential_random_matches():
    bad = []
    for seed in range(25):
        bad += check(seed)
    assert not bad, bad[:10]


def test_partial_network_is_said_p2_1041():
    from analytics.cli import generate_report
    html, _ = generate_report(to_csv(gen(random.Random(0)), 'complet'))
    assert html.count('Réseau dessiné : les 14 liaisons les plus utilisées sur ') == 2
    small = ('periode,chrono,equipe,joueur,type,issue,situation,joueur2\n'
             '1,7:50,A,3,passe,reussie,,5\n1,7:45,A,5,passe,reussie,,3\n1,7:40,A,3,tir,but,jeu_place,\n')
    html, _ = generate_report(small)
    assert 'reseauPartiel' not in html
