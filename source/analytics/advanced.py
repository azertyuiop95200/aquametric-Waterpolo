"""Indicateurs complémentaires : passes et réseau, duels, relances, fautes, transitions,
découpage par période, choix de tir, couverture des 12 familles statistiques.
"""
from collections import Counter, defaultdict

from analytics.pool import SHOT_ZONES


def per_period_max(*groups, cap=None):
    """Somme, période par période, du plus grand des comptes d'une même action codée de plusieurs façons (ex. ligne
    « perte » ET issue de possession « perte »). Chaque compte d'une période est un minimum sûr du nombre réel : leur
    maximum aussi, et la somme des périodes reste juste quand le codage change de façon d'une période à l'autre
    (avant : maximum sur le match entier -> total d'équipe inférieur à la somme de « Dynamique par période », P1-86)."""
    by = defaultdict(lambda: [0] * len(groups))
    for i, g in enumerate(groups):
        for e in g:
            by[e['periode']][i] += 1
    if cap is None:
        return sum(max(c) for c in by.values())
    # P1-154 : buts d'une situation (supériorité, contre-attaque…) comptés aussi depuis les possessions terminées par
    # un but -> jamais plus, dans une période, que les buts du score retenu (tirs « but ») de cette période ; avant,
    # une possession « but » sans tir « but » donnait « 4 buts en supériorité » pour 3 buts marqués.
    return sum(min(max(c), cap.get(p, 0)) for p, c in by.items())


def per_period_occasions(coded, fallback, *goal_groups):
    """Occasions (supériorités, infériorités) période par période : lignes « coded » de la période (possessions 6c5) si
    elle en a, sinon lignes « fallback » (exclusions), jamais moins que les buts de la période (plus grand compte des
    groupes de buts). Total = somme des périodes, comme « Dynamique par période » : avant, le total du match prenait les
    possessions 6c5 du match entier dès qu'une seule période en avait, et ignorait les exclusions des périodes codées
    autrement (1/2 supériorités au total, 0/2 + 1/3 par période, P1-127)."""
    by = defaultdict(lambda: [0, 0])
    for i, g in enumerate((coded, fallback)):
        for e in g:
            by[e['periode']][i] += 1
    goals = defaultdict(lambda: [0] * len(goal_groups))
    for i, g in enumerate(goal_groups):
        for e in g:
            goals[e['periode']][i] += 1
    return sum(max(by[p][0] or by[p][1], max(goals[p]) if p in goals else 0) for p in set(by) | set(goals))


def occasions_floored(coded, fallback, *goal_groups):
    """P1-259 : une période au moins a plus de buts que d'occasions codées (possessions 6c5, sinon exclusions) : le
    compte de ``per_period_occasions`` y est relevé au nombre de buts, c'est un PLANCHER (exclusions non codées) et le
    pourcentage qui en découle (« 4/4 = 100 % ») n'est pas mesuré."""
    by = defaultdict(lambda: [0, 0])
    for i, g in enumerate((coded, fallback)):
        for e in g:
            by[e['periode']][i] += 1
    goals = defaultdict(lambda: [0] * len(goal_groups))
    for i, g in enumerate(goal_groups):
        for e in g:
            goals[e['periode']][i] += 1
    return any(max(goals[p]) > (by[p][0] or by[p][1]) for p in goals)


BRUTALITY_WINDOW_S = 242  # brutalité : 4 min de jeu effectif en infériorité (+2 s de saisie), cf. consistency


def floor_from_brutality(coded, fallback, *goal_groups):
    """P1-272 : le plancher de ``occasions_floored`` s'explique-t-il entièrement par une brutalité ? Une brutalité
    (exclusion notée « brutalité », P2-92) donne 4 min de supériorité qu'un but n'interrompt pas : plusieurs buts en
    supériorité pour UNE exclusion codée sont alors normaux, pas une exclusion oubliée. Vrai seulement si chaque période
    relevée n'a aucune possession 6c5 codée et que son excédent de buts tient dans les fenêtres de 4 min des brutalités
    (premier but de la fenêtre déjà couvert par l'exclusion de sa période). Le compte reste un plancher (les attaques
    en surnombre ratées de ces 4 min ne sont pas codées) : seule la raison affichée change."""
    by = defaultdict(lambda: [0, 0])
    for i, g in enumerate((coded, fallback)):
        for e in g:
            by[e['periode']][i] += 1
    goals = defaultdict(lambda: [0] * len(goal_groups))
    for i, g in enumerate(goal_groups):
        for e in g:
            goals[e['periode']][i] += 1
    floored = [p for p in goals if max(goals[p]) > (by[p][0] or by[p][1])]
    if not floored:
        return False
    brut = [x for x in fallback if (x.get('note') or '').strip().lower().startswith('brutalité')
            and isinstance(x.get('t'), (int, float))]
    for p in floored:
        if by[p][0]:
            return False  # possessions 6c5 codées dans la période : il en manque, raison générique
        explained = 0
        for x in brut:
            inside = max((sum(1 for e in g if e['periode'] == p and isinstance(e.get('t'), (int, float))
                              and 0 <= e['t'] - x['t'] <= BRUTALITY_WINDOW_S) for g in goal_groups), default=0)
            explained += max(0, inside - (1 if x['periode'] == p else 0))
        if max(goals[p]) - by[p][1] > explained:
            return False
    return True


def _pct(a, b):
    return 100.0 * a / b if b else None


def _other(t):
    return 'B' if t == 'A' else 'A'


def passing(events, team):
    ps = [e for e in events if e['type'] == 'passe' and e['equipe'] == team]
    ok = [e for e in ps if e['issue'] == 'reussie']
    net = Counter((e['joueur'], e['joueur2']) for e in ok if e['joueur'] and e['joueur2'])
    by_player = defaultdict(lambda: Counter())
    for e in ps:
        if e['joueur']:
            by_player[e['joueur']]['passes'] += 1
            by_player[e['joueur']]['reussies'] += e['issue'] == 'reussie'
        if e['joueur2'] and e['issue'] == 'reussie':
            by_player[e['joueur2']]['recues'] += 1
    # P1-166 : plaque tournante = joueuse la plus impliquée dans les passes RÉUSSIES (données + reçues), seulement si
    # elle devance strictement les autres : passes toutes ratées ou égalité -> non déterminée (pas un ordre de saisie).
    hubs = sorted(((k, v['reussies'] + v['recues']) for k, v in by_player.items()), key=lambda kv: -kv[1])
    hub = hubs[0][0] if hubs and hubs[0][1] > 0 and (len(hubs) == 1 or hubs[0][1] > hubs[1][1]) else None
    # P2-967 : égalité en tête = joueuses nommées (3 au plus), pas « aucune passe attribuée ou égalité ».
    tied = sorted((k for k, n in hubs if n == hubs[0][1]), key=lambda k: (len(k), k)) if hubs and hubs[0][1] > 0 and hub is None else []
    return dict(passes=len(ps), reussies=len(ok), pct=_pct(len(ok), len(ps)), reseau=net.most_common(),
                joueuses={k: dict(v) for k, v in by_player.items()}, plaque_tournante=hub, plaque_tournante_egalite=tied)


def _in_possession(events, poss, k, kind, issue=None):
    """Une ligne « kind » (d'issue « issue » si donnée) de l'équipe en possession pendant poss[k] : même équipe, même
    période, entre le début de cette possession et le début de la possession suivante. Une ligne au même instant que
    la possession suivante appartient à la possession en cours si la suivante est adverse (remise en jeu après un but,
    possession adverse après une perte), à la nouvelle sinon."""
    p = poss[k]
    nxt = next((f for f in poss[k + 1:] if f['periode'] == p['periode']), None)
    for e in events:
        if e['type'] != kind or e['equipe'] != p['equipe'] or e['periode'] != p['periode']:
            continue
        if (issue is not None and e['issue'] != issue) or e['t'] < p['t']:
            continue
        if nxt is None or e['t'] < nxt['t'] or (e['t'] == nxt['t'] and nxt['equipe'] != p['equipe']):
            return True
    return False


def _goal_in_possession(events, poss, k):
    """But adverse codé sur la seule ligne de tir pendant la possession poss[k] (P1-74). Penalties compris."""
    return _in_possession(events, poss, k, 'tir', 'but')


def simultaneous_exclusions(events):
    """P1-891 : identifiants (``id``) des exclusions qui se compensent : une joueuse de CHAQUE équipe exclue au même instant de
    jeu (chrono arrêté entre les deux). Égalité numérique : aucune supériorité, et le temps de possession n'est pas remis
    (World Aquatics, art. 10.9.1 et 10.9.3). À 2 contre 1 au même instant, une seule paire se compense. Une brutalité (4 min)
    ne compense qu'une brutalité. Exclusion sans instant codé : jamais appariée."""
    at = defaultdict(lambda: {'A': [], 'B': []})
    for e in events:
        if e['type'] == 'exclusion' and e['equipe'] in ('A', 'B') and e.get('t') is not None:
            brutal = (e.get('note') or '').strip().lower().startswith('brutalité')
            at[(e['periode'], e['t'], brutal)][e['equipe']].append(id(e))
    out = set()
    for g in at.values():
        n = min(len(g['A']), len(g['B']))
        out.update(g['A'][:n] + g['B'][:n])
    return out


def carried_exclusions(events, excl_s=20):
    """P1-892 : {``id`` d'une exclusion: 1re attaque 6c5 qu'elle explique dans la période SUIVANTE}. La durée d'exclusion est en
    temps de jeu effectif : elle continue après la pause (World Aquatics, art. 2.3.8.1 et 10.5.2.1). Seulement si le codage le
    dit (tir ou possession adverse « superiorite »), à ``excl_s`` + 2 s de jeu au plus, sans but ni autre exclusion de la même
    équipe entre les deux. Brutalité (4 min) : traitée à part (``floor_from_brutality``)."""
    ups = [e for e in events if e['type'] in ('tir', 'possession') and e['situation'] == 'superiorite']
    out = {}
    if not ups:
        return out
    for x in events:
        if x['type'] != 'exclusion' or (x.get('note') or '').strip().lower().startswith('brutalité'):
            continue
        up = next((e for e in ups if e['equipe'] == _other(x['equipe']) and e['periode'] == x['periode'] + 1
                   and 0 <= e['t'] - x['t'] <= excl_s + 2), None)
        if up is None or any(o is not x and o is not up and x['t'] <= o['t'] <= up['t'] and (
                (o['type'] == 'exclusion' and o['equipe'] == x['equipe'])
                or (o['type'] == 'tir' and o['issue'] == 'but' and o['t'] < up['t'])
                or (o in ups and o['equipe'] == up['equipe'] and o['periode'] == x['periode'])) for o in events):
            continue
        out[id(x)] = up
    return out


def next_period_coded(events, x):
    """P1-1564 : une action est codée dans la période qui suit celle de ``x`` (tirs au but exclus). Une exclusion en cours à la fin
    d'une période continue à la suivante (World Aquatics, art. 2.3.8.1) : sa fenêtre n'est écourtée que si le match s'arrête là ;
    période suivante non codée : suite inconnue."""
    return any(e.get('periode') == x['periode'] + 1 and e.get('situation') != 'tirs_au_but' for e in events)


def in_exclusion_window(x, g, window_s):
    """P1-1564 : ``g`` tombe dans les ``window_s`` secondes de jeu effectif qui suivent l'exclusion ``x``, dans la même période ou,
    l'exclusion continuant après la pause (art. 2.3.8.1), au début de la période suivante (``t`` = temps de jeu cumulé)."""
    return g['periode'] in (x['periode'], x['periode'] + 1) and 0 < g['t'] - x['t'] <= window_s


def man_down_exclusions(events, team, excl_s=20):
    """Exclusions de ``team`` qui l'ont mise en infériorité : toutes, sauf les exclusions simultanées (P1-891). Une exclusion
    jouée à la période suivante (P1-892) y est comptée : copie avec la période de l'attaque, instant inchangé."""
    own = [e for e in events if e['type'] == 'exclusion' and e['equipe'] == team]
    if not own:
        return own
    even = (simultaneous_exclusions(events) if any(e['type'] == 'exclusion' and e['equipe'] == _other(team) for e in events)
            else ())
    carried = carried_exclusions(events, excl_s)
    return [dict(e, periode=carried[id(e)]['periode'], fin_periode_t=carried[id(e)].get('fin_periode_t', float('inf')))
            if id(e) in carried else e for e in own if id(e) not in even]


def situation_attempts(events, team, situation):
    """Attaques de l'équipe dans une situation (``contre_attaque``, ``superiorite``) déduites des tirs codés avec cette
    situation — tir raté, arrêté ou contré compris : un tir = une attaque, les tirs d'une même attaque (rebond : même
    période, moins de 20 s d'écart, aucune action adverse codée entre les deux) ne comptant qu'une fois. Plancher du
    nombre d'occasions : avant, seuls les BUTS le relevaient et le rapport affichait « Contre-attaques 0 » (P1-282) ou
    « supériorité 0/0 » (P1-283) à côté d'un tir arrêté codé dans cette situation."""
    # P1-1020 : une possession adverse codée au MÊME instant qu'un tir de l'équipe est la possession qui SUIT ce tir (les
    # possessions sont triées avant les autres lignes d'un même instant, comme dans ``shot_timing``) : elle ne sépare pas
    # ce tir de rebond du tir précédent de la même attaque. Avant, « tir arrêté 7:40, rebond, tir 7:38 » suivi de la
    # possession adverse codée 7:38 comptait deux attaques 6c5 (occasions de supériorité gonflées).
    out, last, pending = [], None, None
    for e in events:
        if e['equipe'] not in ('A', 'B'):
            continue
        if e['equipe'] != team:
            if e['type'] == 'possession' and last is not None and pending is None:
                pending = e
            else:
                last = None
            continue
        if pending is not None:
            if not (e['type'] == 'tir' and e['periode'] == pending['periode'] and e['t'] == pending['t']):
                last = None
            pending = None
        if e['type'] == 'tir' and e['situation'] == situation:
            if not (last and last['periode'] == e['periode'] and abs(e['t'] - last['t']) <= 20):
                out.append(e)
            last = e
    return out


def counter_attack_shots(events, team):
    """P1-282 : contre-attaques déduites des tirs « contre_attaque » (voir ``situation_attempts``)."""
    return situation_attempts(events, team, 'contre_attaque')


def transitions(events, team):
    """Transition défensive : possession adverse qui suit immédiatement une perte de l'équipe."""
    poss = [e for e in events if e['type'] == 'possession']
    after_loss, conceded_by, same_team_next = 0, Counter(), 0
    for i, e in enumerate(poss[:-1]):
        # Perte = issue « perte » de la possession OU ligne « perte » de l'équipe pendant cette possession (P1-75 :
        # pertes codées par joueuse seulement -> l'indicateur de repli défensif n'apparaissait jamais). Une possession
        # ne compte qu'une fois, même si les deux codages existent.
        if e['equipe'] == team and (e['issue'] == 'perte' or _in_possession(events, poss, i, 'perte')):
            nxt = poss[i + 1]
            if nxt['equipe'] == _other(team) and nxt['periode'] == e['periode']:
                after_loss += 1
                conceded_by[nxt['periode']] += nxt['issue'] == 'but' or _goal_in_possession(events, poss, i + 1)
            elif nxt['equipe'] == team and nxt['periode'] == e['periode']:
                # P2-288 : perte suivie d'une nouvelle possession de la MÊME équipe = possession adverse non codée ;
                # elle n'entre pas dans le dénominateur, mais le rapport le dit au lieu de le taire.
                same_team_next += 1
    # P1-154 : jamais plus de buts encaissés après perte que de buts adverses (tirs « but ») dans la période.
    opp_goals_by = Counter(e['periode'] for e in events if e['type'] == 'tir' and e['equipe'] == _other(team)
                           and e['issue'] == 'but')
    conceded = sum(min(n, opp_goals_by.get(p, 0)) for p, n in conceded_by.items())
    def ca(t):
        # Possessions en contre-attaque ; un but codé en contre-attaque sur la seule ligne de tir compte aussi (P1-71).
        ps = [e for e in poss if e['equipe'] == t and e['situation'] == 'contre_attaque']
        groups = ([e for e in ps if e['issue'] == 'but'],
                  [e for e in events if e['type'] == 'tir' and e['equipe'] == t
                   and e['situation'] == 'contre_attaque' and e['issue'] == 'but'])
        attempts = counter_attack_shots(events, t)  # P1-282 : tirs ratés en contre-attaque inclus
        # Plancher période par période (P1-127), comme les buts : jamais moins de contre-attaques que de buts dans une période.
        # P1-154 : buts plafonnés, période par période, par les buts du score retenu (tirs « but »).
        cap = Counter(e['periode'] for e in events if e['type'] == 'tir' and e['equipe'] == t and e['issue'] == 'but')
        return per_period_occasions(ps, [], *groups, attempts), per_period_max(*groups, cap=cap)
    opp_n, opp_goals = ca(_other(team))
    own_n, own_goals = ca(team)
    return dict(possessions_adverses_apres_perte=after_loss, buts_encaisses_apres_perte=conceded,
                pertes_sans_possession_adverse_codee=same_team_next,
                contre_attaques_subies=opp_n, buts_encaisses_contre_attaque=opp_goals,
                contre_attaques=own_n, contre_attaques_buts=own_goals, pct_contre_attaque=_pct(own_goals, own_n))


SHOT_TIMING_BANDS = [(0, 10, '0-10 s'), (10, 20, '10-20 s'), (20, float('inf'), '20 s et plus')]


RESET_WINDOW_S = 25  # possession remise à 18 s (20 s avant 2025) après une exclusion adverse, + marge de saisie


def possession_limit(poss, events, base_s):
    """P1-889 : instant au-delà duquel la possession codée ``poss`` ne peut plus durer. ``base_s`` après son début, repoussé
    par chaque exclusion ou penalty concédé par l'adversaire pendant cette possession : l'attaque garde le ballon et le temps
    de possession est remis à 18 s (WP 8.12). Un rebond offensif, jamais codé comme tel, ne repousse rien (indécidable)."""
    limit = poss['t'] + base_s
    fouls = [r for r in events if r['type'] in ('exclusion', 'penalty_concede') and r['equipe'] == _other(poss['equipe'])
             and r['periode'] == poss['periode'] and r['t'] > poss['t']]
    even = simultaneous_exclusions(events) if fouls else ()  # P1-891 : temps de possession non remis
    for r in sorted((r for r in fouls if id(r) not in even), key=lambda r: r['t']):
        if r['t'] > limit:
            break
        limit = max(limit, r['t'] + RESET_WINDOW_S)
    return limit


def shot_timing(events, team):
    """Moment du tir dans la possession (P2-36) : écart entre le tir et le début de la dernière possession codée
    de la même équipe dans la même période. Écart > 35 s (sauf exclusion adverse entre-temps, ``possession_limit``), aucune possession avant ou possession adverse codée entre
    les deux = « non rattaché » (possession probablement non codée), jamais placé dans une tranche. None si l'équipe n'a aucune possession codée."""
    if not any(e['type'] == 'possession' and e['equipe'] == team for e in events):
        return None
    # Toutes les possessions codées (les deux équipes) : une possession ADVERSE commencée entre la dernière
    # possession de l'équipe et son tir prouve que la possession du tir n'a pas été codée -> non rattaché
    # (avant, le tir était mesuré depuis l'ancienne possession et rangé à tort dans « 20 s et plus »).
    all_poss = [e for e in events if e['type'] == 'possession']
    bands = {label: dict(tirs=0, buts=0) for _, _, label in SHOT_TIMING_BANDS}
    unlinked = 0
    opp_shots = [o for o in events if o['type'] == 'tir' and o['equipe'] != team]  # P3-90 : filtré une seule fois
    for e in events:
        if e['type'] != 'tir' or e['equipe'] != team or e['situation'] == 'penalty':
            continue
        last = None
        for p in all_poss:
            if p['periode'] != e['periode']:
                continue
            # Possession adverse codée au même instant que le tir = possession qui SUIT le tir (rebond, relance).
            if p['t'] < e['t'] or (p['t'] == e['t'] and p['equipe'] == team):
                if last is None or p['t'] > last['t'] or (p['t'] == last['t'] and p['equipe'] == team):
                    last = p
        start = last['t'] if last is not None and last['equipe'] == team else None
        # P1-90 : un tir ADVERSE codé entre le début de cette possession et le tir prouve aussi que le ballon a changé
        # de mains (possessions intermédiaires non codées) -> non rattaché, jamais rangé dans « 20 s et plus ».
        if start is not None and any(o['periode'] == e['periode'] and start < o['t'] < e['t'] for o in opp_shots):
            start = None
        if start is not None and e['t'] > possession_limit(last, events, 35):
            start = None
        delta = None if start is None else e['t'] - start
        band = next((label for lo, hi, label in SHOT_TIMING_BANDS if delta is not None and lo <= delta < hi), None)
        if band is None:
            unlinked += 1
            continue
        bands[band]['tirs'] += 1
        bands[band]['buts'] += e['issue'] == 'but'
    for b in bands.values():
        b['pct'] = _pct(b['buts'], b['tirs'])
    return dict(tranches=bands, non_rattaches=unlinked)


# P1-335 : nombre d'exclusions commises par une équipe au-delà duquel 0 exclusion de l'autre équipe sur le même codage est
# tenu pour un oubli de codage (une équipe sans aucune exclusion face à une adversaire qui en commet 6 ou plus est rare).
EXCL_ONE_SIDE_MIN = 6


def exclusions_committed(events, team):
    """Exclusions commises par ``team`` : lignes « exclusion » de l'équipe ou possessions adverses « exclusion_obtenue »
    (minimum sûr période par période, même règle que le comparatif, P1-181)."""
    opp = 'B' if team == 'A' else 'A'
    return per_period_max([e for e in events if e['type'] == 'exclusion' and e['equipe'] == team],
                          [e for e in events if e['type'] == 'possession' and e['equipe'] == opp
                           and e['issue'] == 'exclusion_obtenue'])


def one_side_exclusions(events):
    """P1-335 : {équipe sans aucune exclusion codée: exclusions de l'autre} quand l'autre en a ``EXCL_ONE_SIDE_MIN`` ou
    plus — exclusions d'un seul côté probablement codées (ex. seulement les exclusions obtenues par l'équipe suivie).
    Les chiffres restent affichés, mais le bilan des exclusions n'est plus affirmé et la famille devient « Partiel »."""
    n = {T: exclusions_committed(events, T) for T in ('A', 'B')}
    return {T: n[O] for T, O in (('A', 'B'), ('B', 'A')) if n[T] == 0 and n[O] >= EXCL_ONE_SIDE_MIN}


def man_up_opportunities_unknown(events):
    """P1-314 : aucune exclusion, aucune possession « exclusion_obtenue » ni possession codée en supériorité /
    infériorité dans le match : les occasions de surnombre ne sont pas relevées. Le compte qui en découle (0, ou le
    nombre de tirs codés « superiorite ») n'est qu'un plancher : jamais « 0/0 » affirmé pour une équipe."""
    return not any(e['type'] == 'exclusion' or (e['type'] == 'possession' and (
        e['issue'] == 'exclusion_obtenue' or e['situation'] in ('superiorite', 'inferiorite'))) for e in events)


def _powerplay(ev, team, excl):
    """Supériorité d'une période, même règle que le total d'équipe (events.compute) : occasions = possessions 6c5
    codées, sinon exclusions adverses (``excl`` : nombre, P1-891 / P1-892), et jamais moins que les buts marqués en supériorité."""
    goals = max(sum(e['type'] == 'tir' and e['equipe'] == team and e['situation'] == 'superiorite' and e['issue'] == 'but'
                    for e in ev),
                sum(e['type'] == 'possession' and e['equipe'] == team and e['situation'] == 'superiorite'
                    and e['issue'] == 'but' for e in ev))
    # P1-154 : jamais plus de buts en supériorité que de buts marqués (tirs « but ») dans la période.
    goals = min(goals, sum(e['type'] == 'tir' and e['equipe'] == team and e['issue'] == 'but' for e in ev))
    poss = sum(e['type'] == 'possession' and e['equipe'] == team and e['situation'] == 'superiorite' for e in ev)
    # P1-260 : occasions relevées au nombre de buts (exclusions non codées) = plancher, affiché « ≥ ».
    # P1-283 : … ou au nombre d'attaques en supériorité déduites des tirs codés « superiorite » (ratés compris).
    # P1-284 : … ou aux tirs adverses codés « inferiorite » (l'adversaire attaque à 5 contre 6 : supériorité de l'équipe).
    floor = max(goals, len(situation_attempts(ev, team, 'superiorite')),
                len(situation_attempts(ev, _other(team), 'inferiorite')))
    return dict(sup_buts=goals, sup_occasions=max(poss or excl, floor), sup_occasions_plancher=floor > (poss or excl))


def per_period(events, team, periods, opps_floored=False, excl_s=20):
    """P1-458 : ``opps_floored`` = exclusions adverses non codées (P1-335) : occasions de la période = plancher, comme
    le total d'équipe (avant : « 0 » supériorité par période dans le tableur alors que le total était « non mesuré »)."""
    rows = {}
    down = Counter(e['periode'] for e in man_down_exclusions(events, _other(team), excl_s))
    opps_unknown = man_up_opportunities_unknown(events) or opps_floored  # P1-314, P1-458
    for p in periods:
        ev = [e for e in events if e['periode'] == p]
        sh = [e for e in ev if e['type'] == 'tir' and e['equipe'] == team]
        g = sum(e['issue'] == 'but' for e in sh)
        rows[p] = dict(buts=g, tirs=len(sh), pct=_pct(g, len(sh)),
                       encaisses=sum(e['type'] == 'tir' and e['issue'] == 'but' and e['equipe'] != team for e in ev),
                       exclusions_obtenues=max(sum(e['type'] == 'exclusion' and e['equipe'] != team for e in ev),
                                               sum(e['type'] == 'possession' and e['issue'] == 'exclusion_obtenue'
                                                   and e['equipe'] == team for e in ev)),  # P1-181
                       pertes=max(sum(e['type'] == 'perte' and e['equipe'] == team for e in ev),
                                  sum(e['type'] == 'possession' and e['issue'] == 'perte' and e['equipe'] == team
                                      for e in ev)),
                       possessions=sum(e['type'] == 'possession' and e['equipe'] == team for e in ev),
                       # Arrêts de la gardienne de l'équipe sur les tirs cadrés adverses de la période (P2-42).
                       arrets=sum(e['type'] == 'tir' and e['issue'] == 'arret' and e['equipe'] != team for e in ev),
                       cadres_adverses=sum(e['type'] == 'tir' and e['issue'] in ('arret', 'but') and e['equipe'] != team
                                           for e in ev),
                       **_powerplay(ev, team, down[p]))
        if opps_unknown:
            rows[p]['sup_occasions_plancher'] = True
    return rows


def shot_selection(events, team, pool):
    """Taux de réussite de référence = réussite des DEUX équipes dans chaque zone sur ce match.
    Écart réel - attendu : finition au-dessus / en dessous du niveau du match dans les mêmes zones.
    """
    loc = [e for e in events if e['type'] == 'tir' and e['x'] is not None and e['situation'] != 'penalty']
    ref = {}
    for z in SHOT_ZONES:
        a = [e for e in loc if pool.shot_zone(e['x'], e['y'], 'gauche') == z]
        if a:
            ref[z] = sum(e['issue'] == 'but' for e in a) / len(a)
    mine = [e for e in loc if e['equipe'] == team]
    expected = sum(ref[pool.shot_zone(e['x'], e['y'], 'gauche')] for e in mine)
    low = [e for e in mine if pool.shot_zone(e['x'], e['y'], 'gauche') in ('+8 m', '5-8 m aile')]
    # P1-172 : la référence inclut les tirs de l'équipe elle-même ; sans tirs localisés adverses elle vaut
    # exactement sa propre réussite (écart toujours 0) -> on expose le volume adverse pour ne pas conclure.
    return dict(tirs_localises=len(mine), buts=sum(e['issue'] == 'but' for e in mine),
                tirs_localises_adverses=len(loc) - len(mine),
                buts_attendus_match=expected if mine else None,
                part_tirs_faible_rendement=_pct(len(low), len(mine)), reference_zones=ref)


def discipline(events, team):
    c = Counter(e['type'] for e in events if e['equipe'] == team)
    duels = [e for e in events if e['type'] == 'duel' and e['equipe'] == team]
    rel = [e for e in events if e['type'] == 'relance' and e['equipe'] == team]
    return dict(fautes=c['faute'], duels=len(duels), duels_gagnes=sum(e['issue'] == 'gagne' for e in duels),
                pct_duels=_pct(sum(e['issue'] == 'gagne' for e in duels), len(duels)),
                relances=len(rel), relances_reussies=sum(e['issue'] == 'reussie' for e in rel),
                pct_relances=_pct(sum(e['issue'] == 'reussie' for e in rel), len(rel)),
                actions_defensives=c['interception'] + c['contre'] + sum(e['issue'] == 'gagne' for e in duels))


FAMILIES = [
    ('Buts et score', 'tir', 'Tirs avec issue « but »'),
    ('Tirs, cadrage, conversion', 'tir', 'Tirs et issues'),
    ('Passes, réussite, réseau', 'passe', 'Passes avec émettrice et receveuse'),
    ('Possessions, pertes, durée', 'possession', 'Lignes « possession » + chrono'),
    ('Gardiennes, arrêts, relances', 'arret_or_relance', 'Tirs arrêtés et relances'),
    ('Défense, duels, pression', 'defense', 'Interceptions, contres, duels'),
    ('Fautes, exclusions, penalties', 'faute_excl', 'Exclusions, penalties, fautes'),
    ('Supériorité, infériorité, transitions', 'situations', 'Situation des possessions / tirs'),
    ('Temps de jeu, rotations', 'entree', 'Entrées / sorties'),
    ('Distances, vitesses, charge', 'tracking', 'Suivi vidéo calibré'),
    ('Jeu sans ballon, espaces', 'tracking', 'Suivi vidéo calibré'),
    ('Choix de tir, alternatives, 3D', 'alternatives', 'Tirs localisés + suivi vidéo synchronisé'),
]


def coverage(events, tracking=False, tracked_shots=0):
    c = Counter(e['type'] for e in events)
    loc = sum(1 for e in events if e['type'] == 'tir' and e['x'] is not None)
    have = {
        'tir': c['tir'] > 0, 'passe': c['passe'] > 0, 'possession': c['possession'] > 0,
        # Contres mesurés aussi par les tirs d'issue « contre » (P1-46) et penalties par les tirs de penalty (P1-72) :
        # sinon la couverture disait « non mesuré » à côté des contres / penalties affichés (P1-82).
        'arret_or_relance': c['tir'] > 0,
        'defense': c['interception'] + c['contre'] + c['duel'] > 0 or any(e['type'] == 'tir' and e['issue'] == 'contre'
                                                                         for e in events),
        'faute_excl': c['exclusion'] + c['penalty_concede'] + c['faute'] > 0 or any(
            e['type'] == 'tir' and e['situation'] == 'penalty'
            or e['type'] == 'possession' and e['issue'] in ('penalty_obtenu', 'exclusion_obtenue')
            for e in events),
        # Même critère que S['situations_codees'] (events.compute, P1-41) : exclusions codées = occasions de
        # supériorité mesurées ; sinon la couverture disait « non mesuré » à côté de chiffres affichés (P1-44).
        'situations': c['exclusion'] > 0 or any(e['type'] in ('tir', 'possession')
                                                and e['situation'] not in ('jeu_place', 'non_codee') for e in events),
        'entree': c['entree'] > 0, 'tracking': bool(tracking), 'alternatives': bool(tracking and tracked_shots),
    }
    # P1-168 : contre-attaques / penalties codés sans exclusion ni situation 6c5 / 5c6 -> transitions mesurées mais
    # supériorité non mesurée : famille « Partiel » (même critère que S['situations_codees']).
    sup_known = c['exclusion'] > 0 or any(e['type'] in ('tir', 'possession') and e['situation'] in ('superiorite', 'inferiorite')
                                          for e in events)
    # P1-170 : famille « Mesuré » seulement si toutes ses composantes le sont, comme le comparatif : avant, « Défense ●
    # Mesuré » s'affichait au-dessus de « Interceptions (non codé) » (contres seuls, lus sur les tirs), et « Supériorité,
    # infériorité, transitions ● Mesuré » au-dessus de « Contre-attaques (non codé) » (même critère que
    # S['contre_attaques_codees'] : une possession portant une situation).
    ca_known = any(e['type'] == 'possession' and e['situation'] not in ('jeu_place', 'non_codee') for e in events)
    partial = {'arret_or_relance': c['relance'] == 0, 'tir': loc < c['tir'], 'alternatives': False,
               'situations': not sup_known or not ca_known,
               'defense': c['interception'] == 0 or c['duel'] == 0,
               # P1-182 : fautes ordinaires / penalties seuls, sans exclusion codée (ni possession « exclusion_obtenue ») :
               # « Exclusions commises – » dans le tableau défense -> famille « Partiel », pas « Mesuré ». Penalties et
               # fautes ordinaires non exigés (zéro penalty est fréquent, indiscernable d'un non-codage).
               'faute_excl': (c['exclusion'] == 0 and not any(e['type'] == 'possession' and e['issue'] == 'exclusion_obtenue'
                                                              for e in events)) or bool(one_side_exclusions(events))}
    shots = [e for e in events if e['type'] == 'tir']
    misses_known = not shots or any(e['issue'] != 'but' for e in shots)
    from analytics.events import ONE_TEAM_MIN_EVENTS, OPPONENT_LOGGED_TYPES, _goals_only_team
    # P1-251 : une seule équipe codée avec ses seuls buts (feuille de buteuses à côté d'un codage complet).
    team_goals_only = misses_known and any(_goals_only_team(shots, T) for T in ('A', 'B'))
    teams = Counter(e['equipe'] for e in events)
    # P1-304 : même règle que S['equipes_non_codees'] (P1-301) — un adversaire présent seulement par ses fautes commises /
    # temps morts (codés par l'équipe adverse) n'est pas codé : avant, « Possessions… ● Mesuré » au-dessus de « – ».
    played = Counter(e['equipe'] for e in events if e['type'] not in OPPONENT_LOGGED_TYPES)
    uncoded = any(not played[T] and teams[O] >= ONE_TEAM_MIN_EVENTS for T, O in (('A', 'B'), ('B', 'A')))
    # P1-304 : type codé pour une seule équipe (P1-298 / P1-299 / P1-300) : « – » chez l'autre -> famille « Partiel ».
    by_type = {t: Counter(e['equipe'] for e in events if e['type'] == t) for t in ('possession', 'passe', 'duel', 'relance')}
    one_side = {t: bool(n['A']) != bool(n['B']) for t, n in by_type.items()}
    # P1-262 : plus de buts en supériorité que d'occasions codées dans une période (exclusions adverses non codées) :
    # occasions = plancher, % de supériorité non mesuré (P1-259) -> famille « Partiel », pas « Mesuré ».
    def _sup_goals(T):
        return ([e for e in shots if e['equipe'] == T and e['issue'] == 'but' and e['situation'] == 'superiorite'],
                [e for e in events if e['type'] == 'possession' and e['equipe'] == T and e['situation'] == 'superiorite'
                 and e['issue'] == 'but'])
    def _sup_args(T, O):
        return ([e for e in events if e['type'] == 'possession' and e['equipe'] == T and e['situation'] == 'superiorite'],
                man_down_exclusions(events, O), *_sup_goals(T),
                situation_attempts(events, T, 'superiorite'), situation_attempts(events, O, 'inferiorite'))  # P1-283/284
    floored_args = [_sup_args(T, O) for T, O in (('A', 'B'), ('B', 'A')) if occasions_floored(*_sup_args(T, O))]
    # P1-314 : occasions de surnombre non relevées du tout (aucune exclusion ni possession 6c5) : plancher aussi.
    opps_unknown = man_up_opportunities_unknown(events)
    excl_one_side = one_side_exclusions(events)  # P1-335
    sup_floored = bool(floored_args) or opps_unknown or bool(excl_one_side)
    # P1-272 : plancher entièrement dû à une brutalité -> ce ne sont pas des exclusions qui manquent.
    sup_floor_brutality = bool(floored_args) and not opps_unknown and all(floor_from_brutality(*a) for a in floored_args)
    # P2-279 : « Partiel » sans dire ce qui manque (exigence générique « Tirs arrêtés et relances » déjà en partie
    # remplie) : la colonne de droite nomme maintenant la composante absente de la famille.
    # P2-1483 : tirs codés « contre_attaque » sans possession portant sa situation : les buts / tirs en contre-attaque
    # SONT codés (le rapport les compte), seul le nombre de contre-attaques (occasions) manque ; avant : « contre-attaques
    # non codées », faux à côté de « 1 but codé en contre-attaque ».
    ca_shots = sum(1 for e in shots if e['situation'] == 'contre_attaque')
    ca_missing = ('contre-attaques non codées (lignes « possession » avec une situation, ex. « contre_attaque »)'
                  if not ca_shots else
                  f'nombre de contre-attaques non mesuré ({ca_shots} tir{"s" if ca_shots > 1 else ""} codé'
                  f'{"s" if ca_shots > 1 else ""} en contre-attaque, mais aucune ligne « possession » avec une situation)')
    missing = {'arret_or_relance': 'relances de la gardienne non codées (lignes « relance »)' if c['relance'] == 0 else '',
               'defense': ' et '.join(x for x, n in (('interceptions', c['interception']), ('duels', c['duel'])) if not n)
                          + (' non codés' if not c['interception'] or not c['duel'] else ''),
               'situations': ' ; '.join(x for x, ok in (
                   ('occasions de supériorité non relevées (exclusions, ou situation « superiorite » / « inferiorite »)',
                    sup_known),
                   (ca_missing, ca_known)) if not ok),
               'faute_excl': ('aucune exclusion codée (lignes « exclusion »)' if c['exclusion'] == 0 and not any(
                   e['type'] == 'possession' and e['issue'] == 'exclusion_obtenue' for e in events) else
                   # P1-335 : exclusions d'un seul côté (l'autre équipe : 0 face à 6 ou plus) — probablement non codées.
                   'exclusions d\'une seule équipe codées (l\'autre : aucune, probablement non codées — à vérifier)')}
    rows = []
    for name, key, need in FAMILIES:
        base_need = need
        if not have[key]:
            status = 'Non mesuré'
        elif partial.get(key):
            status = 'Partiel'
            if missing.get(key):
                need = f'{need} — manque : {missing[key]}'
        else:
            status = 'Mesuré'
        # P1-332 : la position des tirs (x, y) ne sert qu'aux zones de tir ; un match complet codé sans position
        # affichait « Buts et score : Partiel » (exigence « Tirs avec issue « but » » pourtant remplie) à côté d'un score
        # juste. Buts et score : mesuré dès que les buts sont codés ; « Tirs… » reste partiel en nommant ce qui manque.
        if key == 'tir' and status == 'Partiel' and partial['tir']:
            if name == 'Buts et score':
                status = 'Mesuré'
            else:
                # P1-333 : un tir saisi hors du bassin (P1-155) perd sa position ; « sans position » laissait croire
                # à une colonne vide alors que les coordonnées sont à vérifier.
                outside = sum(1 for e in events if e['type'] == 'tir' and 'position_saisie' in e)
                absent = c['tir'] - loc - outside
                detail = (f'{absent} sur {c["tir"]} sans position' if absent else '') + (
                    (', ' if absent else '') + f'{outside}{"" if absent else " sur " + str(c["tir"])} hors du bassin : '
                    'coordonnées à vérifier' if outside else '')
                need = f'{need} — manque : position des tirs (x, y) pour les zones de tir ({detail})'
        if key == 'possession' and not have[key] and c['perte']:
            status = 'Partiel'            # pertes codées sans possessions : ni durée ni % de pertes (P1-85)
            need = f'{need} — manque : lignes « possession » (seules des pertes sont codées : ni nombre ni durée des possessions)'
        if key == 'alternatives' and not tracking and loc:
            status = 'Partiel'            # choix de tir par zone sans alternatives spatiales
            # P2-285 : nommer la composante absente, comme les autres familles partielles (P2-279).
            need = (f'{need} — manque : suivi vidéo calibré (positions des joueuses au moment du tir) pour les '
                    'alternatives et la 3D ; choix de tir par zone déjà mesuré')
        # P1-250 : mêmes règles que le rapport. Feuille de buteuses (seuls des tirs « but », P1-243) : tirs / cadrage
        # partiels, arrêts non mesurés. Codage d'une seule équipe (P1-245) : aucune famille d'actions n'est mesurée
        # pour les deux équipes -> « Partiel » (avant : « Buts et score ● Mesuré » au-dessus d'un score « 5 – ? »).
        # P2-280 : ces règles ne s'appliquaient qu'à une famille encore « Mesuré » ; déjà « Partiel » (tirs sans
        # position, relances non codées), la colonne de droite taisait le manque principal (tirs manqués inconnus).
        miss_text = ('Tirs manqués (arrêt, hors cadre, contre, poteau), pas seulement les buts' if not misses_known else
                     'Tirs manqués des deux équipes (une équipe n\'a que ses buts codés)' if team_goals_only else '')
        if key == 'tir' and name.startswith('Tirs') and status != 'Non mesuré' and miss_text:
            need = miss_text if status == 'Mesuré' else f'{miss_text} ; {need}'
            status = 'Partiel'
        if key == 'arret_or_relance' and status != 'Non mesuré' and team_goals_only:
            status = 'Partiel'  # P1-251 : arrêts de la gardienne qui fait face à la feuille de buteuses inconnus
            need = f'{need} — manque aussi : arrêts face à l\'équipe dont seuls les buts sont codés' if 'manque' in need \
                else f'{need} — manque : arrêts face à l\'équipe dont seuls les buts sont codés'
        if key == 'arret_or_relance' and status != 'Non mesuré' and not misses_known:
            status = 'Partiel' if c['relance'] else 'Non mesuré'
        if key == 'situations' and sup_floored and status != 'Non mesuré':
            need = (('Possessions 6c5 des 4 min de supériorité après une brutalité (plusieurs buts pour une exclusion '
                     'codée : % de supériorité non mesuré)') if sup_floor_brutality else
                    ('Exclusions ou possessions 6c5 (aucune codée : occasions de supériorité / infériorité non relevées)'
                     if opps_unknown and not floored_args else
                    'Exclusions des deux équipes (une équipe n\'en a aucune codée face à '
                    f'{max(excl_one_side.values())} de l\'autre : occasions de supériorité de l\'adversaire non relevées)'
                     if excl_one_side and not floored_args else
                    'Toutes les exclusions adverses (des buts ou tirs codés « superiorite » dépassent les exclusions codées)')
                    ) + ('' if status == 'Mesuré' else f' ; {need}')
            status = 'Partiel'
        side_types = {'possession': ('possession',), 'passe': ('passe',), 'defense': ('duel',),
                      'arret_or_relance': ('relance',)}.get(key, ())
        if not uncoded and status == 'Mesuré' and any(one_side[t] for t in side_types):
            status = 'Partiel'
            need = f'{need} — codés pour une seule équipe (l\'autre : non mesuré)'
        if uncoded and key not in ('tracking', 'alternatives') and status != 'Non mesuré':
            need = ('Coder aussi les actions de l\'équipe adverse (une seule équipe codée)'
                    + ('' if status == 'Mesuré' else f' ; {need}'))
            status = 'Partiel'
        # P2-281 : une famille finalement « Non mesuré » (ex. gardiennes d'une feuille de buteuses : aucun tir manqué
        # ni relance) gardait « — manque : relances… » issu de l'étape « Partiel » : exact mais redondant avec le statut.
        if status == 'Non mesuré':
            need = base_need
        rows.append(dict(famille=name, statut=status, prerequis=need))
    return rows


# P1-348 : familles renseignées (sans chronologie) par une feuille de totaux par joueuse importée.
BOX_FAMILIES = {
    'Buts et score': ('buts',),
    'Tirs, cadrage, conversion': ('tirs', 'tirs_cadres'),
    'Passes, réussite, réseau': ('passes_dec', 'passes_tot'),
    'Possessions, pertes, durée': ('pertes',),
    'Gardiennes, arrêts, relances': ('arrets', 'buts_encaisses', 'relances'),
    'Défense, duels, pression': ('interceptions', 'contres', 'duels'),
    'Fautes, exclusions, penalties': ('exclusions', 'excl_provoquees', 'penalties_concedes', 'penalties_obtenus', 'fautes_ord', 'fautes_perso'),
    'Supériorité, infériorité, transitions': ('buts_sup', 'tirs_sup', 'buts_ca', 'tirs_ca'),
    'Temps de jeu, rotations': ('minutes',),
}


def with_box_sheet(rows, box_rows):
    """P1-348 : une famille « Non mesuré » par le codage mais dont une colonne figure dans la feuille de totaux importée
    (affichée en fin de rapport, et dans le comparatif quand il n'y a aucun codage) devient « Partiel » en nommant la
    source et ce qui manque. Avant : « Buts et score ○ Non mesuré » au-dessus d'un en-tête « 5 – 3 » tiré de la feuille.
    Les familles mesurées ou partielles par le codage sont inchangées (jamais mélangées avec la feuille)."""
    if not box_rows:
        return rows
    from analytics.box_score import FULL_LABELS, LABELS
    present = {k for r in box_rows for k, v in r.items() if v is not None and k not in ('equipe', 'joueur', 'nom')}
    out = []
    for r in rows:
        keys = [k for k in BOX_FAMILIES.get(r['famille'], ()) if k in present]
        if r['statut'] == 'Non mesuré' and keys:
            names = ', '.join(FULL_LABELS.get(k, LABELS.get(k, k)).lower() for k in keys)
            r = dict(r, statut='Partiel',
                     prerequis=f'Feuille de totaux importée : {names} par joueuse (totaux sans chronologie) — manque : '
                               f'codage action par action ({r["prerequis"]})')
        out.append(r)
    return out


def with_team_sheet(rows, sheet):
    """P2-1202 : même règle que ``with_box_sheet`` pour un TABLEAU DE TOTAUX PAR ÉQUIPE importé (``analytics.team_sheet``).
    Avant : match créé depuis ce seul tableau -> « Buts et score ○ Non mesuré » sous un en-tête « 11 – 9 » importé.
    Une famille « Non mesuré » dont un indicateur est donné par le tableau devient « Partiel » en nommant la source et
    ce qui manque ; les familles mesurées ou partielles (codage, feuille par joueuse) sont inchangées."""
    if not sheet:
        return rows
    from analytics.box_score import FULL_LABELS, LABELS
    present = {k for T in ('A', 'B') for k, v in (sheet.get(T) or {}).items() if v is not None}
    out = []
    for r in rows:
        keys = [k for k in BOX_FAMILIES.get(r['famille'], ()) if k in present]
        if r['statut'] == 'Non mesuré' and keys:
            names = ', '.join(FULL_LABELS.get(k, LABELS.get(k, k)).lower() for k in keys)
            r = dict(r, statut='Partiel',
                     prerequis=f"Tableau d'équipes importé : {names} par équipe (totaux sans chronologie ni joueuse) — manque : "
                               f'codage action par action ({r["prerequis"]})')
        out.append(r)
    return out
