"""P1-1050 : essai différentiel des gardiennes (arrêts par gardienne, par situation, par zone, relances) et des exclusions
définitives (3e faute personnelle — exclusion ou penalty concédé —, brutalité) avec temps de jeu et +/-.

Matchs tirés au hasard (graines fixes) : titulaires entrées au début, changement de gardienne à un début de période,
tirs (dont penalties tirés à l'instant de la faute), exclusions, brutalités, remplaçante entrée 20 s après une exclusion
définitive (ou jamais). Écrits sous plusieurs formes de codage, comparés à la vérité du tirage.
"""
import random

from analytics.events import load_events, compute, fouls_by_player_period
from analytics.pool import Pool

PERIOD = 480
SITS = ['jeu_place', 'jeu_place', 'superiorite', 'contre_attaque', 'centre']
ISSUES = ['but', 'arret', 'arret', 'hors_cadre', 'contre', 'poteau']


def clock(t):
    rem = PERIOD - t
    return f"{rem // 60}:{rem % 60:02d}"


def other(T):
    return 'B' if T == 'A' else 'A'


def gen(rng):
    rows = []  # dict(p, t, equipe, joueur, type, issue, situation, x, y, joueur2, gardienne, note)
    pool = Pool()

    def row(**k):
        base = dict(issue='', situation='', x=None, y=None, joueur='', joueur2='', gardienne='', note='')
        base.update(k)
        rows.append(base)

    gk = {'A': '1', 'B': '1'}
    on = {T: {str(i) for i in range(1, 8)} for T in 'AB'}
    bench = {T: [str(i) for i in range(8, 13)] for T in 'AB'}  # 13 = gardienne remplaçante
    out_for_good = set()
    fouls = {}
    start = {}  # (T, j) -> temps absolu d'entrée
    played = {}
    pm = {}
    truth = dict(gk={}, sit={}, zone={}, relances={}, saves={'A': 0, 'B': 0}, on_target={'A': 0, 'B': 0},
                 definitive={}, buts={}, tirs={})
    for T in 'AB':
        for j in on[T]:
            row(p=1, t=0, equipe=T, joueur=j, type='entree')
            start[(T, j)] = 0
            pm[(T, j)] = 0
    gk_change = {T: (rng.randint(2, 4) if rng.random() < 0.4 else None) for T in 'AB'}
    pending_entry = []  # (t_abs, p, t, T, j)

    def leave(T, j, tabs):
        on[T].discard(j)
        played[(T, j)] = played.get((T, j), 0) + tabs - start.pop((T, j))

    for p in range(1, 5):
        base = (p - 1) * PERIOD
        for T in 'AB':
            if gk_change[T] == p:
                leave(T, gk[T], base)
                row(p=p, t=0, equipe=T, joueur=gk[T], type='sortie')
                gk[T] = '13'
                on[T].add('13'); start[(T, '13')] = base; pm.setdefault((T, '13'), 0)
                row(p=p, t=0, equipe=T, joueur='13', type='entree')
        t = rng.randint(5, 15)
        while t < PERIOD - 10:
            tabs = base + t
            for pe in [x for x in pending_entry if x[0] <= tabs]:
                pending_entry.remove(pe)
                _, pp, tt, T2, j2 = pe
                on[T2].add(j2); start[(T2, j2)] = pp * 0 + (pp - 1) * PERIOD + tt; pm.setdefault((T2, j2), 0)
                row(p=pp, t=tt, equipe=T2, joueur=j2, type='entree')
            T = rng.choice('AB')
            O = other(T)
            field = sorted(on[T] - {gk[T]})
            dfield = sorted(on[O] - {gk[O]})
            r = rng.random()
            if r < 0.12 and dfield:
                # faute de la défense : exclusion (parfois brutalité) ou penalty concédé
                d = rng.choice(dfield)
                pen = rng.random() < 0.3
                brut = not pen and rng.random() < 0.08
                row(p=p, t=t, equipe=O, joueur=d, type='penalty_concede' if pen else 'exclusion',
                    joueur2=rng.choice(field) if field else '', note='brutalité' if brut else '')
                if brut and rng.random() < 0.7:
                    # brutalité telle que lue par app_bridge (P2-92) : exclusion + penalty concédé, toutes deux notées,
                    # UNE faute personnelle (P1-1050)
                    row(p=p, t=t, equipe=O, joueur=d, type='penalty_concede', joueur2=rows[-1]['joueur2'], note='brutalité')
                    if rng.random() < 0.5:
                        rows[-1], rows[-2] = rows[-2], rows[-1]
                    pen = True
                fouls[(O, d)] = fouls.get((O, d), 0) + 1
                if fouls[(O, d)] == 3 or brut:
                    rows[-1]['definitive'] = True
                    truth['definitive'][(O, d)] = (p, PERIOD - t)
                    leave(O, d, tabs)
                    out_for_good.add((O, d))
                    if rng.random() < 0.6:
                        cands = [j for j in bench[O] if (O, j) not in out_for_good]
                        if cands:
                            j2 = cands[0]
                            bench[O].remove(j2)
                            te = t + (240 if brut else 20)
                            if te < PERIOD - 10:
                                pending_entry.append((base + te, p, te, O, j2))
                if pen and field:
                    if gk[O] == '1' and gk_change[O] is None and rng.random() < 0.3:
                        # gardienne remplaçante entrée pour le penalty (chrono arrêté, même instant que la faute)
                        gk_change[O] = 'penalty'
                        leave(O, '1', tabs)
                        row(p=p, t=t, equipe=O, joueur='1', type='sortie')
                        gk[O] = '13'
                        on[O].add('13'); start[(O, '13')] = tabs; pm.setdefault((O, '13'), 0)
                        row(p=p, t=t, equipe=O, joueur='13', type='entree')
                    shooter = rng.choice(field)
                    iss = rng.choice(['but', 'but', 'arret', 'hors_cadre', 'poteau'])
                    row(p=p, t=t, equipe=T, joueur=shooter, type='tir', issue=iss, situation='penalty',
                        gardienne=gk[O])
                    _shot(truth, T, O, shooter, gk[O], iss, 'penalty', None, pool, on, pm)
            elif r < 0.2:
                row(p=p, t=t, equipe=T, joueur=gk[T], type='relance', issue=rng.choice(['reussie', 'reussie', 'ratee']))
                rel = truth['relances'].setdefault((T, gk[T]), [0, 0])
                rel[0] += 1; rel[1] += rows[-1]['issue'] == 'reussie'
            elif field:
                shooter = rng.choice(field)
                iss = rng.choice(ISSUES)
                sit = rng.choice(SITS)
                x = y = None
                if rng.random() < 0.7:
                    x = round(rng.uniform(0.5, 11.0), 1); y = round(rng.uniform(1.0, 19.0), 1)
                row(p=p, t=t, equipe=T, joueur=shooter, type='tir', issue=iss, situation=sit, x=x, y=y, gardienne=gk[O])
                _shot(truth, T, O, shooter, gk[O], iss, sit, (x, y) if x is not None else None, pool, on, pm)
            t += rng.randint(8, 40)
    end = 4 * PERIOD
    for T in 'AB':
        for j in list(on[T]):
            leave(T, j, end)
    truth['played'] = played
    truth['pm'] = pm
    truth['fouls'] = fouls
    return rows, truth


def _shot(truth, T, O, shooter, g, iss, sit, xy, pool, on, pm):
    truth['tirs'][(T, shooter)] = truth['tirs'].get((T, shooter), 0) + 1
    if iss == 'but':
        truth['buts'][(T, shooter)] = truth['buts'].get((T, shooter), 0) + 1
        for TT in 'AB':
            for j in on[TT]:
                pm[(TT, j)] = pm.get((TT, j), 0) + (1 if TT == T else -1)
    if iss in ('but', 'arret'):
        truth['on_target'][O] += 1
        truth['saves'][O] += iss == 'arret'
        k = (O, g)
        c = truth['gk'].setdefault(k, [0, 0, 0])
        c[0] += 1; c[1] += iss == 'arret'; c[2] += iss == 'but'
        s = truth['sit'].setdefault(k, {}).setdefault(sit, [0, 0])
        s[0] += 1; s[1] += iss == 'arret'
        if xy and sit != 'penalty':
            z = truth['zone'].setdefault(k, {}).setdefault(pool.shot_zone(xy[0], xy[1], 'gauche'), [0, 0])
            z[0] += 1; z[1] += iss == 'arret'


def to_csv(rows, form, rng):
    rows = list(rows)
    if form == 'lignes_melangees':
        # ordre du fichier sans valeur : seul l'instant compte (penalty et faute au même instant gardés dans l'ordre)
        idx = list(range(len(rows)))
        rng.shuffle(idx)
        groups = {}
        for i in idx:
            r = rows[i]
            groups.setdefault((r['p'], r['t']), []).append(i)
        order = []
        for key in sorted(groups, key=lambda k: rng.random()):
            order.extend(sorted(groups[key]))
        rows = [rows[i] for i in order]
    if form == 'faute_apres_tir':
        # penalty : la ligne du tir écrite AVANT celle de la faute (même instant)
        rows = list(rows)
        for i in range(len(rows) - 1):
            a, b = rows[i], rows[i + 1]
            if a['type'] == 'penalty_concede' and b['type'] == 'tir' and (a['p'], a['t']) == (b['p'], b['t']):
                rows[i], rows[i + 1] = b, a
    if form == 'sortie_codee':
        # l'exclue définitive a aussi sa ligne « sortie » au même instant
        rows = [x for r in rows for x in ([r, dict(r, type='sortie', issue='', joueur2='', note='')]
                                          if r.get('definitive') else [r])]
    out = ['periode,chrono,equipe,joueur,type,issue,situation,x,y,joueur2,gardienne,note']
    for r in rows:
        x = '' if r['x'] is None or form == 'sans_positions' else r['x']
        y = '' if r['y'] is None or form == 'sans_positions' else r['y']
        out.append(','.join(str(v) for v in (r['p'], clock(r['t']), r['equipe'], r['joueur'], r['type'], r['issue'],
                                              r['situation'], x, y, r['joueur2'], r['gardienne'], r['note'])))
    return '\n'.join(out) + '\n'


FORMS = ['complet', 'sans_positions', 'lignes_melangees', 'faute_apres_tir', 'sortie_codee']


def check(seed, forms=FORMS):
    rng = random.Random(seed)
    rows, truth = gen(rng)
    bad = []
    for form in forms:
        ev, err = load_events(to_csv(rows, form, random.Random(seed + 1000)))
        if err:
            bad.append((form, 'erreurs', err[:2]))
            continue
        S = compute(ev)
        J = S['joueuses']
        for T in 'AB':
            E = S['equipes'][T]
            if E['arrets'] != truth['saves'][T]:
                bad.append((form, T, 'arrets', E['arrets'], truth['saves'][T]))
        got_gk = {k: [v['gk_cadres'], v['gk_arrets'], v['gk_buts']] for k, v in J.items() if v.get('gk_cadres')}
        if got_gk != truth['gk']:
            bad.append((form, 'gk', got_gk, truth['gk']))
        got_sit = {k: {s: [c['cadres'], c['arrets']] for s, c in v.items()} for k, v in S.get('gardiennes_situation', {}).items()}
        if got_sit != truth['sit']:
            bad.append((form, 'gk_situation', got_sit, truth['sit']))
        got_zone = {k: {s: [c['cadres'], c['arrets']] for s, c in v.items()} for k, v in S.get('gardiennes_zone', {}).items()}
        want_zone = truth['zone'] if form != 'sans_positions' else {}
        if got_zone != want_zone:
            bad.append((form, 'gk_zone', got_zone, want_zone))
        got_rel = {k: [v['relances'], v['relances_ok']] for k, v in J.items() if v.get('relances')}
        if got_rel != truth['relances']:
            bad.append((form, 'relances', got_rel, truth['relances']))
        got_b = {k: v['buts'] for k, v in J.items() if v.get('buts')}
        if got_b != truth['buts']:
            bad.append((form, 'buts', got_b, truth['buts']))
        got_t = {k: v['tirs'] for k, v in J.items() if v.get('tirs')}
        if got_t != truth['tirs']:
            bad.append((form, 'tirs', got_t, truth['tirs']))
        got_f = {k: v['fautes_perso'] for k, v in J.items() if v.get('fautes_perso')}
        if got_f != truth['fouls']:
            bad.append((form, 'fautes_perso', got_f, truth['fouls']))
        fp = fouls_by_player_period(ev)
        got_def = {k: v['definitive'] for k, v in fp.items() if v['definitive']}
        want_def = {k: (p, rem) for k, (p, rem) in truth['definitive'].items()}
        if got_def != want_def:
            bad.append((form, 'definitive', got_def, want_def))
        n_def = sum(1 for f in S['fautes_graves'] if f['definitive'])
        if n_def != len(truth['definitive']):
            bad.append((form, 'fautes_graves_definitives', n_def, len(truth['definitive'])))
        got_min = {k: round(v['minutes'] * 60) for k, v in J.items() if v.get('minutes') is not None}
        want_min = {k: v for k, v in truth['played'].items()}
        if got_min != want_min:
            diff = {k: (got_min.get(k), want_min.get(k)) for k in set(got_min) | set(want_min) if got_min.get(k) != want_min.get(k)}
            bad.append((form, 'minutes', diff))
        got_pm = {k: v['plus_moins'] for k, v in J.items() if v.get('plus_moins') is not None}
        if got_pm != truth['pm']:
            diff = {k: (got_pm.get(k), truth['pm'].get(k)) for k in set(got_pm) | set(truth['pm']) if got_pm.get(k) != truth['pm'].get(k)}
            bad.append((form, 'plus_moins', diff))
    return bad


def test_differential_goalkeepers_and_definitive_exclusions():
    failures = [b for seed in range(60) for b in check(seed)]
    assert not failures, failures[:3]


if __name__ == '__main__':
    import sys
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 200
    fails = [(s, b) for s in range(n) for b in check(s)]
    print(len(fails), 'écarts sur', n, 'matchs')
    for f in fails[:12]:
        print(f)


BRUTALITY_AFTER_ONE_FOUL = '''periode,chrono,equipe,joueur,type,issue,situation,joueur2,note
1,8:00,B,5,entree,,,,
1,6:00,B,5,exclusion,,,3,
1,5:00,B,5,exclusion,,,3,brutalité
1,5:00,B,5,penalty_concede,,,3,brutalité
1,5:00,A,3,tir,but,penalty,,
1,4:00,A,4,tir,arret,jeu_place,,
'''


def test_brutality_is_one_personal_foul():
    from analytics import consistency
    from analytics.cli import generate_report
    ev, err = load_events(BRUTALITY_AFTER_ONE_FOUL)
    assert not err
    S = compute(ev)
    assert S['joueuses'][('B', '5')]['fautes_perso'] == 2
    assert [f['definitive'] for f in S['fautes_graves']] == [False, True, False]
    assert S['joueuses'][('B', '5')]['minutes'] == 3.0
    assert fouls_by_player_period(ev)[('B', '5')]['definitive'] == (1, 300.0)
    assert consistency.personal_fouls(ev)[('B', '5')] == {'fautes': 2, 'definitive': None}
    # l'exclusion et le penalty de la brutalité restent comptés chacun dans leur colonne
    assert S['equipes']['B']['exclusions_commises'] == 2 and S['equipes']['B']['penalties_concedes'] == 1
    html, errors = generate_report(BRUTALITY_AFTER_ONE_FOUL)
    assert not errors
    assert 'exclue pour le reste du match (3e faute personnelle)' not in html
    assert 'exclue pour le reste du match' in html
    assert '<b>3</b>' not in html and '<b>2</b> ⛔' in html  # 2 fautes, exclue (brutalité)
