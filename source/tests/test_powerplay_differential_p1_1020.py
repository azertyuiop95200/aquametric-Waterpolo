"""P1-1020 / P2-1021 : essai différentiel des supériorités, infériorités, contre-attaques, transitions et du moment du tir.

Matchs tirés au hasard (graines fixes) : possessions, tirs, pertes, contre-attaques, exclusions (défensives, offensives,
simultanées, de fin de période jouées à la suivante), rebonds en supériorité, supériorité écoulée sans tir. Écrits sous
4 formes de codage, comparés à la vérité du tirage.
"""
import random, sys

from analytics.events import load_events, compute

CARRY = True
MISS = ['arret', 'hors_cadre', 'contre', 'poteau']


def clock(t_in_period):
    rem = 480 - t_in_period
    return f"{rem // 60}:{rem % 60:02d}"


def gen(rng):
    rows = []  # (periode, t_in_period, equipe, type, issue, situation, joueur)
    truth = {T: dict(ca=0, ca_buts=0, apres_perte=0, enc_apres_perte=0, sup_occ=0, sup_buts=0, buts=0, tirs=0, poss=0, bands={'0-10 s': [0, 0], '10-20 s': [0, 0], '20 s et plus': [0, 0]})
             for T in 'AB'}
    carry = None
    for p in range(1, 5):
        t = 0
        team = rng.choice('AB')
        if carry:
            # exclusion de fin de période précédente : supériorité jouée au début de celle-ci (sprint gagné par l'équipe en 6c5)
            team, O, rem = carry[0], ('B' if carry[0] == 'A' else 'A'), carry[1]
            rows.append((p, 0, team, 'possession', None, 'superiorite', ''))
            truth[team]['poss'] += 1
            q = len(rows) - 1
            d2 = rng.randint(2, min(8, rem))
            goal = rng.random() < 0.5
            rows.append((p, d2, team, 'tir', 'but' if goal else rng.choice(MISS), 'superiorite', str(rng.randint(2, 13))))
            rows[q] = rows[q][:4] + ('but' if goal else 'tir_rate',) + rows[q][5:]
            truth[team]['tirs'] += 1; truth[team]['buts'] += goal; truth[team]['sup_buts'] += goal
            truth[team]['bands']['0-10 s'][0] += 1; truth[team]['bands']['0-10 s'][1] += goal
            t = d2
            team = O
            carry = None
        while True:
            dur = rng.randint(6, 28)
            if t + dur + 40 > 480:
                truth['A'].pop('_pending_after_loss', None); truth['B'].pop('_pending_after_loss', None)
                if p < 4 and CARRY and rng.random() < 0.4:
                    O = 'B' if team == 'A' else 'A'
                    te = rng.randint(max(t + 2, 465), 476)
                    rows.append((p, te, O, 'exclusion', None, 'jeu_place', str(rng.randint(2, 13))))
                    truth[team]['sup_occ'] += 1
                    carry = (team, 20 - (480 - te))
                break
            O = 'B' if team == 'A' else 'A'
            rows.append((p, t, team, 'possession', None, 'jeu_place', ''))
            truth[team]['poss'] += 1
            after_loss = truth[team].pop('_pending_after_loss', False)
            pidx = len(rows) - 1
            out = rng.random()
            st = t + dur
            if out < 0.45:
                goal = rng.random() < 0.4
                rows.append((p, st, team, 'tir', 'but' if goal else rng.choice(MISS), 'jeu_place', str(rng.randint(2, 13))))
                rows[pidx] = rows[pidx][:4] + ('but' if goal else 'tir_rate',) + rows[pidx][5:]
                truth[team]['tirs'] += 1; truth[team]['buts'] += goal
                if after_loss:
                    truth[O]['enc_apres_perte'] += goal
                band = '0-10 s' if dur < 10 else '10-20 s' if dur < 20 else '20 s et plus'
                truth[team]['bands'][band][0] += 1; truth[team]['bands'][band][1] += goal
                t = st
                team = O
            elif out < 0.7:
                rows.append((p, st, team, 'perte', None, 'jeu_place', str(rng.randint(2, 13))))
                rows[pidx] = rows[pidx][:4] + ('perte',) + rows[pidx][5:]
                truth[team]['apres_perte'] += 1
                if rng.random() < 0.4:
                    # contre-attaque de l'adversaire
                    rows.append((p, st, O, 'possession', None, 'contre_attaque', ''))
                    truth[O]['poss'] += 1; truth[O]['ca'] += 1
                    q = len(rows) - 1
                    d2 = rng.randint(3, 8)
                    goal = rng.random() < 0.5
                    if rng.random() < 0.2:
                        rows.append((p, st + d2 - 1, O, 'tir', 'arret', 'contre_attaque', str(rng.randint(2, 13))))
                        truth[O]['tirs'] += 1
                        truth[O]['bands']['0-10 s'][0] += 1
                    rows.append((p, st + d2, O, 'tir', 'but' if goal else rng.choice(MISS), 'contre_attaque', str(rng.randint(2, 13))))
                    rows[q] = rows[q][:4] + ('but' if goal else 'tir_rate',) + rows[q][5:]
                    truth[O]['tirs'] += 1; truth[O]['buts'] += goal; truth[O]['ca_buts'] += goal
                    truth[team]['enc_apres_perte'] += goal
                    truth[O]['bands']['0-10 s'][0] += 1; truth[O]['bands']['0-10 s'][1] += goal
                    t = st + d2
                    continue
                t = st
                team = O
                truth[team]['_pending_after_loss'] = True
            else:
                kind = rng.random()
                offensive = kind < 0.12
                simult = 0.12 <= kind < 0.2
                if simult:
                    # exclusions simultanées : égalité numérique, possession continue pour l'attaque
                    rows.append((p, st, O, 'exclusion', None, 'jeu_place', str(rng.randint(2, 13))))
                    rows.append((p, st, team, 'exclusion', None, 'jeu_place', str(rng.randint(2, 13))))
                    d2 = rng.randint(1, max(1, 27 - dur))
                    goal = rng.random() < 0.3
                    rows.append((p, st + d2, team, 'tir', 'but' if goal else rng.choice(MISS), 'jeu_place', str(rng.randint(2, 13))))
                    rows[pidx] = rows[pidx][:4] + ('but' if goal else 'tir_rate',) + rows[pidx][5:]
                    truth[team]['tirs'] += 1; truth[team]['buts'] += goal
                    dd = dur + d2
                    band = '0-10 s' if dd < 10 else '10-20 s' if dd < 20 else '20 s et plus'
                    truth[team]['bands'][band][0] += 1; truth[team]['bands'][band][1] += goal
                    t = st + d2
                    team = O
                    continue
                if offensive:
                    # faute offensive avec exclusion : l'attaquante est exclue, l'adversaire attaque à 6 contre 5
                    rows.append((p, st, team, 'exclusion', None, 'jeu_place', str(rng.randint(2, 13))))
                    rows[pidx] = rows[pidx][:4] + ('perte',) + rows[pidx][5:]
                    team, O = O, team
                else:
                    rows.append((p, st, O, 'exclusion', None, 'jeu_place', str(rng.randint(2, 13))))
                    rows[pidx] = rows[pidx][:4] + ('exclusion_obtenue',) + rows[pidx][5:]
                truth[team]['sup_occ'] += 1
                rows.append((p, st, team, 'possession', None, 'superiorite', ''))
                truth[team]['poss'] += 1
                pidx = len(rows) - 1
                d2 = rng.randint(3, 18)
                r = rng.random()
                if r < 0.15:
                    # tir raté, rebond gardé, 2e tir dans la même supériorité
                    rows.append((p, st + d2 - 2 if d2 > 5 else st + 2, team, 'tir', rng.choice(['arret', 'poteau']), 'superiorite', str(rng.randint(2, 13))))
                    truth[team]['tirs'] += 1
                    dd = (d2 - 2 if d2 > 5 else 2)
                    band = '0-10 s' if dd < 10 else '10-20 s'
                    truth[team]['bands'][band][0] += 1
                    r = 0.1
                if r < 0.8:
                    goal = rng.random() < 0.5
                    rows.append((p, st + d2, team, 'tir', 'but' if goal else rng.choice(MISS), 'superiorite', str(rng.randint(2, 13))))
                    rows[pidx] = rows[pidx][:4] + ('but' if goal else 'tir_rate',) + rows[pidx][5:]
                    truth[team]['tirs'] += 1; truth[team]['buts'] += goal; truth[team]['sup_buts'] += goal
                    band = '0-10 s' if d2 < 10 else '10-20 s'
                    truth[team]['bands'][band][0] += 1; truth[team]['bands'][band][1] += goal
                elif r < 0.9:
                    # supériorité écoulée sans tir, l'attaque continue à égalité et tire après 20 s
                    d3 = d2 + rng.randint(6, 9) + (20 - d2 if d2 < 20 else 0)
                    goal = rng.random() < 0.3
                    rows.append((p, st + d3, team, 'tir', 'but' if goal else rng.choice(MISS), 'jeu_place', str(rng.randint(2, 13))))
                    rows[pidx] = rows[pidx][:4] + ('',) + rows[pidx][5:]
                    truth[team]['tirs'] += 1; truth[team]['buts'] += goal
                    band = '0-10 s' if d3 < 10 else '10-20 s' if d3 < 20 else '20 s et plus'
                    truth[team]['bands'][band][0] += 1; truth[team]['bands'][band][1] += goal
                    d2 = d3
                else:
                    rows.append((p, st + d2, team, 'perte', None, 'superiorite', str(rng.randint(2, 13))))
                    rows[pidx] = rows[pidx][:4] + ('perte',) + rows[pidx][5:]
                t = st + d2
                team = O
    for T in 'AB':
        truth[T]['apres_perte'] = truth[T]['enc_apres_perte'] = 0
    poss = [r for r in rows if r[3] == 'possession']
    for i, r in enumerate(poss[:-1]):
        n = poss[i + 1]
        if r[4] == 'perte' and n[0] == r[0] and n[2] != r[2]:
            truth[r[2]]['apres_perte'] += 1
            n2 = poss[i + 2] if i + 2 < len(poss) and poss[i + 2][0] == n[0] else None
            truth[r[2]]['enc_apres_perte'] += any(x[3] == 'tir' and x[4] == 'but' and x[2] == n[2] and x[0] == n[0]
                                                  and n[1] <= x[1] and (n2 is None or x[1] <= n2[1]) for x in rows)
    return rows, truth


def to_csv(rows, form):
    out = ['periode,chrono,equipe,joueur,type,issue,situation']
    for p, t, T, ty, iss, sit, j in rows:
        if form == 'sans_possessions' and ty == 'possession':
            continue
        if form == 'tirs_sans_situation' and ty == 'tir':
            sit = ''
        if form == 'possessions_sans_issue' and ty == 'possession':
            iss = ''
        if ty in ('perte', 'exclusion'):
            iss = ''
        out.append(f"{p},{clock(t)},{T},{j},{ty},{iss or ''},{sit if ty in ('tir', 'possession') else ''}")
    return '\n'.join(out) + '\n'


FORMS = ['complet', 'sans_possessions', 'tirs_sans_situation', 'possessions_sans_issue']


def check(seed, forms=FORMS):
    rng = random.Random(seed)
    rows, truth = gen(rng)
    bad = []
    for form in forms:
        ev, err = load_events(to_csv(rows, form))
        if err:
            bad.append((form, 'erreurs', err[:2]))
            continue
        S = compute(ev)
        for T in 'AB':
            O = 'B' if T == 'A' else 'A'
            E = S['equipes'][T]
            tr = truth[T]
            got = dict(buts=E['buts'], tirs=E['tirs'], sup_occ=E['sup_occasions'], inf_occ=E['inf_occasions'],
                       inf_conc=E['inf_buts_encaisses'],
                       sup_buts=None if E.get('sup_buts_inconnus') else E['sup_buts'])
            want = dict(buts=tr['buts'], tirs=tr['tirs'], sup_occ=tr['sup_occ'], inf_occ=truth[O]['sup_occ'],
                        inf_conc=truth[O]['sup_buts'], sup_buts=tr['sup_buts'])
            got['excl_obt'] = E['exclusions_obtenues']; want['excl_obt'] = sum(1 for r in rows if r[3] == 'exclusion' and r[2] == O)
            got['excl_com'] = E['exclusions_commises']; want['excl_com'] = sum(1 for r in rows if r[3] == 'exclusion' and r[2] == T)
            J = {k: v for k, v in S['joueuses'].items() if k[0] == T}
            got['j_buts'] = sum(v.get('buts', 0) for v in J.values()); want['j_buts'] = tr['buts']
            got['j_excl'] = sum(v.get('exclusion', 0) for v in J.values()); want['j_excl'] = want['excl_com']
            got['j_tirs'] = sum(v.get('tirs', 0) for v in J.values()); want['j_tirs'] = tr['tirs']
            got['plancher'] = (E['sup_occasions_plancher'], E['inf_occasions_plancher'], any(r.get('sup_occasions_plancher') for r in E['par_periode'].values())); want['plancher'] = (False, False, False)
            ae = S['apres_exclusion'][T]
            got['ae_excl'] = ae['exclusions']; want['ae_excl'] = tr['sup_occ']
            got['ca'] = E['contre_attaques']; want['ca'] = tr['ca']
            got['ca_buts'] = E['contre_attaques_buts']; want['ca_buts'] = tr['ca_buts']
            if form in ('complet', 'tirs_sans_situation'):
                trn = E['transitions']
                got['apres_perte'] = trn['possessions_adverses_apres_perte']; want['apres_perte'] = tr['apres_perte']
                got['enc_apres_perte'] = trn['buts_encaisses_apres_perte']; want['enc_apres_perte'] = tr['enc_apres_perte']
            if form != 'sans_possessions':
                got['poss'] = E['possessions']; want['poss'] = tr['poss']
                mt = E.get('moment_tir')
                if mt and form == 'complet':
                    gb = {k: [v['tirs'], v['buts']] for k, v in mt['tranches'].items()}
                    if gb != tr['bands'] or mt['non_rattaches']:
                        bad.append((form, T, 'moment_tir', gb, tr['bands'], mt['non_rattaches']))
            pp = E['par_periode']
            for k_pp, k_tot in (('exclusions_obtenues', 'exclusions_obtenues'), ('pertes', 'pertes'), ('possessions', 'possessions'), ('sup_occasions', 'sup_occasions'), ('sup_buts', 'sup_buts'), ('buts', 'buts'), ('tirs', 'tirs')):
                s = sum(r[k_pp] for r in pp.values())
                if s != E[k_tot]:
                    bad.append((form, T, 'somme_periodes', k_pp, s, E[k_tot]))
            for k in want:
                if got[k] != want[k]:
                    if form == 'tirs_sans_situation' and k == 'sup_buts' and got[k] is None:
                        continue
                    bad.append((form, T, k, got[k], want[k]))
    return bad



def test_differential_powerplay_and_possessions():
    failures = [b for seed in range(40) for b in check(seed)]
    assert not failures, failures[:5]
