"""Contrôles de cohérence du codage (règles World Aquatics) : signale, ne corrige jamais.

Chaque contrôle renvoie un message « à vérifier » ; aucune ligne n'est modifiée ni supprimée.
"""
from collections import Counter, defaultdict

from analytics.events import DEFINITIVE_EXCLUSION_NOTES, brutality_second_row, cap_ref, ISSUE_LABEL, SITUATION_LABEL, TYPE_LABEL, definitive_foul, lineup_order, period_label

PERSONAL_FOUL_TYPES = ('exclusion', 'penalty_concede')  # fautes personnelles (3 = exclusion définitive)
MAX_PERSONAL_FOULS = 3
CAPS = range(1, 15)  # bonnets 1 à 14 (gardiennes 1 et 13)
MAX_ISSUES = 20
REGULAR_PERIODS = 4
EXCLUSION_S = 20  # durée d'une exclusion (temps de jeu)
BRUTALITY_MAN_DOWN_S = 240  # brutalité : remplaçante après 4 min de jeu effectif (World Aquatics), un but n'y met pas fin
MAX_ON_WATER = 7  # 6 joueuses de champ + 1 gardienne
VIDEO_BACK_TOLERANCE_S = 3  # recul toléré de l'instant vidéo (saisie à la main)
MAX_TIMEOUTS_REGULAR = 2  # temps morts par équipe en temps réglementaire (World Aquatics ; règlements locaux variables)
EARLY_SHOT_S = 3  # P2-529 : aucun tir possible dans les 3 premières secondes d'une période (sprint au centre)
SPRINT_LATE_TOLERANCE_S = 3  # P1-274 : avance tolérée d'une action sur le sprint (saisie à la main)
SPRINT_IGNORED_TYPES = {'sprint', 'temps_mort', 'entree', 'sortie'}
MAX_TIMEOUTS_EXTRA = 1  # temps morts par équipe pour l'ensemble des prolongations (World Aquatics)
TIMEOUT_POSSESSION_OVER_S = 30  # P1-278 : possession terminée par un changement de ballon au plus tard 30 s de chrono après son début


KEEPER_LABELS = {'gb', 'gk', 'g', 'gardienne', 'gardien', 'gardien de but', 'gardienne de but', 'goalkeeper',
                 'goalie', 'keeper', 'goal'}



def _g(v):
    """Nombre à la française dans les messages (passage 188) : « x=9,2 m », pas « x=9.2 m »."""
    return f'{v:g}'.replace('.', ',')


def _situation_fr(code):
    """P3-68 : libellé français d'une situation codée (« Jeu placé (6c6) » et non « jeu_place »)."""
    return SITUATION_LABEL.get(code or 'jeu_place', str(code or '').replace('_', ' '))

# P2-760 : rôle de la 2e joueuse d'une ligne (colonne joueur2) et son équipe, comme ``events.player_stats`` les compte.
_SECOND_ROLE = {'tir': 'passeuse décisive', 'passe': 'receveuse', 'exclusion': 'exclusion provoquée par',
                'penalty_concede': 'penalty provoqué par', 'faute': 'faute provoquée par'}


def _second_player_team(e):
    if e.get('equipe') not in ('A', 'B'):
        return '?'
    if e['type'] in ('tir', 'passe'):
        return e['equipe']
    return other_team(e['equipe']) if e['type'] in ('exclusion', 'penalty_concede', 'faute') else '?'


def _pl(n, sing, plur):
    """Forme accordée au nombre (P3-22 : 0 et 1 au singulier en français) : remplace les « action(s) codée(s) »."""
    return sing if abs(n) < 2 else plur


def _norm_label(value):
    from .translit import fold_ascii
    v = fold_ascii(value)  # P2-430
    return ' '.join(v.replace('.', '').replace('_', ' ').split())


def other_team(t):
    return 'B' if t == 'A' else 'A'


def _clock(e):
    c = int(e['chrono'])
    return f"{period_label(e['periode'])} {c // 60:02d}:{c % 60:02d}"


def personal_fouls(events):
    """{(équipe, joueur): {'fautes': n, 'definitive': événement de la 3e faute ou None}}."""
    out = defaultdict(lambda: {'fautes': 0, 'definitive': None})
    brut = {}
    for e in events:
        if e['type'] in PERSONAL_FOUL_TYPES and e['joueur'] and not brutality_second_row(e, brut):  # P1-1050
            rec = out[(e['equipe'], e['joueur'])]
            rec['fautes'] += 1
            if rec['fautes'] == MAX_PERSONAL_FOULS:
                rec['definitive'] = e
    return dict(out)


def shootout_checks(events, shootout, names=None):
    """Contrôles de la séance de tirs au but codée (P1-55) : ``events`` = match hors séance, ``shootout`` = tirs de la
    séance. Une séance n'a lieu qu'à égalité à la fin du temps de jeu, les équipes tirent en alternance (écart de
    tirs ≤ 1) et elle s'arrête quand un vainqueur est connu."""
    if not shootout:
        return []
    names = names or {'A': 'Équipe A', 'B': 'Équipe B'}
    issues = []
    goals = Counter(e['equipe'] for e in events if e['type'] == 'tir' and e['issue'] == 'but')
    a, b = goals.get('A', 0), goals.get('B', 0)
    if a != b:
        issues.append(f"Séance de tirs au but codée alors que le score codé du match est {a}–{b} (pas d'égalité) — "
                      f"but manquant ou en trop, ou tirs de la séance mal étiquetés ; vainqueur à vérifier.")
    shots = Counter(e['equipe'] for e in shootout)
    sa, sb = shots.get('A', 0), shots.get('B', 0)
    if abs(sa - sb) > 1:
        issues.append(f"Séance de tirs au but : {_pl(sa, f'{sa} tir', f'{sa} tirs')} pour {names['A']} et {sb} pour {names['B']} — les équipes "
                      f"tirent en alternance (écart d'un tir au plus) : tir manquant ou équipe à vérifier.")
    # P1-266 : une séance se tire après la fin du temps de jeu. Un tir de séance codé AVANT le dernier événement du
    # match (séance écrite en période 4 avec un chrono > 0, ou dans une période déjà suivie d'actions) = période /
    # chrono ou situation tirs_au_but à vérifier ; avant, rien ne le signalait. Jamais déplacé ni corrigé d'office.
    timed = [e['t'] for e in events if isinstance(e.get('t'), (int, float))]
    if timed:
        last = max(timed)
        early = [e for e in shootout if isinstance(e.get('t'), (int, float)) and e['t'] < last]
        if early:
            n = len(early)
            issues.append(f"Séance de tirs au but : {_pl(n, '1 tir de séance codé', f'{n} tirs de séance codés')} avant "
                          f"le dernier événement du match (période {early[0]['periode']}) — une séance se tire après la "
                          f"fin du temps de jeu : période / chrono ou situation tirs_au_but à vérifier.")
    issues += _shootout_shooter_checks(events, shootout, names)
    scored = Counter(e['equipe'] for e in shootout if e['issue'] == 'but')
    if scored.get('A', 0) == scored.get('B', 0):
        issues.append(f"Séance de tirs au but à égalité ({scored.get('A', 0)}–{scored.get('B', 0)}) : une séance se "
                      f"termine par un vainqueur — tir manquant ou issue à vérifier ; vainqueur non déterminé.")
    elif any(e['issue'] != 'but' for e in shootout):
        issues += _shootout_order_checks(shootout, names)
    return issues


SHOOTOUT_FIRST_THROWS = 5  # World Aquatics, CR 2026, annexe 3 art. 1.4.1 : 5 tirs par équipe, puis mort subite


def _shootout_shooter_checks(events, shootout, names):
    """P1-1438 : tireuses de la séance de tirs au but. (a) Une joueuse exclue pour le reste du match (3e faute
    personnelle, exclusion définitive / brutalité) ne participe pas à la séance ; (b) les 5 premiers tirs d'une équipe
    sont tirés par 5 joueuses différentes (annexe 3 art. 1.4.1). Avant, une tireuse de séance exclue ou un même bonnet
    codé deux fois dans les 5 premiers tirs passaient sans un mot (bonnet mal saisi, ou action d'une autre joueuse).
    Signalé seulement : rien n'est retiré ni réattribué."""
    from analytics.events import definitive_foul
    out = []
    fouls, gone = Counter(), {}
    for x in sorted((e for e in events if isinstance(e.get('t'), (int, float))), key=lambda e: e['t']):
        if definitive_foul(x, fouls) and (x['equipe'], x['joueur']) not in gone:
            gone[(x['equipe'], x['joueur'])] = x
    excluded = [(e, gone[(e['equipe'], e['joueur'])]) for e in shootout
                if e.get('joueur') and (e['equipe'], e['joueur']) in gone]
    if excluded:
        e, x = excluded[0]
        n = len(excluded)
        out.append(f"Séance de tirs au but : {_pl(n, '1 tir codé', f'{n} tirs codés')} pour une joueuse exclue pour le reste du match "
                   f"(1er : {names.get(e['equipe'], e['equipe'])} {cap_ref(e['joueur'])}, exclue à {_clock(x)}) — une joueuse exclue "
                   "pour le reste du match ne participe pas à la séance : bonnet de la tireuse ou fautes à vérifier.")
    repeats = []
    for team in ('A', 'B'):
        firsts = [e for e in shootout if e['equipe'] == team][:SHOOTOUT_FIRST_THROWS]
        caps = Counter(e['joueur'] for e in firsts if e.get('joueur'))
        repeats += [(team, cap, n) for cap, n in caps.items() if n > 1]
    if repeats:
        team, cap, n = repeats[0]
        others = len(repeats) - 1
        out.append(f"Séance de tirs au but : {names.get(team, team)} {cap_ref(cap)} codée sur {n} des {SHOOTOUT_FIRST_THROWS} premiers tirs de son "
                   f"équipe{f' (et {others} autre cas)' if others == 1 else f' (et {others} autres cas)' if others else ''} — les 5 premiers tirs "
                   "sont tirés par 5 joueuses différentes (World Aquatics annexe 3 art. 1.4.1) : bonnet d'une tireuse à vérifier.")
    return out


def shootout_decided(n_a, n_b, g_a, g_b):
    """P2-1062 : résultat de séance acquis d'après le règlement (WA annexe 3 art. 1.4.2) : dans les 5 premiers tirs,
    dès qu'une équipe ne peut plus être égalée ; ensuite (mort subite), après une paire de tirs avec un seul but."""
    k = SHOOTOUT_FIRST_THROWS
    if n_a <= k and n_b <= k:
        return g_a > g_b + (k - n_b) or g_b > g_a + (k - n_a)
    return n_a == n_b and g_a != g_b


def shootout_winner_acquired(detail):
    """P1-1176 : vainqueur de la séance acquis d'après le règlement (même règle que ``_shootout_order_checks``), tirs dans
    l'ordre codé. Séance codée avec ses seuls buts (aucun tir manqué, P1-258) : nombre de tirs inconnu -> True (le
    vainqueur codé est gardé, comme avant)."""
    if not any(e.get('issue') != 'but' for e in detail):
        return True
    n, g = Counter(), Counter()
    for e in detail:
        n[e.get('equipe')] += 1
        g[e.get('equipe')] += e.get('issue') == 'but'
        if shootout_decided(n['A'], n['B'], g['A'], g['B']):
            return True
    return False


def _shootout_order_checks(shootout, names):
    """P2-1062 : séance arrêtée avant que le vainqueur soit acquis (tir oublié), ou tirs codés APRÈS qu'il l'était
    (tir en trop ; seulement si les tirs sont codés en alternance, ordre du tir connu). Seulement quand des tirs manqués
    sont codés (une séance codée avec ses seuls buts ne dit rien du nombre de tirs, P1-258)."""
    out = []
    n, g = Counter(), Counter()
    decided_at = None
    for i, e in enumerate(shootout):
        n[e['equipe']] += 1
        g[e['equipe']] += e['issue'] == 'but'
        if decided_at is None and shootout_decided(n['A'], n['B'], g['A'], g['B']):
            decided_at = i
    if decided_at is None:
        shots_a = _pl(n['A'], f"{n['A']} tir", f"{n['A']} tirs")
        out.append(f"Séance de tirs au but : {g['A']}–{g['B']} après {shots_a} de "
                   f"{names['A']} et {n['B']} de {names['B']} — résultat pas encore acquis selon le règlement (5 tirs par équipe, puis mort subite "
                   f"par paire de tirs, World Aquatics annexe 3 art. 1.4) : tir manquant ou issue à vérifier.")
        return out
    alternating = all(a['equipe'] != b['equipe'] for a, b in zip(shootout, shootout[1:]))
    extra = len(shootout) - decided_at - 1
    if alternating and extra:
        out.append(f"Séance de tirs au but : {_pl(extra, '1 tir codé', f'{extra} tirs codés')} après le tir n° "
                   f"{decided_at + 1}, alors que le vainqueur était déjà acquis (la séance s'arrête dès qu'une équipe ne "
                   f"peut plus être égalée, World Aquatics annexe 3 art. 1.4.2) — tir en trop, issue ou ordre à vérifier.")
    return out


def _is_brutality(x):
    """Exclusion notée « brutalité » par app_bridge (P2-92)."""
    return (x.get('note') or '').strip().lower().startswith('brutalité')


def _excl_window(x, e, excl_s=EXCLUSION_S):
    """P1-270 : l'événement ``e`` tombe-t-il pendant l'infériorité née de l'exclusion ``x`` ? Exclusion temporaire :
    20 s (+2 de saisie) de la même période. Brutalité : 4 min de jeu effectif (+2), y compris sur la période suivante
    (« t » = temps de jeu écoulé depuis le début du match), puisque la remplaçante n'entre qu'après 4 min."""
    if _is_brutality(x):
        return 0 <= e['t'] - x['t'] <= BRUTALITY_MAN_DOWN_S + 2
    return x['periode'] == e['periode'] and 0 <= e['t'] - x['t'] <= excl_s + 2


def _excl_covers(x, poss, events, end=None, excl_s=EXCLUSION_S):
    """P1-179 : l'exclusion ``x`` justifie-t-elle la situation 6c5 / 5c6 de la possession ``poss`` ? Oui si elle est
    codée dans les 20 s (+2) qui précèdent son début, ou PENDANT la possession (jusqu'à la possession suivante de la
    période, sinon 35 s) : une possession commencée à 6c6 puis jouée en surnombre après l'exclusion est souvent codée
    « superiorite » en entier (avant, seule une exclusion ≤ 2 s après le début était acceptée)."""
    if _is_brutality(x) and _excl_window(x, poss):
        return True  # P1-270 : infériorité de 4 min après une brutalité
    if x['periode'] != poss['periode']:
        return False
    end = _poss_end(poss, events) if end is None else end
    return poss['t'] - excl_s - 2 <= x['t'] <= max(poss['t'] + 2, end)


def _covered(poss, excl, events, excl_s=EXCLUSION_S):
    """Une des exclusions ``excl`` justifie-t-elle la situation de ``poss`` (fin de fenêtre calculée une seule fois) ?"""
    if not excl:
        return False
    end = _poss_end(poss, events)
    return any(_excl_covers(x, poss, events, end, excl_s) for x in excl)


def _poss_end(poss, events):
    """Début de la possession suivante de la même période (sinon début + 35 s) : fin de la fenêtre de ``_excl_covers``.
    P3-89 : calculée une fois par possession (avant : à chaque couple exclusion × possession, O(n³) sur un gros codage)."""
    nxt = [o['t'] for o in events if o['type'] == 'possession' and o is not poss and o['periode'] == poss['periode']
           and o['t'] > poss['t']]
    return min(nxt) if nxt else poss['t'] + 35


def checks(events, pool=None, names=None, shootout=None, rules=None):
    """Liste de messages de cohérence (vide si rien à signaler). ``events`` : lignes du match (hors tirs au but) ;
    ``shootout`` : tirs de la séance de tirs au but (contrôlés à part, P1-55)."""
    names = names or {'A': 'Équipe A', 'B': 'Équipe B'}
    issues = shootout_checks(events, shootout, names)
    # P1-888 : durées de la saison du match (18 s / 28 s depuis juillet 2025) ; sans précision, anciennes règles.
    excl_s = rules.exclusion_s if rules else EXCLUSION_S
    poss_s = rules.possession_s if rules else TIMEOUT_POSSESSION_OVER_S
    # 0 (P1-49). Périodes sans aucun événement codé : trou au milieu (fichier / feuille d'une période oublié à l'import
    #    de plusieurs fichiers) -> totaux du match partiels. (Un codage arrêté avant P4 n'est pas signalé : codage
    #    partiel volontaire fréquent, et la couverture des périodes est déjà affichée.)
    played = sorted({e['periode'] for e in events if isinstance(e['periode'], int) and 1 <= e['periode'] <= REGULAR_PERIODS})
    if played and sum(1 for e in events if e['type'] == 'tir') >= 2 * len(played):
        # Seulement quand les tirs sont codés (≥ 2 par période codée en moyenne) : une période réelle sans aucun tir
        # ni action est quasi impossible ; un codage clairsemé (temps morts seuls…) peut laisser une période vide.
        holes = [p for p in range(1, played[-1]) if p not in played]
        if holes:
            issues.append(f"Aucun événement codé en {', '.join(f'{period_label(p)}' for p in holes)} alors que {period_label(played[-1])} en a — "
                          f"fichier ou feuille de cette période oublié ? Totaux du match partiels.")
    # 0a (P2-125). Durée de période probablement mal réglée : périodes de 8 min (défaut) mais aucun événement codé avant
    #     la 7e minute restante dans aucune des périodes codées (≥ 3 périodes de ≥ 5 événements) -> périodes jeunes de
    #     7 / 6 min probables : temps en tête, temps de jeu, durées de possession comptés sur 8 min sont faussés.
    #     Signalé seulement, la durée n'est jamais changée d'office.
    regular = [e for e in events if isinstance(e['periode'], int) and 1 <= e['periode'] <= REGULAR_PERIODS
               and e.get('chrono') is not None and 'fin_periode_t' in e and 'debut_periode_t' in e]
    if regular:
        length = regular[0]['fin_periode_t'] - regular[0]['debut_periode_t']
        per = {}
        for e in regular:
            per.setdefault(e['periode'], []).append(e['chrono'])
        full = [p for p, cl in per.items() if len(cl) >= 5]
        top = max(e['chrono'] for e in regular)
        if length >= 420 and len(full) >= 3 and top <= length - 60:
            guess = int(-(-top // 60))
            issues.append(f"Aucun événement codé au-delà de {int(top // 60)}:{int(top % 60):02d} restant dans aucune période "
                          f"alors que les périodes durent {length // 60} min — périodes de {guess} min (jeunes) ? Régler "
                          "la durée d'une période, sinon temps en tête, temps de jeu et durées de possession sont faussés.")
    # 0b (P1-139). Faute codée COMMISE dont l'issue dit « obtenue » (codage importé avant la traduction P1-139) : comptée
    #     pour l'équipe de la ligne alors qu'elle a peut-être été obtenue par elle -> à vérifier, jamais inversée ici.
    drawn_words = ('drawn', 'earned', 'obtenu', 'obtenue', 'provoque', 'provoquee', 'subi', 'subie', 'exclusion_obtenue',
                   'penalty_obtenu')
    odd = [e for e in events if e['type'] in ('exclusion', 'penalty_concede', 'faute') and e.get('issue') in drawn_words]
    if odd:
        issues.append(f"{len(odd)} {_pl(len(odd), 'faute codée commise', 'fautes codées commises')} avec l'issue « obtenue » (ex. {_clock(odd[0])}, "
                      f"{names.get(odd[0]['equipe'], odd[0]['equipe'])}, {odd[0]['type']} « {odd[0]['issue']} ») : {_pl(len(odd), 'comptée', 'comptées')} "
                      f"pour l'équipe de la ligne — si la faute a été obtenue, la recoder sur l'équipe fautive.")
    # 0c (P1-142). Même action codée deux fois, une fois de chaque côté (codages enregistrés avant P1-140 / P1-141) :
    #     faute sans fautive avec provocatrice + même faute avec fautive sans provocatrice ; tir arrêté sans tireuse avec
    #     gardienne + tir arrêté avec tireuse sans gardienne, même équipe, même instant -> compté deux fois ? Jamais fusionné ici.
    twice = []
    for e in events:
        if e['type'] in ('exclusion', 'penalty_concede', 'faute') and not e['joueur'] and e.get('joueur2'):
            pair = [x for x in events if x is not e and x['type'] == e['type'] and x['equipe'] == e['equipe']
                    and x['t'] == e['t'] and x['joueur'] and x.get('joueur2') in ('', e['joueur2'])]
        elif e['type'] == 'tir' and e.get('issue') in ('arret', 'but') and not e['joueur'] and e.get('gardienne'):
            pair = [x for x in events if x is not e and x['type'] == 'tir' and x.get('issue') == e['issue']
                    and x['equipe'] == e['equipe'] and x['t'] == e['t'] and x['joueur']
                    and x.get('gardienne') in ('', e['gardienne'])]
        else:
            continue
        if len(pair) == 1:
            twice.append(e)
    if twice:
        e = twice[0]
        issues.append(f"{len(twice)} {_pl(len(twice), 'action peut-être codée', 'actions peut-être codées')} deux fois, une fois de chaque côté (ex. {_clock(e)}, "
                      f"{names.get(e['equipe'], e['equipe'])}, {e['type']} : une ligne sans {'tireuse' if e['type'] == 'tir' else 'fautive'} "
                      f"et une ligne au même instant avec) — {_pl(len(twice), 'comptée', 'comptées')} deux fois : garder une seule ligne complète.")
    # 0d. Même action codée deux fois, la ligne commise ANONYME (ni fautive ni provocatrice ; tir arrêté sans tireuse ni
    #     gardienne) + la ligne « obtenue » (provocatrice / gardienne seule), même équipe, même type, même instant : non
    #     fusionnée à l'import (une double exclusion est possible) -> signalée, jamais fusionnée ici.
    anon_twice = []
    for e in events:
        if e['type'] in ('exclusion', 'penalty_concede', 'faute') and not e['joueur'] and e.get('joueur2'):
            pair = [x for x in events if x is not e and x['type'] == e['type'] and x['equipe'] == e['equipe']
                    and x['t'] == e['t'] and not x['joueur'] and not x.get('joueur2')]
        elif e['type'] == 'tir' and e.get('issue') == 'arret' and not e['joueur'] and e.get('gardienne'):
            pair = [x for x in events if x is not e and x['type'] == 'tir' and x.get('issue') == 'arret'
                    and x['equipe'] == e['equipe'] and x['t'] == e['t'] and not x['joueur'] and not x.get('gardienne')]
        else:
            continue
        if pair:
            anon_twice.append(e)
    if anon_twice:
        e = anon_twice[0]
        who = 'tireuse ni gardienne' if e['type'] == 'tir' else 'fautive ni provocatrice'
        issues.append(f"{len(anon_twice)} {_pl(len(anon_twice), 'action peut-être codée', 'actions peut-être codées')} deux fois (ex. {_clock(e)}, "
                      f"{names.get(e['equipe'], e['equipe'])}, {e['type']} : une ligne sans {who} et une ligne au même "
                      f"instant {'avec la gardienne' if e['type'] == 'tir' else 'avec la provocatrice'}) — {_pl(len(anon_twice), 'comptée', 'comptées')} deux "
                      f"fois si c'est la même action : garder une seule ligne (sinon, double action réelle : rien à faire).")
    # 1. Actions d'une joueuse après sa 3e faute personnelle (exclue pour le reste du match).
    for (team, player), rec in sorted(personal_fouls(events).items()):
        third = rec['definitive']
        if not third:
            continue
        later = [e for e in events if e['equipe'] == team and e['joueur'] == player and e['t'] > third['t']
                 and e['type'] not in ('sortie',)]
        if later:
            issues.append(f"{names[team]} {cap_ref(player)} : {len(later)} {_pl(len(later), 'action codée', 'actions codées')} après sa 3e faute personnelle "
                          f"({_clock(third)}) alors qu'elle est exclue pour le reste du match — numéro ou équipe à vérifier.")
    # 1a (P1-240). Actions après une exclusion pour le reste du match codée comme telle (brutalité, exclusion avec
    #     remplacement : notes posées par app_bridge), avant toute 3e faute personnelle (déjà signalée ci-dessus).
    thirds = {k: rec['definitive'] for k, rec in personal_fouls(events).items() if rec['definitive']}
    flagged = set()
    for x in events:
        k = (x['equipe'], x['joueur'])
        note = (x.get('note') or '').strip().lower()
        if x['type'] != 'exclusion' or not x['joueur'] or k in flagged or not note.startswith(DEFINITIVE_EXCLUSION_NOTES):
            continue
        if k in thirds and thirds[k]['t'] <= x['t']:
            continue
        flagged.add(k)
        later = [e for e in events if (e['equipe'], e['joueur']) == k and e['t'] > x['t'] and e['type'] != 'sortie']
        if later:
            why = next(w for w in DEFINITIVE_EXCLUSION_NOTES if note.startswith(w))
            issues.append(f"{names[x['equipe']]} {cap_ref(x['joueur'])} : {len(later)} {_pl(len(later), 'action codée', 'actions codées')} après son "
                          f"exclusion pour le reste du match ({why}, {_clock(x)}) — numéro ou équipe à vérifier.")
    # 1b (P1-56). Action d'une joueuse exclue pendant ses 20 s d'exclusion (même période), sans but ni changement de
    #     possession codé entre les deux (tir adverse, perte adverse, possession / interception / relance de son
    #     équipe) : elle est dans la zone de réentrée et ne peut pas jouer -> numéro, équipe ou instant à vérifier.
    PLAY = ('tir', 'passe', 'duel', 'interception', 'contre', 'perte')
    early = []
    for x in events:
        if x['type'] != 'exclusion' or not x['joueur']:
            continue
        team, opp = x['equipe'], other_team(x['equipe'])
        for e in events:
            if not (e['periode'] == x['periode'] and 0 < e['t'] - x['t'] <= excl_s):
                continue
            # P1-1422 : la joueuse exclue ne peut pas marquer elle-même le but qui mettrait fin à son exclusion ;
            # son action est regardée AVANT la sortie sur but (avant : son propre but n'était jamais signalé). Son but
            # dans les 3 dernières secondes de l'exclusion reste accepté (chrono saisi à la seconde, réentrée juste avant).
            own_goal_late = e['type'] == 'tir' and e['issue'] == 'but' and e['t'] - x['t'] > excl_s - 3
            if e['equipe'] == team and e['joueur'] == x['joueur'] and e['type'] in PLAY and not own_goal_late:
                early.append((x, e))
                break
            if (e['type'] == 'tir' and (e['equipe'] == opp or e['issue'] == 'but')) \
                    or (e['type'] == 'perte' and e['equipe'] == opp) \
                    or (e['type'] in ('possession', 'interception', 'relance') and e['equipe'] == team
                        and e['joueur'] != x['joueur']):
                break  # but ou changement de possession : l'exclusion peut avoir pris fin
    if early:
        x, e = early[0]
        issues.append(f"{len(early)} {_pl(len(early), 'action', 'actions')} d'une joueuse pendant ses {excl_s} s d'exclusion, sans but ni changement "
                      f"de possession codé entre les deux (1re : {names[x['equipe']]} {cap_ref(x['joueur'])}, exclue à {_clock(x)}, "
                      f"{e['type']} à {_clock(e)}) — numéro, équipe ou instant à vérifier.")
    # 1d (P1-1425). Les contrôles 1 / 1a / 1b ne regardaient que la joueuse de la ligne : une passeuse (passe décisive), une
    #     receveuse ou une provocatrice déjà exclue pour le reste du match, ou une passeuse / receveuse dans ses 20 s
    #     d'exclusion sans but ni changement de possession codé entre les deux (comme 1b), passait sans un mot.
    gone = {}
    for k, rec in thirds.items():
        gone[k] = rec
    for x in events:
        note = (x.get('note') or '').strip().lower()
        k = (x['equipe'], x['joueur'])
        if x['type'] == 'exclusion' and x['joueur'] and note.startswith(DEFINITIVE_EXCLUSION_NOTES) \
                and (k not in gone or x['t'] < gone[k]['t']):
            gone[k] = x
    ROLE2 = {'tir': 'passeuse', 'passe': 'receveuse'}
    second = []
    for e in events:
        p2 = e.get('joueur2')
        team2 = _second_player_team(e)
        if not p2 or team2 not in ('A', 'B'):
            continue
        k = (team2, p2)
        if k in gone and gone[k]['t'] < e['t']:
            second.append((gone[k], e, 'pour le reste du match'))
            continue
        if e['type'] not in ROLE2:
            continue  # faute provoquée : son équipe a sans doute repris le ballon (réentrée), comme 1b
        opp2 = other_team(team2)
        for x in events:
            if x['type'] != 'exclusion' or (x['equipe'], x['joueur']) != k or x['periode'] != e['periode'] \
                    or not (0 < e['t'] - x['t'] <= excl_s):
                continue
            if e['type'] == 'tir' and e.get('issue') == 'but' and e['t'] - x['t'] > excl_s - 3:
                continue  # tolérance de saisie, comme pour son propre but (P1-1422)
            ended = any(o['periode'] == x['periode'] and x['t'] < o['t'] < e['t'] and (
                (o['type'] == 'tir' and (o['equipe'] == opp2 or o['issue'] == 'but'))
                or (o['type'] == 'perte' and o['equipe'] == opp2)
                or (o['type'] in ('possession', 'interception', 'relance') and o['equipe'] == team2 and o['joueur'] != p2))
                for o in events)
            if not ended:
                second.append((x, e, f'pendant ses {excl_s} s'))
                break
    if second:
        x, e, when = second[0]
        role = ROLE2.get(e['type'], 'provocatrice')
        what = 'passe décisive' if e['type'] == 'tir' and e.get('issue') == 'but' else e['type']
        n = len(second)
        issues.append(f"{_pl(n, f'{n} action', f'{n} actions')} avec une joueuse exclue en 2e joueuse (passeuse, receveuse ou provocatrice ; "
                      f"1re : {names[x['equipe']]} {cap_ref(x['joueur'])}, exclue {when} à {_clock(x)}, {role} ({what}) à {_clock(e)}) — "
                      "numéro ou équipe à vérifier ; passe décisive ou faute provoquée peut-être créditée à tort.")
    # 1c (P1-1423). Même faute personnelle (exclusion, ou penalty concédé) de la même joueuse codée deux fois au même
    #     instant ou pendant ses 20 s d'exclusion, sans but ni changement de possession codé entre les deux : la joueuse
    #     est dans la zone de réentrée -> doublon probable (deux clics, deux fichiers), qui compte 2 fautes personnelles
    #     (3e faute avancée). Jamais fusionné ici (P1-1050 : deux lignes du même type au même instant ne le sont pas).
    twice_fouls = []
    for i, x in enumerate(events):
        if x['type'] not in PERSONAL_FOUL_TYPES or not x['joueur']:
            continue
        team, opp = x['equipe'], other_team(x['equipe'])
        for j, e in enumerate(events):
            if j == i or e['periode'] != x['periode'] or not (0 <= e['t'] - x['t'] <= excl_s):
                continue
            if e['t'] == x['t'] and j < i:
                continue  # même instant : la paire n'est comptée qu'une fois, depuis sa 1re ligne
            if e['type'] == x['type'] and e['equipe'] == team and e['joueur'] == x['joueur']:
                twice_fouls.append((x, e))
                break
            if e['t'] > x['t'] and ((e['type'] == 'tir' and (e['equipe'] == opp or e['issue'] == 'but'))
                                    or (e['type'] == 'perte' and e['equipe'] == opp)
                                    or (e['type'] in ('possession', 'interception', 'relance') and e['equipe'] == team)):
                break  # but ou changement de possession : réentrée possible, nouvelle faute possible
    if twice_fouls:
        x, e = twice_fouls[0]
        what = 'exclusion' if x['type'] == 'exclusion' else 'penalty concédé'
        when = f"au même instant ({_clock(x)})" if e['t'] == x['t'] else f"à {_g(e['t'] - x['t'])} s d'écart ({_clock(x)} puis {_clock(e)})"
        n = len(twice_fouls)
        issues.append(f"{_pl(n, f'{n} faute personnelle peut-être codée', f'{n} fautes personnelles peut-être codées')} deux fois (1re : "
                      f"{names[x['equipe']]} {cap_ref(x['joueur'])}, {what} {when}, sans but ni changement de possession codé "
                      f"entre les deux{', pendant son exclusion' if x['type'] == 'exclusion' else ''}) — doublon probable : 2 fautes personnelles comptées, à vérifier.")
    # 2. Bonnets hors 1–14.
    rules_2025 = bool(rules) and rules.exclusion_s == 18
    bad_caps = Counter()
    for e in events:
        for key in ('joueur', 'joueur2'):
            cap = e.get(key) or ''
            if cap.isdecimal() and int(cap) not in CAPS:
                bad_caps[(_second_player_team(e) if key == 'joueur2' else e['equipe'], cap,
                          _SECOND_ROLE.get(e['type'], '2e joueuse') if key == 'joueur2' else '')] += 1
        # P1-224 : bonnet de la gardienne adverse (colonne « gardienne » d'un tir) hors 1–14 : avant, une gardienne
        # « #99 » apparaissait dans le tableau des gardiennes sans aucun signalement.
        keeper = (e.get('gardienne') or '').strip()
        if keeper.isdecimal() and int(keeper) not in CAPS and e['equipe'] in ('A', 'B'):
            bad_caps[(other_team(e['equipe']), keeper, '')] += 1
    for (team, cap, role), n in sorted(bad_caps.items()):
        # P2-760 : avant, « Bonnet #0 (joueur2) » (nom de colonne interne, équipe tue) pour une passeuse / receveuse.
        who = ', '.join(w for w in (role, names.get(team, '')) if w) or 'joueuse'
        # P3-890 : 15 = 3e gardienne des tournois à 15 joueuses (World Aquatics 2026, art. 21.4.6.4 ; FFN, art. 12.1).
        tail = (" ; le 15 n'existe que pour une 3e gardienne, dans certains tournois" if rules_2025 and int(cap) == 15 else '')
        issues.append(f"Bonnet #{cap} ({who}) utilisé {n} fois : les bonnets vont de 1 à 14{tail}.")
    # 2a (P2-1431). Gardienne d'un tir (colonne « gardienne ») codée avec un bonnet de joueuse de CHAMP (2–12, 14) : ses
    #     arrêts / buts encaissés comptent dans le tableau des gardiennes (bonnet de la tireuse ou d'une défenseuse qui
    #     contre saisi dans la mauvaise colonne ?). Signalé seulement si sûr : la même équipe a aussi une gardienne codée
    #     1 / 13 / 15, ou au moins 3 bonnets de champ différents y sont codés en gardienne. Rien n'est corrigé.
    #     P2-1433 : même contrôle pour une RELANCE (action de gardienne, colonne « joueur ») codée avec un bonnet de champ.
    keeper_caps = {}
    for e in events:
        if e['equipe'] not in ('A', 'B'):
            continue
        if e['type'] == 'tir':
            keeper, team, kind = (e.get('gardienne') or '').strip(), other_team(e['equipe']), 'tir'
        elif e['type'] == 'relance':
            keeper, team, kind = (e.get('joueur') or '').strip(), e['equipe'], 'relance'
        else:
            continue
        if keeper.isdecimal() and int(keeper) in CAPS:
            keeper_caps.setdefault(team, {}).setdefault(str(int(keeper)), Counter())[kind] += 1
    for team, seen in sorted(keeper_caps.items()):
        field = sorted((c for c in seen if c not in ('1', '13', '15')), key=int)
        if field and (any(c in ('1', '13', '15') for c in seen) or len(field) >= 3):
            def _uses(c):
                return ', '.join(_pl(n, f'1 {kind}', f'{n} {kind}s') for kind, n in sorted(seen[c].items(), key=lambda kv: kv[0] != 'tir'))
            refs = ', '.join(f"{cap_ref(c)} ({_uses(c)})" for c in field)
            issues.append(f"{names[team]} : gardienne codée avec {_pl(len(field), 'un bonnet', 'des bonnets')} de joueuse de champ ({refs}) "
                          "— les gardiennes portent les bonnets 1 et 13 : bonnet d'une autre joueuse saisi dans la colonne « gardienne » "
                          "ou pour une relance ? Tableau des gardiennes (arrêts, buts encaissés, relances) à vérifier.")
    # 2b. Même équipe identifiée tantôt par numéro, tantôt par nom (fichiers d'outils différents).
    for team in ('A', 'B'):
        # P1-281 : le « joueur » d'une ligne temps mort (décision de l'entraîneur : « temps_mort », « coach »…) n'est pas
        # une joueuse ; avant, il déclenchait à tort l'alerte « identifiées à la fois par numéro et par nom ».
        ids = {e['joueur'] for e in events if e['equipe'] == team and e['joueur'] and e['type'] != 'temps_mort'}
        caps = sorted(i for i in ids if i.isdecimal())
        named = sorted(i for i in ids if not i.isdecimal())
        # Lacune passage 73 : « GB » / « GK » (gardienne) importé tel quel, compté comme une joueuse à part, sans dire
        # qu'il s'agit probablement de la gardienne (bonnet 1 ou 13 : indiscernable, jamais deviné).
        keepers = sorted({i for i in ids | {e.get('gardienne') or '' for e in events if e['equipe'] == other_team(team)}
                          if _norm_label(i) in KEEPER_LABELS})
        if keepers:
            issues.append(f"{names[team]} : joueuse codée « {', '.join(keepers)} » (gardienne probable) — comptée à part de "
                          f"ses lignes numérotées ; bonnet 1 ou 13 indiscernable"
                          f"{' (depuis 2025, une remplaçante peut aussi porter un bonnet rouge de 2 à 14)' if rules_2025 else ''}"
                          f" : remplacer par son numéro pour réunir ses "
                          f"statistiques (arrêts, relances, fautes).")
            named = [i for i in named if i not in keepers]
        if caps and named:
            issues.append(f"{names[team]} : joueuses identifiées à la fois par numéro ({', '.join('#' + c for c in caps[:4])}…) et par nom "
                          f"({', '.join(named[:3])}…) — une même joueuse peut être comptée deux fois ; harmoniser avant de lire les stats individuelles.")
    # 3. Possessions « but » vs tirs « but » (quand les deux sont codés).
    for team in ('A', 'B'):
        poss_goals = sum(1 for e in events if e['type'] == 'possession' and e['equipe'] == team and e['issue'] == 'but')
        shot_goals = sum(1 for e in events if e['type'] == 'tir' and e['equipe'] == team and e['issue'] == 'but')
        has_poss = any(e['type'] == 'possession' and e['equipe'] == team for e in events)
        # P1-277 : un penalty converti suit une possession terminée par « penalty_obtenu » (issue documentée) : son
        # but n'a pas à clore une possession « but ». Jusqu'à min(penalties convertis, possessions « penalty_obtenu »)
        # buts de tir sans possession « but » sont donc cohérents (avant : « une ligne manque d'un côté » à tort).
        pen_goals = sum(1 for e in events if e['type'] == 'tir' and e['equipe'] == team and e['issue'] == 'but'
                        and e.get('situation') == 'penalty')
        pen_poss = sum(1 for e in events if e['type'] == 'possession' and e['equipe'] == team
                       and e['issue'] == 'penalty_obtenu')
        covered = min(pen_goals, pen_poss)
        if has_poss and poss_goals and not (shot_goals - covered <= poss_goals <= shot_goals):
            issues.append(f"{names[team]} : {_pl(shot_goals, f'{shot_goals} tir', f'{shot_goals} tirs')} « but » mais {_pl(poss_goals, f'{poss_goals} possession terminée', f'{poss_goals} possessions terminées')} par un but — "
                          f"le score retenu est celui des tirs ; une ligne manque d'un côté.")
    # 3b (P1-47). Possessions terminées par une exclusion / un penalty obtenu plus nombreuses que les exclusions /
    #     penalties codés pour l'adversaire : exclusions obtenues, supériorités et fautes personnelles sous-comptées.
    #     (L'inverse est normal : une exclusion peut être codée sans clore la possession.)
    for team in ('A', 'B'):
        opp = 'B' if team == 'A' else 'A'
        for issue, ftype, label, issue_fr, ftype_fr in (  # P3-70 : libellés de la page de codage, pas les codes
                ('exclusion_obtenue', 'exclusion', 'exclusion', 'exclusion obtenue', 'exclusion'),
                ('penalty_obtenu', 'penalty_concede', 'penalty', 'penalty obtenu', 'penalty concédé')):
            n_poss = sum(1 for e in events if e['type'] == 'possession' and e['equipe'] == team and e['issue'] == issue)
            n_lines = sum(1 for e in events if e['type'] == ftype and e['equipe'] == opp)
            if n_poss > n_lines:
                issues.append(f"{names[team]} : {_pl(n_poss, f'{n_poss} possession terminée', f'{n_poss} possessions terminées')} par « {issue_fr} » mais "
                              f"{_pl(n_lines, f'{n_lines} ligne', f'{n_lines} lignes')} « {ftype_fr} » {_pl(n_lines, 'codée', 'codées')} pour {names[opp]} — {label}s d'équipe comptées d'après les possessions, "
                              f"mais fautes personnelles sous-comptées (fautive inconnue)"
                              f"{' et occasions de supériorité possiblement sous-comptées' if ftype == 'exclusion' else ''} ; "
                              f"coder la ligne « {ftype_fr} » (avec la fautive).")
    # 4. Deux buts de la même équipe au même instant (doublon probable).
    seen = Counter((e['periode'], e['chrono'], e['equipe']) for e in events if e['type'] == 'tir' and e['issue'] == 'but')
    for (p, c, team), n in sorted(seen.items()):
        if n > 1:
            issues.append(f"{names[team]} : {n} buts codés au même instant ({period_label(p)} {int(c) // 60:02d}:{int(c) % 60:02d}) — doublon probable.")
    # 4 bis (P2-1424). Même tir non marqué (même tireuse, même équipe, même issue) codé deux fois au même instant : un
    #     second tir de la même joueuse dans la même seconde est quasi impossible -> doublon probable (deux clics, ligne
    #     présente dans deux fichiers) qui gonfle tirs, arrêts / tirs cadrés. Les buts ont leur propre contrôle (4).
    #     Signalé seulement, jamais fusionné.
    same_shot = Counter((e['periode'], e['chrono'], e['equipe'], e['joueur'], e.get('issue')) for e in events
                        if e['type'] == 'tir' and e.get('issue') != 'but' and e['joueur'] and e.get('chrono') is not None)
    dup_shots = sorted((k, n) for k, n in same_shot.items() if n > 1)
    if dup_shots:
        (p, c, team, player, issue), n = dup_shots[0]
        more = len(dup_shots) - 1
        issues.append(f"{names[team]} {cap_ref(player)} : {n} tirs « {ISSUE_LABEL.get(issue, issue or 'sans issue').lower()} » codés au même instant "
                      f"({period_label(p)} {int(c) // 60:02d}:{int(c) % 60:02d})"
                      f"{_pl(more, f' (et {more} autre cas)', f' (et {more} autres cas)') if more else ''} — doublon probable : "
                      "tirs (et arrêts / tirs cadrés) comptés en trop, à vérifier.")
    # 4 ter (P2-1427). Même tireuse, deux tirs au même instant avec des issues DIFFÉRENTES (ex. « hors cadre » puis « but ») :
    #     un seul tir, codé deux fois avec deux issues (correction ajoutée sans effacer la 1re ligne) -> tirs comptés en
    #     trop et réussite faussée. Le contrôle 4 bis ne regardait que la même issue. Signalé, rien n'est retiré.
    shot_issues = defaultdict(set)
    for e in events:
        if e['type'] == 'tir' and e['joueur'] and e.get('chrono') is not None and e['equipe'] in ('A', 'B'):
            shot_issues[(e['periode'], e['chrono'], e['equipe'], e['joueur'])].add(e.get('issue'))
    mixed = sorted(((k, v) for k, v in shot_issues.items() if len(v) > 1), key=lambda kv: (kv[0][0], -kv[0][1]))  # ordre du match (chrono décroissant)
    if mixed:
        (p, c, team, player), iss = mixed[0]
        more = len(mixed) - 1
        labels = ' / '.join(ISSUE_LABEL.get(i, i or 'sans issue').lower() for i in sorted(iss, key=lambda i: i or ''))
        issues.append(f"{names[team]} {cap_ref(player)} : tirs aux issues différentes ({labels}) codés au même instant "
                      f"({period_label(p)} {int(c) // 60:02d}:{int(c) % 60:02d})"
                      f"{_pl(more, f' (et {more} autre cas)', f' (et {more} autres cas)') if more else ''} — un seul tir codé deux fois "
                      "avec deux issues ? Tirs comptés en trop et réussite faussée : garder la bonne ligne, à vérifier.")
    # 4 quater (P2-1440). Même action (hors tirs, exclusions / penalties, sprints, entrées / sorties, qui ont leurs propres
    #     contrôles) codée deux fois À L'IDENTIQUE au même instant : même période, chrono, équipe, bonnet, type, issue,
    #     situation et 2e joueuse. Les doublons entre fichiers sont déjà ignorés à l'import ; ceux d'un même fichier (deux
    #     clics, ligne copiée) étaient gardés sans rien dire -> pertes, interceptions, fautes, passes… comptées deux fois.
    #     Pas de signalement quand les instants ne sont pas saisis (presque toutes les actions au même instant, 4').
    #     Signalé seulement, rien n'est retiré.
    dup_kinds = ('perte', 'interception', 'faute', 'contre', 'passe', 'duel', 'relance', 'possession', 'temps_mort')
    timed_all = [e for e in events if e.get('chrono') is not None and e.get('periode') is not None]
    untimed = (len(timed_all) >= 4
               and Counter((e['periode'], e['chrono']) for e in timed_all).most_common(1)[0][1] >= 0.8 * len(timed_all))
    same_action = Counter((e['periode'], e['chrono'], e['equipe'], e['joueur'], e['type'], e.get('issue') or '',
                           e.get('situation') or '', e.get('joueur2') or '')
                          for e in timed_all if e['type'] in dup_kinds and e['equipe'] in ('A', 'B'))
    dup_actions = sorted(((k, n) for k, n in same_action.items() if n > 1), key=lambda kv: (kv[0][0], -kv[0][1]))
    if dup_actions and not untimed:
        (p, c, team, player, kind, issue, _sit, _p2), n = dup_actions[0]
        extra = sum(n - 1 for _, n in dup_actions)
        what = TYPE_LABEL.get(kind, kind).lower() + (f" « {ISSUE_LABEL.get(issue, issue).lower()} »" if issue else '')
        issues.append(f"{_pl(extra, '1 action codée', f'{extra} actions codées')} en double à l'identique au même instant (1re : {what} "
                      f"{cap_ref(player) + ' ' if player else ''}de {names[team]} à {period_label(p)} {int(c) // 60:02d}:{int(c) % 60:02d}"
                      f"{', ' + str(n) + ' fois' if n > 2 else ''}) — doublon probable (deux clics, ligne copiée) : "
                      "comptée plusieurs fois dans les statistiques (pertes, interceptions, fautes, passes…), garder une seule ligne, à vérifier.")
    # 4' (P1-1244). Instants non saisis : codage fait sans chrono synchronisé (lecteur vidéo indisponible, chrono du tableau
    #     jamais réglé) -> toutes les actions au même instant. Ordre des actions, évolution du score, temps en tête et durées
    #     de possession sont alors calculés sur des instants faux : signalé, rien n'est corrigé.
    timed = [e for e in events if e.get('chrono') is not None and e.get('periode') is not None]
    goal_teams = defaultdict(set)
    for e in timed:
        if e['type'] == 'tir' and e['issue'] == 'but' and e['equipe'] in ('A', 'B'):
            goal_teams[(e['periode'], e['chrono'])].add(e['equipe'])
    both = sorted(k for k, t in goal_teams.items() if len(t) == 2)
    if both:
        p, c = both[0]
        issues.append(f"{names['A']} et {names['B']} marquent au même instant ({period_label(p)} {int(c) // 60:02d}:{int(c) % 60:02d}"
                      f"{', et ' + _pl(len(both) - 1, f'{len(both) - 1} autre instant', f'{len(both) - 1} autres instants') if len(both) > 1 else ''}) — impossible (reprise au centre "
                      "après un but) : instant non saisi ou erroné ? Évolution du score et temps en tête faussés.")
    if len(timed) >= 4:
        (p, c), n = Counter((e['periode'], e['chrono']) for e in timed).most_common(1)[0]
        if n >= 0.8 * len(timed):
            issues.append(f"{n} actions sur {len(timed)} codées au même instant ({period_label(p)} {int(c) // 60:02d}:{int(c) % 60:02d}) — "
                          "chrono non saisi ou non synchronisé pendant le codage ? Ordre des actions, évolution du score, "
                          "temps en tête et durées de possession non fiables : corriger les instants dans « Coder le match ».")
    # 4a (P1-57). Deux buts de la même équipe à moins de 3 s de jeu d'écart (instants différents, même période) :
    #     après un but, l'adversaire remet en jeu au centre avec le ballon -> rebut quasi impossible ; doublon
    #     probable avec une faute de frappe sur le chrono.
    team_goals = [e for e in events if e['type'] == 'tir' and e['issue'] == 'but']
    close = [(a, b) for a in team_goals for b in team_goals
             if a['equipe'] == b['equipe'] and a['periode'] == b['periode'] and 0 < b['t'] - a['t'] <= 3]
    for a, b in close[:3]:
        issues.append(f"{names[a['equipe']]} : deux buts à {_g(b['t'] - a['t'])} s de jeu d'écart ({_clock(a)} puis {_clock(b)}) "
                      f"alors que l'adversaire remet en jeu après un but — doublon probable (chrono mal saisi), à vérifier.")
    # 4a bis (P2-529). Tir codé dans les toutes premières secondes d'une période (chrono = durée de la période, « 0:00 »
    #     écoulé) : chaque période s'ouvre par le sprint au centre, aucun tir n'est possible avant. Chrono mal saisi
    #     (temps écoulé noté dans une colonne « temps restant », ou l'inverse) -> score, temps en tête et fenêtres de
    #     supériorité faussés. Signalé seulement, jamais corrigé.
    early = [e for e in events if e['type'] == 'tir' and 'debut_periode_t' in e and e.get('t') is not None
             and 0 <= e['t'] - e['debut_periode_t'] < EARLY_SHOT_S]
    if early:
        n = len(early)
        issues.append(f"{_pl(n, f'{n} tir codé', f'{n} tirs codés')} dans les {EARLY_SHOT_S} premières secondes d'une "
                      f"période (1er : {_clock(early[0])}, {names[early[0]['equipe']]}) alors que chaque période commence "
                      f"par le sprint — chrono mal saisi (temps écoulé et temps restant inversés ?), à vérifier.")
    # P1-891 : exclusions simultanées des deux équipes = égalité numérique : elles ne justifient aucune situation 6c5 / 5c6.
    from analytics.advanced import man_down_exclusions
    # 4b. Buts en supériorité plus nombreux que les supériorités codées (exclusions adverses / possessions 6c5).
    for team in ('A', 'B'):
        opp = 'B' if team == 'A' else 'A'
        # Période par période, comme le compte des occasions (P1-127) : possessions 6c5 de la période, sinon
        # exclusions adverses ; une période sans assez de supériorités codées pour ses buts suffit à signaler.
        by = {}
        for e in events:
            k = (1 if e['type'] == 'tir' and e['equipe'] == team and e['issue'] == 'but' and e['situation'] == 'superiorite'
                 else 2 if e['type'] == 'possession' and e['equipe'] == team and e['situation'] == 'superiorite'
                 else 0)
            if k:
                by.setdefault(e['periode'], [0, 0, 0, 0])[k] += 1
        for e in man_down_exclusions(events, opp, excl_s):
            by.setdefault(e['periode'], [0, 0, 0, 0])[3] += 1
        # P1-161 : le message nomme les périodes en défaut ; avant, « 2 buts pour 6 supériorités » (totaux du match)
        # semblait cohérent alors que la P4 comptait 2 buts pour 1 exclusion.
        # P1-283 : tirs ratés codés « superiorite » aussi (une attaque en surnombre suppose une exclusion adverse).
        from analytics.advanced import situation_attempts
        attempts = situation_attempts(events, team, 'superiorite')
        # P1-284 : tir adverse codé « inferiorite » = l'adversaire attaque à 5 contre 6 pendant une supériorité de l'équipe.
        opp_inf = situation_attempts(events, opp, 'inferiorite')
        for e in attempts + opp_inf:
            by.setdefault(e['periode'], [0, 0, 0, 0])
        own_tries, opp_tries = Counter(e['periode'] for e in attempts), Counter(e['periode'] for e in opp_inf)
        tries = Counter({p: max(own_tries[p], opp_tries[p]) for p in set(own_tries) | set(opp_tries)})
        short = [(p, max(c[1], tries[p]), c[2] or c[3]) for p, c in sorted(by.items())
                 if max(c[1], tries[p]) > (c[2] or c[3])]
        goals_in = {p: c[1] for p, c in by.items()}
        # P1-273 : plusieurs buts en supériorité dans les 4 min d'une brutalité adverse (un but n'y met pas fin) sont
        # cohérents avec UNE exclusion codée : la période n'est plus signalée « exclusions probablement non codées ».
        if short:
            from analytics.advanced import floor_from_brutality
            mu_poss = [e for e in events if e['type'] == 'possession' and e['equipe'] == team and e['situation'] == 'superiorite']
            opp_excl = man_down_exclusions(events, opp, excl_s)
            short = [s for s in short if not floor_from_brutality(mu_poss, opp_excl, [
                e for e in events if e['type'] == 'tir' and e['equipe'] == team and e['issue'] == 'but'
                and e['situation'] == 'superiorite' and e['periode'] == s[0]], [e for e in attempts if e['periode'] == s[0]],
                [e for e in opp_inf if e['periode'] == s[0]])]
        if short:
            def _what(p, g):
                if g > goals_in[p]:  # P1-283 : plancher dû aux tirs ratés en supériorité
                    buts = _pl(goals_in[p], f'{goals_in[p]} but', f'{goals_in[p]} buts')
                    if own_tries[p] < opp_tries[p]:  # P1-284 : attestées par des tirs adverses à 5 contre 6
                        return (f"{_pl(g, f'{g} supériorité attestée', f'{g} supériorités attestées')} par des tirs de "
                                f"{names[opp]} codés « inferiorite » ({buts} en supériorité)")
                    return (f"{_pl(g, f'{g} attaque', f'{g} attaques')} en supériorité (tirs codés « superiorite », "
                            f"{buts})")
                return f"{_pl(g, f'{g} but', f'{g} buts')} en supériorité"
            detail = ' ; '.join(f"{period_label(p)} : {_what(p, g)} pour {_pl(n, f'{n} supériorité codée', f'{n} supériorités codées')}" for p, g, n in short)
            issues.append(f"{names[team]} : {detail} (exclusions adverses ou possessions 6c5 de la période) — "
                          f"exclusions probablement non codées ; les occasions de supériorité sont comptées au "
                          f"moins égales aux {'attaques' if any(g > goals_in[p] for p, g, _ in short) else 'buts'}.")
    # 4b2. Tir « en supériorité » sans exclusion adverse codée dans les 20 s de jeu précédentes (même période), quand
    #      l'équipe adverse a des exclusions codées (sinon le contrôle 4b suffit) : situation ou exclusion à vérifier.
    for team in ('A', 'B'):
        opp = 'B' if team == 'A' else 'A'
        excl = man_down_exclusions(events, opp, excl_s)
        if not excl:
            continue
        lonely = [e for e in events if e['type'] == 'tir' and e['equipe'] == team and e['situation'] == 'superiorite'
                  and not any(_excl_window(x, e, excl_s) for x in excl)]
        if lonely:
            issues.append(f"{names[team]} : {_pl(len(lonely), f'{len(lonely)} tir', f'{len(lonely)} tirs')} « en supériorité » sans exclusion adverse codée dans les "
                          f"{excl_s} s précédentes (1er : {_clock(lonely[0])}) — situation ou exclusion à vérifier.")
        # P1-169. Même contrôle pour les possessions saisies 6c5 : avant, seule la ligne de tir était vérifiée, et une
        # possession « supériorité » sans exclusion adverse gonflait les occasions de supériorité sans alerte.
        # L'exclusion est souvent codée à la fin de la possession précédente, au même instant ou juste avant.
        lonely_p = [e for e in events if e['type'] == 'possession' and e['equipe'] == team
                    and e['situation'] == 'superiorite'
                    and not _covered(e, excl, events, excl_s)]
        if lonely_p:
            issues.append(f"{names[team]} : {_pl(len(lonely_p), f'{len(lonely_p)} possession', f'{len(lonely_p)} possessions')} « en supériorité » sans exclusion adverse "
                          f"codée dans les {excl_s} s précédentes ni pendant la possession (1re : {_clock(lonely_p[0])}) — occasions de "
                          "supériorité possiblement surcomptées : situation ou exclusion à vérifier.")
    # 4b3 (P1-42). Symétrique : tir « en infériorité » sans exclusion de l'équipe qui tire codée dans les 20 s de jeu
    #      précédentes (même période), quand cette équipe a des exclusions codées.
    for team in ('A', 'B'):
        own = man_down_exclusions(events, team, excl_s)
        if not own:
            continue
        lonely = [e for e in events if e['type'] == 'tir' and e['equipe'] == team and e['situation'] == 'inferiorite'
                  and not any(_excl_window(x, e, excl_s) for x in own)]
        if lonely:
            issues.append(f"{names[team]} : {_pl(len(lonely), f'{len(lonely)} tir', f'{len(lonely)} tirs')} « en infériorité » sans exclusion de l'équipe codée dans les "
                          f"{excl_s} s précédentes (1er : {_clock(lonely[0])}) — situation ou exclusion à vérifier.")
        lonely_p = [e for e in events if e['type'] == 'possession' and e['equipe'] == team
                    and e['situation'] == 'inferiorite'
                    and not _covered(e, own, events, excl_s)]
        if lonely_p:
            issues.append(f"{names[team]} : {_pl(len(lonely_p), f'{len(lonely_p)} possession', f'{len(lonely_p)} possessions')} « en infériorité » sans exclusion de l'équipe "
                          f"codée dans les {excl_s} s précédentes ni pendant la possession (1re : {_clock(lonely_p[0])}) — situation ou "
                          "exclusion à vérifier.")
    # 4b4 (P1-113). Inverse de 4b2 : tir saisi « jeu placé » (6c6) dans les 20 s de jeu qui suivent une exclusion
    #      adverse (même période), sans but, sans exclusion de l'équipe qui tire, sans tir ni possession adverse codés
    #      entre les deux (l'exclusion durait donc encore) : supériorité probablement codée en jeu placé (occasions et
    #      % de supériorité faussés). Signalé seulement : l'exclusion a pu finir plus tôt (ballon récupéré non codé).
    for team in ('A', 'B'):
        opp = 'B' if team == 'A' else 'A'
        excl = man_down_exclusions(events, opp, excl_s)
        if not excl:
            continue

        def _still_man_up(x, shot):
            if _is_brutality(x):
                # P1-271 : brutalité = 4 min d'infériorité que ni un but ni le ballon récupéré n'interrompent ; seule une
                # exclusion de l'équipe qui tire dans les 20 s précédant le tir rétablit le 6 contre 6.
                return 0 < shot['t'] - x['t'] <= BRUTALITY_MAN_DOWN_S and not any(
                    o['type'] == 'exclusion' and o['equipe'] == team and _excl_window(o, shot, excl_s) for o in events)
            if x['periode'] != shot['periode'] or not 0 < shot['t'] - x['t'] <= excl_s:
                return False
            return not any(
                o is not shot and o['periode'] == shot['periode'] and x['t'] <= o['t'] < shot['t'] and (
                    (o['type'] == 'tir' and (o['issue'] == 'but' or o['equipe'] == opp))
                    or (o['type'] == 'possession' and o['equipe'] == opp)
                    or (o['type'] == 'exclusion' and o['equipe'] == team))
                for o in events)

        placed = [e for e in events if e['type'] == 'tir' and e['equipe'] == team and e['situation'] == 'jeu_place']
        # P2-474 : aucune situation de jeu codée dans le match -> « jeu placé » = valeur par défaut, pas une saisie.
        saisi = any(e['type'] in ('tir', 'possession')
                    and e['situation'] not in ('', 'jeu_place', 'non_codee', 'penalty', 'tirs_au_but') for e in events)
        what = (lambda n: _pl(n, f'{n} tir saisi', f'{n} tirs saisis') + ' « jeu placé »') if saisi else (
            lambda n: _pl(n, f'{n} tir', f'{n} tirs') + ' sans situation codée (« jeu placé » par défaut : aucune situation '
            'de jeu codée dans le match)')
        even = [e for e in placed if any(_still_man_up(x, e) for x in excl if not _is_brutality(x))]
        brutal = [e for e in placed if e not in even and any(_still_man_up(x, e) for x in excl if _is_brutality(x))]
        if brutal:
            issues.append(f"{names[team]} : {what(len(brutal))} dans les 4 min de jeu qui "
                          f"suivent une brutalité adverse (remplaçante seulement après 4 min, même après un but) sans "
                          f"exclusion de l'équipe qui tire (1er : {_clock(brutal[0])}) — supériorité probable : situation à vérifier.")
        if even:
            issues.append(f"{names[team]} : {what(len(even))} dans les {excl_s} s qui suivent "
                          f"une exclusion adverse, sans but ni ballon adverse codé entre les deux (1er : {_clock(even[0])}) "
                          "— supériorité probable : situation à vérifier.")
    # 4c. Tirs de penalty plus nombreux que les fautes de penalty adverses codées.
    for team in ('A', 'B'):
        opp = 'B' if team == 'A' else 'A'
        pen_shots = sum(1 for e in events if e['type'] == 'tir' and e['equipe'] == team and e['situation'] == 'penalty')
        pen_fouls = sum(1 for e in events if e['type'] == 'penalty_concede' and e['equipe'] == opp)
        if pen_shots > pen_fouls:
            issues.append(f"{names[team]} : {_pl(pen_shots, f'{pen_shots} tir', f'{pen_shots} tirs')} de penalty pour {_pl(pen_fouls, f'{pen_fouls} faute de penalty adverse codée', f'{pen_fouls} fautes de penalty adverses codées')} — "
                          "« penalties obtenus » / « concédés » comptés d'après les tirs, mais fautes personnelles adverses "
                          "sous-comptées (fautive inconnue) ; fautes probablement non codées.")
        # 4c bis (P1-1406). L'inverse : fautes de penalty adverses codées sans tir de penalty de l'équipe (« penalties
        #     obtenus 1 » sans aucun tir de penalty, et « Aucune incohérence détectée »). Seulement quand les tirs
        #     manqués de l'équipe sont codés (codage des seuls buts : un penalty manqué n'y figure jamais). Signalé, rien
        #     n'est retiré : un penalty n'est pas tiré si l'attaquante marque malgré la faute (avantage).
        elif pen_fouls > pen_shots and any(e['type'] == 'tir' and e['equipe'] == team and e['issue'] != 'but'
                                           for e in events):
            first = next(e for e in events if e['type'] == 'penalty_concede' and e['equipe'] == opp)
            when = f" (1re : {_clock(first)})" if first.get('chrono') is not None else ''
            issues.append(f"{names[team]} : {_pl(pen_fouls, f'{pen_fouls} faute de penalty adverse codée', f'{pen_fouls} fautes de penalty adverses codées')}{when} "
                          f"pour {_pl(pen_shots, f'{pen_shots} tir', f'{pen_shots} tirs')} de penalty — penalty tiré non codé, ou "
                          "codé sans la situation « penalty » (sauf but marqué malgré la faute) : réussite sur penalty à vérifier.")
    # 4c ter (P2-1426). Tir de penalty dont la seule faute de penalty codée juste avant (≤ 30 s, même période) est celle de
    #     l'équipe qui tire : une équipe ne tire pas le penalty qu'elle a concédé -> équipe du tir ou de la faute inversée
    #     (le contrôle 4c ne disait que « fautes probablement non codées »). Signalé, rien n'est inversé.
    swapped = []
    for e in events:
        if e['type'] != 'tir' or e.get('situation') != 'penalty' or e['equipe'] not in ('A', 'B') or e.get('t') is None:
            continue
        before = [f for f in events if f['type'] == 'penalty_concede' and f['periode'] == e['periode']
                  and f.get('t') is not None and 0 <= e['t'] - f['t'] <= 30]
        if before and all(f['equipe'] == e['equipe'] for f in before):
            swapped.append((max(before, key=lambda f: f['t']), e))
    if swapped:
        f, e = swapped[0]
        n = len(swapped)
        issues.append(f"{_pl(n, f'{n} tir de penalty', f'{n} tirs de penalty')} de l'équipe qui vient de concéder le penalty (1er : "
                      f"{names[e['equipe']]}, faute de penalty à {_clock(f)}, tir de penalty à {_clock(e)}, aucune faute de penalty "
                      f"de {names[other_team(e['equipe'])]} juste avant) — équipe du tir ou de la faute inversée ? Penalties obtenus / concédés à vérifier.")
    # 4d. Temps morts au-delà du nombre réglementaire (2 par équipe en temps réglementaire).
    for team in ('A', 'B'):
        regular = sum(1 for e in events if e['type'] == 'temps_mort' and e['equipe'] == team
                      and isinstance(e['periode'], int) and e['periode'] <= REGULAR_PERIODS)
        if regular > MAX_TIMEOUTS_REGULAR:
            issues.append(f"{names[team]} : {regular} temps morts codés en temps réglementaire (règle World Aquatics : "
                          f"{MAX_TIMEOUTS_REGULAR}) — doublon ou équipe à vérifier, sauf règlement local différent.")
        # Prolongations (périodes 5 à 8 ; la séance de tirs au but, période 9, n'est pas comptée) : World Aquatics
        # accorde 1 temps mort pour l'ensemble des prolongations ; certains règlements reportent les temps morts
        # réglementaires non utilisés, mais aucun ne dépasse 3 sur le match.
        extra = sum(1 for e in events if e['type'] == 'temps_mort' and e['equipe'] == team
                    and isinstance(e['periode'], int) and REGULAR_PERIODS < e['periode'] < 9)
        if extra > MAX_TIMEOUTS_EXTRA:
            if regular + extra > MAX_TIMEOUTS_REGULAR + MAX_TIMEOUTS_EXTRA:
                tail = (f"{regular + extra} sur le match, au-delà de tout règlement connu "
                        f"({MAX_TIMEOUTS_REGULAR} + {MAX_TIMEOUTS_EXTRA}) — doublon ou équipe à vérifier.")
            else:
                tail = "à vérifier, sauf règlement reportant les temps morts réglementaires non utilisés."
            issues.append(f"{names[team]} : {extra} temps morts codés en prolongation (règle World Aquatics : "
                          f"{MAX_TIMEOUTS_EXTRA}) — {tail}")
    # 4e. Plus d'un sprint (nage d'engagement) dans une période : un seul sprint ouvre chaque période
    #     (World Aquatics) ; après un but, la reprise se fait au centre, sans sprint.
    sprints = Counter(e['periode'] for e in events if e['type'] == 'sprint')
    for period, n in sorted(sprints.items(), key=lambda kv: str(kv[0])):
        if n > 1:
            issues.append(f"{period_label(period)} : {n} sprints codés (un seul sprint ouvre chaque période ; après un but la reprise "
                          f"se fait au centre) — doublon ou « sprint » utilisé pour une autre action, à vérifier.")
    # 4e bis (P1-274). Sprint codé APRÈS d'autres actions de jeu de la même période : le sprint ouvre la période, aucune
    #     action de jeu ne peut le précéder (temps morts, entrées / sorties exclus : hors jeu). Tolérance de
    #     SPRINT_LATE_TOLERANCE_S sur le chrono (saisie à la main). Souvent une contre-attaque codée « sprint ».
    for sp in events:
        if sp['type'] != 'sprint' or sp.get('chrono') is None:
            continue
        before = [e for e in events if e is not sp and e['periode'] == sp['periode'] and e.get('chrono') is not None
                  and e['type'] not in SPRINT_IGNORED_TYPES and e['chrono'] > sp['chrono'] + SPRINT_LATE_TOLERANCE_S]
        if before:
            first = max(before, key=lambda e: e['chrono'])
            issues.append(f"{_clock(sp)} : sprint codé après {len(before)} "
                          f"{_pl(len(before), 'action de jeu', 'actions de jeu')} de la même période (1re : {_clock(first)}) "
                          "— le sprint ouvre la période ; contre-attaque codée « sprint » ou chrono à vérifier.")
    # 4f. Prolongation codée alors que le score n'était pas à égalité à la fin du temps réglementaire.
    overtime = [e for e in events if isinstance(e['periode'], int) and e['periode'] > REGULAR_PERIODS]
    if overtime:
        regular_goals = Counter(e['equipe'] for e in events if e['type'] == 'tir' and e['issue'] == 'but'
                                and isinstance(e['periode'], int) and e['periode'] <= REGULAR_PERIODS)
        a, b = regular_goals.get('A', 0), regular_goals.get('B', 0)
        if a != b:
            issues.append(f"{len(overtime)} {_pl(len(overtime), 'action codée', 'actions codées')} en prolongation (1re : {_clock(overtime[0])}) alors que le "
                          f"score codé du temps réglementaire est {a}–{b} (pas d'égalité) — but manquant ou période à vérifier.")
    # 4f bis (P1-267). Prolongation p codée alors qu'une prolongation précédente (5 à p-1) n'a aucun événement : une
    #    prolongation n'est jouée qu'après les précédentes -> fichier / feuille de prolongation oublié à l'import ou
    #    période mal écrite (« 7 » pour « 5 »). Avant, rien ne le signalait. Signalé seulement, jamais renuméroté.
    ot_played = {e['periode'] for e in overtime}
    if ot_played:
        gaps = [p for p in range(REGULAR_PERIODS + 1, max(ot_played)) if p not in ot_played]
        if gaps:
            names_ot = ', '.join(f'Prol. {p - REGULAR_PERIODS}' for p in gaps)
            issues.append(f"Prolongation {max(ot_played) - REGULAR_PERIODS} codée mais {names_ot} sans aucun événement "
                          f"codé — une prolongation suit les précédentes : fichier oublié ou période mal écrite "
                          f"(périodes 5 à 8 = prolongations 1 à 4).")
    # 4f ter (P1-268). Prolongations 3 et 4 (périodes 7-8) = but en or (règles NCAA et anciennes règles FINA : deux
    #    prolongations de 3 min, puis mort subite). Elles ne se jouent qu'à égalité après la 2e prolongation, et le
    #    premier but y termine le match : action codée après ce but = but / période à vérifier. Signalé seulement.
    sudden = sorted((e for e in overtime if e['periode'] >= REGULAR_PERIODS + 3), key=lambda e: e['t'])
    if sudden:
        before = Counter(e['equipe'] for e in events if e['type'] == 'tir' and e['issue'] == 'but'
                         and isinstance(e['periode'], int) and e['periode'] <= REGULAR_PERIODS + 2)
        a, b = before.get('A', 0), before.get('B', 0)
        if a != b:
            issues.append(f"Prolongation en but en or codée (1re action : {_clock(sudden[0])}) alors que le score codé "
                          f"après la 2e prolongation est {a}–{b} (pas d'égalité) — but manquant ou période à vérifier.")
        golden = next((e for e in sudden if e['type'] == 'tir' and e['issue'] == 'but'), None)
        if golden:
            after = [e for e in sudden if e['t'] > golden['t']]
            if after:
                issues.append(f"But en or codé à {_clock(golden)} mais {_pl(len(after), '1 action codée', f'{len(after)} actions codées')} "
                              f"après lui — le premier but d'une prolongation en but en or termine le match : "
                              f"période / chrono à vérifier.")
    # 4g. Passeuse identique à la tireuse (tir) ou à la receveuse (passe) : une joueuse ne se passe pas le ballon.
    for team in ('A', 'B'):
        # P1-159 : ``load_events`` vide joueur2 et le garde dans ``passeuse_identique`` (jamais compté) ; les
        # événements construits sans ``load_events`` gardent l'ancien repérage.
        same = [e for e in events if e['equipe'] == team and e['type'] in ('tir', 'passe') and e['joueur']
                and (e.get('passeuse_identique')
                     or (e['joueur2'] and e['joueur'].lstrip('#').lower() == e['joueur2'].lstrip('#').lower()))]
        if same:
            issues.append(f"{names[team]} : {_pl(len(same), f'{len(same)} tir ou passe', f'{len(same)} tirs ou passes')} où la passeuse est la même joueuse que la tireuse "
                          f"ou la receveuse (1re : {_clock(same[0])}, {cap_ref(same[0]['joueur'])}) — passeuse / receveuse "
                          f"non comptée (inconnue), numéro à vérifier.")
    # 4g bis (P1-130). But sur penalty codé avec une passeuse : jamais compté comme passe décisive (aucune passe
    # décisive sur penalty) ; souvent la joueuse qui a provoqué le penalty, à coder sur la faute adverse.
    for team in ('A', 'B'):
        pen = [e for e in events if e['equipe'] == team and e['type'] == 'tir' and e['issue'] == 'but'
               and e['situation'] == 'penalty' and e['joueur2']]
        if pen:
            issues.append(f"{names[team]} : {len(pen)} {_pl(len(pen), 'but sur penalty codé', 'buts sur penalty codés')} avec une passeuse (1er : {_clock(pen[0])}, "
                          f"{cap_ref(pen[0]['joueur2'])}) — {_pl(len(pen), 'non compté', 'non comptés')} comme passe décisive ; la joueuse qui a provoqué le "
                          f"penalty se code en joueur2 de la faute « penalty_concede » adverse.")
    # 4h. Entrées / sorties : plus de 7 joueuses en jeu (6 + gardienne) ou sortie sans entrée -> temps de jeu et +/- faux.
    for team in ('A', 'B'):
        on, crowded, orphan, again = set(), None, [], []
        fouls, gone = Counter(), set()
        brutal, early_sub = [], None  # P1-275 : brutalités de l'équipe (joueuse en jeu) ; 1re remplaçante trop tôt
        for e in lineup_order(events):  # P1-213 : au même instant, sorties avant entrées
            if e['equipe'] != team or not e['joueur']:
                continue
            # P1-241 : exclue pour le reste du match = hors de l'eau à sa faute définitive, même sans sortie codée (comme
            # le temps de jeu, P1-239) : sa remplaçante ne fait pas « 8 joueuses en jeu », une sortie codée ensuite
            # n'est pas « sans entrée préalable ».
            if definitive_foul(e, fouls) and e['joueur'] in on:
                on.discard(e['joueur'])
                gone.add(e['joueur'])
                if e['type'] == 'exclusion' and _is_brutality(e):
                    brutal.append(e)
            if e['type'] == 'entree':
                gone.discard(e['joueur'])
                if e['joueur'] in on:
                    again.append(e)  # P1-43 : déjà en jeu -> sortie non codée ou entrée en double
                on.add(e['joueur'])
                if len(on) > MAX_ON_WATER and crowded is None:
                    crowded = (e, len(on))
                # P1-275 : après une brutalité, l'équipe joue à 6 (gardienne comprise) pendant 4 min de jeu effectif ;
                # une entrée qui porte l'effectif à 7 avant la fin des 4 min (sans sortie au même instant) contredit la
                # règle — sortie non codée, instant ou brutalité à vérifier (seulement si la fautive était en jeu :
                # sinon l'effectif compté ne reflète pas l'infériorité).
                if early_sub is None and len(on) == MAX_ON_WATER:
                    x = next((b for b in reversed(brutal) if 0 <= e['t'] - b['t'] < BRUTALITY_MAN_DOWN_S - 2), None)
                    if x is not None:
                        early_sub = (e, x)
            elif e['type'] == 'sortie':
                if e['joueur'] in on:
                    on.discard(e['joueur'])
                elif e['joueur'] in gone:
                    gone.discard(e['joueur'])
                else:
                    orphan.append(e)
        if crowded:
            issues.append(f"{names[team]} : {crowded[1]} joueuses en jeu à {_clock(crowded[0])} d'après les entrées/sorties "
                          f"(maximum {MAX_ON_WATER}, gardienne comprise) — sortie non codée ; temps de jeu et +/- faussés.")
        if early_sub:
            e, x = early_sub
            gap = int(e['t'] - x['t'])
            issues.append(f"{names[team]} : {MAX_ON_WATER} joueuses en jeu à {_clock(e)} (entrée de {cap_ref(e['joueur'])}), "
                          f"{gap // 60}:{gap % 60:02d} de jeu après la brutalité de {cap_ref(x['joueur'])} ({_clock(x)}) alors que "
                          f"l'équipe joue à {MAX_ON_WATER - 1} pendant 4 min de jeu effectif (World Aquatics) — sortie non "
                          f"codée, instant ou brutalité à vérifier ; temps de jeu et +/- faussés.")
        if orphan:
            issues.append(f"{names[team]} : {len(orphan)} {_pl(len(orphan), 'sortie', 'sorties')} sans entrée préalable (1re : {_clock(orphan[0])}, "
                          f"{cap_ref(orphan[0]['joueur'])}) — entrée non codée ; temps de jeu de cette joueuse non compté.")
        if again:
            # P1-43 / P1-138 : temps de jeu et +/- comptés en continu depuis la 1re entrée (aucune sortie devinée) : signalé.
            issues.append(f"{names[team]} : {len(again)} {_pl(len(again), 'entrée', 'entrées')} d'une joueuse déjà en jeu (1re : {_clock(again[0])}, "
                          f"{cap_ref(again[0]['joueur'])}) — sortie non codée ou entrée en double ; temps de jeu et +/- comptés "
                          f"en continu depuis la 1re entrée, à vérifier.")
    # 4h-bis (P1-36). Entrée/sortie sans bonnet : acceptée à l'import mais ignorée par le temps de jeu et le +/-.
    for team in ('A', 'B'):
        anon = [e for e in events if e['equipe'] == team and e['type'] in ('entree', 'sortie') and not e['joueur']]
        if anon:
            issues.append(f"{names[team]} : {len(anon)} {_pl(len(anon), 'entrée ou sortie', 'entrées ou sorties')} sans numéro de bonnet (1re : {_clock(anon[0])}) "
                          f"— {_pl(len(anon), 'ignorée', 'ignorées')} pour le temps de jeu et le +/- ; bonnet à compléter.")
    # 4i. Quand les entrées/sorties d'une équipe sont codées : action d'une joueuse qui n'est pas en jeu à cet instant
    #     (sortie, ou jamais entrée) -> numéro, équipe ou entrée/sortie à vérifier ; temps de jeu et +/- faussés.
    for team in ('A', 'B'):
        if not any(e['equipe'] == team and e['type'] == 'entree' and e['joueur'] for e in events):
            continue
        entries_at = {(e['joueur'], e['t']) for e in events if e['equipe'] == team and e['type'] == 'entree' and e['joueur']}
        # Codage des gardiennes seulement (toutes les joueuses entrées sont des gardiennes face aux tirs adverses) :
        # on ne sait pas qui est en jeu parmi les joueuses de champ -> seules les gardiennes sont contrôlées.
        rotating = {e['joueur'] for e in events if e['equipe'] == team and e['type'] in ('entree', 'sortie') and e['joueur']}
        keepers = {e.get('gardienne') for e in events if e['type'] == 'tir' and e['equipe'] != team and e.get('gardienne')}
        gk_only = bool(rotating) and rotating <= keepers
        on, benched = set(), []
        for e in lineup_order(events):  # P1-213 : action puis sortie au même instant = joueuse encore en jeu
            if e['equipe'] != team or not e['joueur']:
                continue
            if e['type'] == 'entree':
                on.add(e['joueur'])
            elif e['type'] == 'sortie':
                on.discard(e['joueur'])
            elif e['type'] != 'temps_mort' and (not gk_only or e['joueur'] in rotating) and e['joueur'] not in on and (e['joueur'], e['t']) not in entries_at:
                benched.append(e)
        if benched:
            issues.append(f"{names[team]} : {len(benched)} {_pl(len(benched), 'action codée', 'actions codées')} pour une joueuse qui n'est pas en jeu d'après "
                          f"les entrées/sorties (1re : {_clock(benched[0])}, {cap_ref(benched[0]['joueur'])}, {benched[0]['type']}) — "
                          f"numéro, équipe ou entrée/sortie à vérifier ; temps de jeu et +/- faussés.")
    # 4j. Possessions codées : tir d'une équipe alors que la dernière possession codée (même période) est celle de
    #     l'adversaire -> possession de la tireuse probablement non codée (possessions, buts/possession, moment du tir
    #     faussés). Penalties exclus (la possession n'est pas forcément recodée).
    poss = [e for e in events if e['type'] == 'possession']
    for team in ('A', 'B'):
        if not any(p['equipe'] == team for p in poss):
            continue
        orphan = []
        for e in events:
            if e['type'] != 'tir' or e['equipe'] != team or e['situation'] == 'penalty':
                continue
            # P1-178 : possession adverse codée au MÊME instant que le tir = possession qui suit le tir (rebond, relance,
            # remise en jeu), comme dans advanced.shot_timing — ne prouve pas que la possession de la tireuse manque.
            last = None
            for p in poss:
                if p['periode'] != e['periode']:
                    continue
                if p['t'] < e['t'] or (p['t'] == e['t'] and p['equipe'] == team):
                    if last is None or p['t'] > last['t'] or (p['t'] == last['t'] and p['equipe'] == team):
                        last = p
            if last is not None and last['equipe'] != team:
                orphan.append(e)
        if orphan:
            issues.append(f"{names[team]} : {_pl(len(orphan), f'{len(orphan)} tir codé', f'{len(orphan)} tirs codés')} alors que la dernière possession codée est celle de "
                          f"l'adversaire (1er : {_clock(orphan[0])}) — possession probablement non codée ; possessions et "
                          f"buts/possession sous-estimés.")
    # 4j-ter (P2-80). Tir dont la situation SAISIE contredit celle de sa possession codée (possession 6c5 / 5c6 /
    #     contre-attaque de la même équipe, tir codé dans une autre situation, penalty exclu) : tableau par situation et
    #     totaux de supériorité divergent -> situation à vérifier. Les tirs sans situation l'héritent (P1-77).
    for team in ('A', 'B'):
        clash = []
        for e in events:
            if (e['type'] != 'tir' or e['equipe'] != team or e['situation'] == 'penalty'
                    or e.get('situation_heritee')):
                continue
            last = None
            for p in poss:
                if p['periode'] == e['periode'] and (p['t'] < e['t'] or (p['t'] == e['t'] and p['equipe'] == team)):
                    last = p
            if (last is not None and last['equipe'] == team
                    and last['situation'] in ('superiorite', 'inferiorite', 'contre_attaque')
                    and e['situation'] != last['situation']):
                clash.append((e, last))
        if clash:
            e, p = clash[0]
            issues.append(f"{names[team]} : {_pl(len(clash), f'{len(clash)} tir codé', f'{len(clash)} tirs codés')} dans une autre situation que leur possession "
                          f"(1er : {_clock(e)}, tir « {_situation_fr(e['situation'])} » dans une possession « {_situation_fr(p['situation'])} ») — "
                          f"situation à vérifier ; le tableau par situation et les totaux de supériorité peuvent diverger.")
    # 4j-bis (P1-39). Temps mort demandé par une équipe alors que la dernière possession codée de la période est adverse :
    #     règle World Aquatics, seule l'équipe en possession du ballon peut demander un temps mort -> équipe du temps
    #     mort ou possession à vérifier. Seulement quand des possessions sont codées.
    timeout_wrong = []  # P2-1442 : réutilisé par le contrôle 10 sexies (pas de double signalement)
    if poss:
        wrong = timeout_wrong
        for e in events:
            if e['type'] != 'temps_mort' or e['equipe'] not in ('A', 'B'):
                continue
            last = None
            for p in poss:
                # P1-178 : à égalité d'instant, la possession de l'équipe du temps mort prime (ballon gagné puis
                # temps mort dans la même seconde), quel que soit l'ordre des lignes.
                if p['periode'] == e['periode'] and p['t'] <= e['t']:
                    if last is None or p['t'] > last['t'] or p['equipe'] == e['equipe']:
                        last = p
            # Après un but, les deux équipes peuvent demander un temps mort : pas d'alerte.
            goal_since = last is not None and (last['issue'] == 'but' or any(
                g['type'] == 'tir' and g['issue'] == 'but' and g['periode'] == e['periode'] and last['t'] <= g['t'] <= e['t']
                for g in events))
            # P1-278 : possession adverse déjà TERMINÉE par un changement de ballon avant le temps mort -> l'équipe du
            #     temps mort a le ballon même si sa possession n'est pas encore codée : tir adverse arrêté / hors cadre,
            #     perte adverse, interception ou relance de l'équipe du temps mort entre la possession et le temps
            #     mort, ou possession « perte / tir_rate / fin_30s » commencée 30 s (de chrono) ou plus avant.
            turned = last is not None and last['equipe'] != e['equipe'] and (any(
                g['periode'] == e['periode'] and last['t'] <= g['t'] <= e['t'] and (
                    (g['equipe'] == last['equipe'] and (g['type'] == 'perte' or (
                        g['type'] == 'tir' and g['issue'] in ('arret', 'hors_cadre'))))
                    or (g['equipe'] == e['equipe'] and g['type'] in ('interception', 'relance')))
                for g in events) or (last['issue'] in ('perte', 'tir_rate', 'fin_30s')
                                     and e['t'] - last['t'] >= poss_s))
            if last is not None and last['equipe'] != e['equipe'] and not goal_since and not turned:
                wrong.append(e)
        if wrong:
            issues.append(f"{len(wrong)} {_pl(len(wrong), 'temps mort codé', 'temps morts codés')} pour l'équipe qui n'a pas le ballon d'après la dernière possession "
                          f"codée (1er : {_clock(wrong[0])}, {names[wrong[0]['equipe']]}) — seule l'équipe en possession (ou l'une ou l'autre "
                          f"après un but) peut demander un temps mort : équipe ou possession à vérifier.")
    # 4k. Instants vidéo qui reculent alors que le match avance (P1-37) : la vidéo avance au moins aussi vite que le
    #     chrono (arrêts de jeu) ; un recul > VIDEO_BACK_TOLERANCE_S signale un instant vidéo mal saisi, une vidéo en
    #     plusieurs fichiers sans colonne « partie », ou un chrono faux -> liens « revoir » et alignements faussés.
    timed = [e for e in events if e.get('video_s') is not None]
    back = [(a, b) for a, b in zip(timed, timed[1:])
            if b['t'] > a['t'] and b['video_s'] < a['video_s'] - VIDEO_BACK_TOLERANCE_S]
    if back:
        a, b = back[0]
        issues.append(f"{_pl(len(back), '1 instant vidéo qui recule', f'{len(back)} instants vidéo qui reculent')} alors que le match avance (1er : {_clock(b)} à "
                      f"{b['video_s']:.0f} s après {_clock(a)} à {a['video_s']:.0f} s) — instant vidéo, chrono ou partie "
                      f"de vidéo à vérifier ; liens « revoir » concernés peut-être faux.")
    # 5. Tirs localisés hors du bassin.
    if pool is not None:
        out = [e for e in events if e['type'] == 'tir' and e['x'] is not None and e['y'] is not None
               and not pool.inside(e['x'], e['y'])]
        if out:
            issues.append(f"{_pl(len(out), f'{len(out)} tir localisé', f'{len(out)} tirs localisés')} hors du bassin {_g(pool.length)}×{_g(pool.width)} m "
                          f"(1er : {_clock(out[0])}) — catégorie de bassin ou coordonnées à vérifier ; ces tirs sont "
                          f"comptés mais exclus des zones, distances et cartes de tir.")
    # 6 (P1-40). Penalty localisé loin de la ligne des 5 m (tir au centre, à 5 m du but) : coordonnées ou situation à
    #    vérifier -> zones de tir et distance moyenne faussées.
    far = [e for e in events if e['type'] == 'tir' and e['situation'] == 'penalty' and e['x'] is not None
           and e['y'] is not None and (abs(e['x'] - 5) > 1.5 or abs(e['y'] - 10) > 2)]
    if far:
        issues.append(f"{_pl(len(far), f'{len(far)} penalty localisé', f'{len(far)} penalties localisés')} loin du point des 5 m (1er : {_clock(far[0])}, x={_g(far[0]['x'])} m, "
                      f"y={_g(far[0]['y'])} m) — coordonnées ou situation à vérifier ; zones de tir faussées.")
    # 7 (P2-1093). Interceptions codées tantôt AVEC la perte de balle adverse au même instant, tantôt sans : une perte oubliée
    #    probable (« Pertes de balle » de l'adversaire sous-comptées). Rien n'est ajouté ni déduit : une équipe qui ne code
    #    jamais les deux ensemble (interception et perte vues comme deux choses) n'est pas signalée.
    for T in ('A', 'B'):
        O = other_team(T)
        losses = [e for e in events if e['type'] == 'perte' and e['equipe'] == O and isinstance(e.get('t'), (int, float))]
        steals = [e for e in events if e['type'] == 'interception' and e['equipe'] == T and isinstance(e.get('t'), (int, float))]
        used, alone, paired = set(), [], 0
        for e in steals:
            match = next((i for i, x in enumerate(losses) if i not in used and x['periode'] == e['periode'] and abs(x['t'] - e['t']) <= 2), None)
            if match is None:
                alone.append(e)
            else:
                used.add(match)
                paired += 1
        if paired and alone:
            issues.append(f"{names[T]} : {_pl(len(alone), '1 interception codée', f'{len(alone)} interceptions codées')} sans perte de balle de "
                          f"{names[O]} au même instant (1re : {_clock(alone[0])}), alors que {paired} {_pl(paired, 'autre est codée avec elle', 'autres sont codées avec elle')} — perte oubliée ? "
                          f"« Pertes de balle » de {names[O]} peut-être sous-comptées (rien n'est ajouté).")
    # 8 (P1-1428). Contre codé pour l'équipe dont le tir est contré au même instant (≤ 1 s), ou interception codée pour
    #    l'équipe qui perd le ballon au même instant (≤ 2 s), sans la ligne de l'adversaire à cet instant : une joueuse ne
    #    contre pas le tir de sa coéquipière ni n'intercepte son ballon -> équipe inversée probable (contres / interceptions
    #    comptés à la mauvaise équipe). Signalé, rien n'est inversé.
    def _near(kind, team, e, gap, issue=None):
        return [x for x in events if x['type'] == kind and x['equipe'] == team and x['periode'] == e['periode']
                and isinstance(x.get('t'), (int, float)) and abs(x['t'] - e['t']) <= gap
                and (issue is None or x.get('issue') == issue)]
    for kind, against, gap, issue, what, lost, counted in (
            ('contre', 'tir', 1, 'contre', 'contre', 'le tir contré', 'comptés'),
            ('interception', 'perte', 2, None, 'interception', 'la perte de balle', 'comptées')):
        wrong = []
        for e in events:
            if e['type'] != kind or e['equipe'] not in ('A', 'B') or not isinstance(e.get('t'), (int, float)):
                continue
            own = _near(against, e['equipe'], e, gap, issue)
            if own and not _near(against, other_team(e['equipe']), e, gap, issue):
                wrong.append((e, own[0]))
        if wrong:
            e, x = wrong[0]
            n = len(wrong)
            issues.append(f"{_pl(n, f'1 {what} codé' if what == 'contre' else f'1 {what} codée', f'{n} {what}s codé' + ('s' if what == 'contre' else 'es'))} pour l'équipe "
                          f"dont c'est {lost} au même instant (1er cas : {names[e['equipe']]} {cap_ref(e['joueur']) if e['joueur'] else ''}"
                          f"{' ' if e['joueur'] else ''}à {_clock(e)}, {lost.split(' ', 1)[1]} de {names[x['equipe']]} à {_clock(x)}) — équipe inversée ? "
                          f"{what.capitalize()}s {counted} à la mauvaise équipe, à vérifier (rien n'est inversé).")
    # 8 bis (P2-1432). Contre codé au même instant (≤ 1 s, même période) qu'un BUT adverse, sans aucun autre tir adverse non
    #     marqué à cet instant : un tir contré ne finit pas au fond -> issue du tir (« but » au lieu de « contré ») ou contre
    #     en trop (contres comptés en trop). Un tir « hors cadre » / « arrêt » avec un contre peut être une déviation : rien.
    #     Signalé, rien n'est corrigé.
    goal_blocks = []
    for e in events:
        if e['type'] != 'contre' or e['equipe'] not in ('A', 'B') or not isinstance(e.get('t'), (int, float)):
            continue
        shots = _near('tir', other_team(e['equipe']), e, 1)
        if shots and all(x.get('issue') == 'but' for x in shots):
            goal_blocks.append((e, shots[0]))
    if goal_blocks:
        e, x = goal_blocks[0]
        n = len(goal_blocks)
        issues.append(f"{_pl(n, '1 contre codé', f'{n} contres codés')} au même instant qu'un but adverse, sans autre tir à cet instant "
                      f"(1er : {names[e['equipe']]} {cap_ref(e['joueur']) + ' ' if e['joueur'] else ''}à {_clock(e)}, but de "
                      f"{names[x['equipe']]} {cap_ref(x['joueur']) + ' ' if x['joueur'] else ''}à {_clock(x)}) — un tir contré ne finit pas "
                      "au fond : issue du tir ou contre à vérifier (contres comptés en trop ?).")
    # 9 (P2-1429). Duel codé pour les deux équipes au même instant (≤ 1 s, même période) avec la MÊME issue (gagné des deux
    #    côtés, ou perdu des deux côtés) : un duel gagné par l'une est perdu par l'autre -> issue d'une des deux lignes
    #    inversée (duels gagnés / perdus faux). Issues opposées (gagné / perdu) : cohérent, rien. Signalé, rien n'est corrigé.
    duels = [e for e in events if e['type'] == 'duel' and e['equipe'] in ('A', 'B') and isinstance(e.get('t'), (int, float))]
    clash = [(d, o) for d in duels if d['equipe'] == 'A' for o in duels
             if o['equipe'] == 'B' and o['periode'] == d['periode'] and abs(o['t'] - d['t']) <= 1 and o.get('issue') == d.get('issue')]
    if clash:
        d, o = clash[0]
        n = len(clash)
        word = 'gagné' if d.get('issue') == 'gagne' else 'perdu'
        issues.append(f"{_pl(n, '1 duel codé', f'{n} duels codés')} avec la même issue par les deux équipes au même instant (1er : « {word} » pour {names['A']} "
                      f"{cap_ref(d['joueur']) + ' ' if d['joueur'] else ''}et {names['B']} {cap_ref(o['joueur']) + ' ' if o['joueur'] else ''}à {_clock(d)}) "
                      "— un duel gagné par l'une est perdu par l'autre : issue d'une ligne inversée ? Duels gagnés / perdus à vérifier.")
    # 10 (P2-1434). Tirs des DEUX équipes au même instant (≤ 1 s, même période) : un tir adverse ne peut pas suivre un tir
    #     d'aussi près (arrêt, relance, contre-attaque, ou but puis remise en jeu au centre prennent plusieurs secondes)
    #     -> équipe d'une des deux lignes inversée, ou chrono mal saisi (tirs, buts, score et temps en tête faussés).
    #     Tirs au but exclus (séance). Signalé, rien n'est corrigé.
    timed_shots = [e for e in events if e['type'] == 'tir' and e['equipe'] in ('A', 'B') and isinstance(e.get('t'), (int, float))
                   and e.get('situation') != 'tirs_au_but']
    both = [(a, b) for a in timed_shots if a['equipe'] == 'A' for b in timed_shots
            if b['equipe'] == 'B' and b['periode'] == a['periode'] and abs(b['t'] - a['t']) <= 1]
    if both:
        a, b = both[0]
        n = len(both)
        issues.append(f"{_pl(n, '1 paire de tirs codée', f'{n} paires de tirs codées')} pour les deux équipes au même instant (1re : {names['A']} "
                      f"{cap_ref(a['joueur']) + ' ' if a['joueur'] else ''}« {ISSUE_LABEL.get(a.get('issue'), a.get('issue') or '?')} » à {_clock(a)}, "
                      f"{names['B']} {cap_ref(b['joueur']) + ' ' if b['joueur'] else ''}« {ISSUE_LABEL.get(b.get('issue'), b.get('issue') or '?')} » à {_clock(b)}) "
                      "— un tir adverse ne peut pas suivre un tir d'aussi près : équipe d'une ligne inversée ou chrono à vérifier "
                      "(tirs, buts et score faussés ?).")
    # 10 bis (P2-1435). Tir (non marqué) de l'équipe qui vient de marquer, moins de 3 s de jeu après son but (même période),
    #     sans aucune action adverse codée entre les deux : après un but, l'adversaire remet en jeu au centre avec le ballon
    #     -> chrono ou équipe du tir à vérifier (le contrôle 4a ne regardait que deux BUTS). Signalé, rien n'est corrigé.
    after_goal = []
    for g in timed_shots:
        if g.get('issue') != 'but':
            continue
        for x in timed_shots:
            if (x['equipe'] == g['equipe'] and x['periode'] == g['periode'] and x.get('issue') != 'but' and 0 < x['t'] - g['t'] < 3
                    and not any(o['equipe'] == other_team(g['equipe']) and o['periode'] == g['periode']
                                and isinstance(o.get('t'), (int, float)) and g['t'] < o['t'] <= x['t'] for o in events)):
                after_goal.append((g, x))
    if after_goal:
        g, x = after_goal[0]
        n = len(after_goal)
        issues.append(f"{_pl(n, '1 tir codé', f'{n} tirs codés')} pour l'équipe qui vient de marquer moins de 3 s de jeu après son but, sans action "
                      f"adverse entre les deux (1er : {names[g['equipe']]}, but {cap_ref(g['joueur']) + ' ' if g['joueur'] else ''}à {_clock(g)} puis tir "
                      f"{cap_ref(x['joueur']) + ' ' if x['joueur'] else ''}« {ISSUE_LABEL.get(x.get('issue'), x.get('issue') or '?')} » à {_clock(x)}) "
                      "— après un but, l'adversaire remet en jeu au centre : chrono ou équipe du tir à vérifier.")
    # 10 ter (P2-1436). Relance (action de gardienne) codée pour l'équipe qui vient de TIRER (≤ 3 s après son tir arrêté, hors
    #     cadre ou marqué, même période), sans relance adverse à cet instant : après ce tir, le ballon est à la gardienne
    #     ADVERSE (ou remis en jeu au centre par l'adversaire) -> équipe de la relance inversée probable (relances comptées
    #     à la mauvaise gardienne). Tir contré / au poteau exclu (ballon disputé). Signalé, rien n'est inversé.
    wrong_relances = []
    for r in events:
        if r['type'] != 'relance' or r['equipe'] not in ('A', 'B') or not isinstance(r.get('t'), (int, float)):
            continue
        own = [x for x in timed_shots if x['equipe'] == r['equipe'] and x['periode'] == r['periode']
               and x.get('issue') in ('arret', 'hors_cadre', 'but') and -1 <= r['t'] - x['t'] <= 3]
        theirs = [o for o in events if o['type'] == 'relance' and o['equipe'] == other_team(r['equipe']) and o['periode'] == r['periode']
                  and isinstance(o.get('t'), (int, float)) and abs(o['t'] - r['t']) <= 3]
        if own and not theirs:
            wrong_relances.append((r, own[0]))
    if wrong_relances:
        r, x = wrong_relances[0]
        n = len(wrong_relances)
        issues.append(f"{_pl(n, '1 relance codée', f'{n} relances codées')} pour l'équipe qui vient de tirer (1re : {names[r['equipe']]} "
                      f"{cap_ref(r['joueur']) + ' ' if r['joueur'] else ''}à {_clock(r)}, juste après son tir "
                      f"{cap_ref(x['joueur']) + ' ' if x['joueur'] else ''}« {ISSUE_LABEL.get(x.get('issue'), x.get('issue'))} » à {_clock(x)}) "
                      "— après ce tir, le ballon revient à l'adversaire (gardienne, ou remise en jeu au centre après un but) : équipe de la relance "
                      "inversée ? Relances à vérifier.")
    # 10 quater (P2-1437). Possession ou passe de l'équipe qui vient de marquer, moins de 3 s de jeu après son but (même
    #     période), sans aucune action adverse codée entre les deux : l'adversaire remet en jeu au centre avec le ballon
    #     -> équipe de la ligne ou chrono à vérifier (possessions, buts par possession, passes faussés). Même règle que
    #     10 bis (tirs). Signalé, rien n'est corrigé.
    ball_after_goal = []
    for g in timed_shots:
        if g.get('issue') != 'but':
            continue
        for x in events:
            # Possession « but » (celle du but, instant de fin saisi ?) et passe vers la buteuse (passe décisive saisie en
            # retard ?) exclues : seule une ligne qui ne peut pas être celle du but est signalée.
            if x['type'] == 'possession' and x.get('issue') == 'but' or x['type'] == 'passe' and g['joueur'] and x.get('joueur2') == g['joueur']:
                continue
            if (x['type'] in ('possession', 'passe') and x['equipe'] == g['equipe'] and x['periode'] == g['periode']
                    and isinstance(x.get('t'), (int, float)) and 0 < x['t'] - g['t'] < 3
                    and not any(o['equipe'] == other_team(g['equipe']) and o['periode'] == g['periode']
                                and isinstance(o.get('t'), (int, float)) and g['t'] < o['t'] <= x['t'] for o in events)):
                ball_after_goal.append((g, x))
    if ball_after_goal:
        g, x = ball_after_goal[0]
        n = len(ball_after_goal)
        what = 'possession' if x['type'] == 'possession' else f"passe {cap_ref(x['joueur']) + ' ' if x['joueur'] else ''}".rstrip()
        issues.append(f"{_pl(n, '1 possession / passe codée', f'{n} possessions / passes codées')} pour l'équipe qui vient de marquer moins de 3 s "
                      f"de jeu après son but, sans action adverse entre les deux (1re : {names[g['equipe']]}, but "
                      f"{cap_ref(g['joueur']) + ' ' if g['joueur'] else ''}à {_clock(g)} puis {what} à {_clock(x)}) — après un but, l'adversaire "
                      "remet en jeu au centre avec le ballon : équipe de la ligne ou chrono à vérifier.")
    # 10 quinquies (P2-1439). Tir d'une équipe 1 s après sa propre perte de balle, ou 1 s après une interception adverse
    #     (même période), sans aucune ligne adverse codée entre les deux : le ballon vient de passer à l'adversaire ->
    #     équipe d'une ligne inversée ou chrono à vérifier (tirs, pertes / interceptions comptés à la mauvaise équipe).
    #     Lignes adverses au MÊME instant que la perte (interception qui l'accompagne) ne comptent pas comme reprise. Tir au
    #     même instant (ordre inconnu : tir puis perte possible) et 2 s ou plus (ballon repris) : rien. Signalé seulement.
    #     P2-1441 : idem 1 s après une relance RÉUSSIE de la gardienne adverse (le ballon est à l'adversaire) ; relance ratée :
    #     rien (ballon disputé).
    shot_after_loss = []
    for x in events:
        if x['type'] not in ('perte', 'interception', 'relance') or x['equipe'] not in ('A', 'B') or not isinstance(x.get('t'), (int, float)):
            continue
        if x['type'] == 'relance' and x.get('issue') != 'reussie':
            continue  # P2-1441 : relance ratée -> ballon disputé, interception possible
        loser = x['equipe'] if x['type'] == 'perte' else other_team(x['equipe'])
        for shot in timed_shots:
            if (shot['equipe'] == loser and shot['periode'] == x['periode'] and 0 < shot['t'] - x['t'] <= 1
                    and not any(shot is y for _, y in shot_after_loss)
                    and not any(o is not x and o['equipe'] == other_team(loser) and o['periode'] == x['periode']
                                and isinstance(o.get('t'), (int, float)) and x['t'] < o['t'] <= shot['t'] for o in events)):
                shot_after_loss.append((x, shot))
                break
    if shot_after_loss:
        x, shot = shot_after_loss[0]
        n = len(shot_after_loss)
        kind = {'perte': 'perte', 'interception': 'interception', 'relance': 'relance réussie de la gardienne'}[x['type']]
        what = f"{kind} {cap_ref(x['joueur']) + ' ' if x['joueur'] else ''}de {names[x['equipe']]}"
        issues.append(f"{_pl(n, '1 tir codé', f'{n} tirs codés')} 1 s après que l'équipe qui tire a perdu le ballon, sans action adverse "
                      f"entre les deux (1er : {what.replace('  ', ' ')} à {_clock(x)}, puis tir de {names[shot['equipe']]} "
                      f"{cap_ref(shot['joueur']) + ' ' if shot['joueur'] else ''}« {ISSUE_LABEL.get(shot.get('issue'), shot.get('issue') or '?')} » à {_clock(shot)}) "
                      "— le ballon venait de passer à l'adversaire : équipe d'une ligne inversée ou chrono à vérifier.")
    # 10 septies (P2-1443). Tir d'une équipe 1 s après une passe RÉUSSIE de l'adversaire (même période) : la receveuse
    #     adverse a le ballon -> équipe d'une ligne inversée ou chrono à vérifier. Toute autre ligne codée entre les deux
    #     (perte, interception, faute, tir… ; même au même instant que la passe, ordre inconnu) excuse ; seules d'autres
    #     passes réussies / possessions de l'équipe qui passe n'excusent pas. Tirs déjà signalés par 10 quinquies : pas
    #     répétés. Même instant (ordre inconnu), 2 s ou plus : rien. Signalé seulement.
    flagged_shots = {id(y) for _, y in shot_after_loss}
    shot_after_pass = []
    for x in events:
        if (x['type'] != 'passe' or x.get('issue') != 'reussie' or x['equipe'] not in ('A', 'B')
                or not isinstance(x.get('t'), (int, float))):
            continue
        for shot in timed_shots:
            if (shot['equipe'] == other_team(x['equipe']) and shot['periode'] == x['periode'] and 0 < shot['t'] - x['t'] <= 1
                    and id(shot) not in flagged_shots
                    and not any(o is not x and o is not shot and o['periode'] == x['periode'] and isinstance(o.get('t'), (int, float))
                                and x['t'] <= o['t'] <= shot['t']
                                and not (o['equipe'] == x['equipe'] and (o['type'] == 'possession' or (
                                    o['type'] == 'passe' and o.get('issue') == 'reussie')))
                                for o in events)):
                shot_after_pass.append((x, shot))
                flagged_shots.add(id(shot))
                break
    if shot_after_pass:
        x, shot = shot_after_pass[0]
        n = len(shot_after_pass)
        to = f" vers {cap_ref(x['joueur2'])}" if x.get('joueur2') else ''
        issues.append(f"{_pl(n, '1 tir codé', f'{n} tirs codés')} 1 s après une passe réussie de l'adversaire, sans autre action codée entre "
                      f"les deux (1er : passe réussie {cap_ref(x['joueur']) + ' ' if x['joueur'] else ''}de {names[x['equipe']]}{to} à "
                      f"{_clock(x)}, puis tir de {names[shot['equipe']]} {cap_ref(shot['joueur']) + ' ' if shot['joueur'] else ''}"
                      f"« {ISSUE_LABEL.get(shot.get('issue'), shot.get('issue') or '?')} » à {_clock(shot)}) — la receveuse adverse avait "
                      "le ballon : équipe d'une ligne inversée ou chrono à vérifier.")
    # 10 octies (P2-1445). Tir ou passe d'une équipe 1 s après SA PROPRE faute (ordinaire, exclusion, penalty concédé),
    #     même période, sans aucune autre ligne codée entre les deux : après sa faute, le jeu s'arrête et le ballon est à
    #     l'adversaire (coup franc ou penalty) -> équipe d'une ligne inversée ou chrono à vérifier. Seules les autres fautes
    #     de la même équipe au même instant (faute + exclusion de la même action) n'excusent pas ; une faute adverse au même
    #     instant (double faute : le ballon reste à l'équipe qui l'avait) excuse. Même instant (ordre inconnu), 2 s ou plus,
    #     tirs au but : rien. Tirs déjà signalés par 10 quinquies / septies : pas répétés. Signalé seulement.
    foul_types = ('faute', 'exclusion', 'penalty_concede')
    after_own_foul = []
    for x in events:
        if x['type'] not in foul_types or x['equipe'] not in ('A', 'B') or not isinstance(x.get('t'), (int, float)):
            continue
        for y in events:
            if (y['type'] in ('tir', 'passe') and y['equipe'] == x['equipe'] and y['periode'] == x['periode']
                    and isinstance(y.get('t'), (int, float)) and 0 < y['t'] - x['t'] <= 1
                    and y.get('situation') != 'tirs_au_but' and id(y) not in flagged_shots
                    and not any(o is not x and o is not y and o['periode'] == x['periode'] and isinstance(o.get('t'), (int, float))
                                and x['t'] <= o['t'] <= y['t']
                                and not (o['t'] == x['t'] and o['equipe'] == x['equipe'] and o['type'] in foul_types)
                                for o in events)):
                after_own_foul.append((x, y))
                flagged_shots.add(id(y))
                break
    if after_own_foul:
        x, y = after_own_foul[0]
        n = len(after_own_foul)
        what = f"{'tir' if y['type'] == 'tir' else 'passe'} {cap_ref(y['joueur']) + ' ' if y['joueur'] else ''}de {names[y['equipe']]}"
        issues.append(f"{_pl(n, '1 tir / passe codé', f'{n} tirs / passes codés')} 1 s après une faute de la même équipe, sans autre action "
                      f"codée entre les deux (1er : {TYPE_LABEL.get(x['type'], x['type']).lower()} {cap_ref(x['joueur']) + ' ' if x['joueur'] else ''}"
                      f"de {names[x['equipe']]} à {_clock(x)}, puis {what} à {_clock(y)}) — après sa faute, le ballon est à l'adversaire "
                      "(coup franc ou penalty) : équipe d'une ligne inversée ou chrono à vérifier.")
    # 10 decies (P2-1447). Tir ou passe d'une équipe 1 s après SON PROPRE tir « hors cadre » (même période, hors tirs au
    #     but), sans aucune autre ligne codée entre les deux : le ballon est sorti derrière la ligne de but, dernière touche
    #     de l'attaquante -> renvoi (goal throw) pour l'adversaire (une déviation de la gardienne, qui donne un corner, se code
    #     « arrêt » / « contre »). Seules les autres lignes de la même équipe au même instant que le tir (fin de possession,
    #     tir codé deux fois) n'excusent pas. Même instant (ordre inconnu), 2 s ou plus, tir « poteau » / « arrêt »
    #     (rebond possible), autre période : rien. Tirs / passes déjà signalés : pas répétés. Signalé seulement.
    after_own_miss = []
    for x in events:
        if (x['type'] != 'tir' or x.get('issue') != 'hors_cadre' or x['equipe'] not in ('A', 'B')
                or x.get('situation') == 'tirs_au_but' or not isinstance(x.get('t'), (int, float))):
            continue
        for y in events:
            if (y['type'] in ('tir', 'passe') and y['equipe'] == x['equipe'] and y['periode'] == x['periode']
                    and isinstance(y.get('t'), (int, float)) and 0 < y['t'] - x['t'] <= 1
                    and y.get('situation') != 'tirs_au_but' and id(y) not in flagged_shots
                    and not any(o is not x and o is not y and o['periode'] == x['periode'] and isinstance(o.get('t'), (int, float))
                                and x['t'] <= o['t'] <= y['t']
                                and not (o['t'] == x['t'] and o['equipe'] == x['equipe'])
                                for o in events)):
                after_own_miss.append((x, y))
                flagged_shots.add(id(y))
                break
    if after_own_miss:
        x, y = after_own_miss[0]
        n = len(after_own_miss)
        what = f"{'tir' if y['type'] == 'tir' else 'passe'} {cap_ref(y['joueur']) + ' ' if y['joueur'] else ''}de {names[y['equipe']]}"
        issues.append(f"{_pl(n, '1 tir / passe codé', f'{n} tirs / passes codés')} 1 s après un tir hors cadre de la même équipe, sans "
                      f"autre action codée entre les deux (1er : tir hors cadre {cap_ref(x['joueur']) + ' ' if x['joueur'] else ''}de "
                      f"{names[x['equipe']]} à {_clock(x)}, puis {what} à {_clock(y)}) — après un tir hors cadre, le ballon revient à "
                      "l'adversaire (renvoi) : équipe d'une ligne inversée, issue du tir ou chrono à vérifier.")
    # 10 nonies (P2-1446). Passe d'une équipe 1 s après qu'elle a perdu le ballon (sa perte, une interception, une relance
    #     réussie ou une passe réussie de l'adversaire), même période, sans aucune autre ligne codée entre les deux : le
    #     ballon est à l'adversaire -> équipe d'une ligne inversée ou chrono à vérifier. Complète 10 quinquies / septies
    #     (tirs). Seules les lignes adverses de récupération au même instant que la perte (interception qui accompagne la
    #     perte) et les autres passes réussies / possessions de l'équipe qui a le ballon n'excusent pas. Même instant (ordre
    #     inconnu), 2 s ou plus, passes déjà signalées par 10 octies : rien. Signalé seulement.
    #     P2-1448 : le sprint gagné par l'adversaire (début de période) compte comme une perte de ballon.
    def _gives_ball(g):
        """Équipe qui perd le ballon sur la ligne g (ou None)."""
        if g['equipe'] not in ('A', 'B'):
            return None
        if g['type'] == 'perte':
            return g['equipe']
        if g['type'] == 'interception' or (g['type'] in ('relance', 'passe') and g.get('issue') == 'reussie'):
            return other_team(g['equipe'])
        if g['type'] == 'sprint' and g.get('issue') in ('', None, 'gagne'):  # P2-1448 : la gagnante du sprint a le ballon
            return other_team(g['equipe'])
        return None
    pass_after_loss = []
    for x in events:
        loser = _gives_ball(x)
        if loser is None or not isinstance(x.get('t'), (int, float)):
            continue
        for y in events:
            if (y['type'] == 'passe' and y['equipe'] == loser and y['periode'] == x['periode']
                    and isinstance(y.get('t'), (int, float)) and 0 < y['t'] - x['t'] <= 1 and id(y) not in flagged_shots
                    and not any(o is not x and o is not y and o['periode'] == x['periode'] and isinstance(o.get('t'), (int, float))
                                and x['t'] <= o['t'] <= y['t']
                                and not (o['t'] == x['t'] and _gives_ball(o) == loser)
                                and not (o['equipe'] == other_team(loser) and (o['type'] == 'possession' or (
                                    o['type'] == 'passe' and o.get('issue') == 'reussie')))
                                for o in events)):
                pass_after_loss.append((x, y))
                flagged_shots.add(id(y))
                break
    if pass_after_loss:
        x, y = pass_after_loss[0]
        n = len(pass_after_loss)
        kind = {'perte': 'perte', 'interception': 'interception', 'relance': 'relance réussie de la gardienne',
                'passe': 'passe réussie', 'sprint': 'sprint gagné'}[x['type']]
        issues.append(f"{_pl(n, '1 passe codée', f'{n} passes codées')} 1 s après que l'équipe qui passe a perdu le ballon, sans autre action "
                      f"codée entre les deux (1re : {kind} {cap_ref(x['joueur']) + ' ' if x['joueur'] else ''}de {names[x['equipe']]} à "
                      f"{_clock(x)}, puis passe {cap_ref(y['joueur']) + ' ' if y['joueur'] else ''}de {names[y['equipe']]} à {_clock(y)}) "
                      "— le ballon était à l'adversaire : équipe d'une ligne inversée ou chrono à vérifier.")
    # 10 sexies (P2-1442). Temps mort demandé par une équipe 1 à 3 s de jeu après qu'elle a perdu le ballon (sa perte,
    #     une interception ou une relance réussie adverse), même période, sans aucune autre ligne codée entre les deux
    #     (faute adverse, but, reprise…) : seule l'équipe en possession (ou l'une ou l'autre après un but) peut demander un
    #     temps mort -> équipe du temps mort ou chrono à vérifier. Complète 4j-bis, qui ne regarde que les possessions
    #     codées (temps morts déjà signalés là : pas répétés). Même instant que la perte (ordre inconnu, P1-178) : rien.
    #     P2-1444 : idem après une faute COMMISE par l'équipe du temps mort (faute ordinaire, exclusion, penalty concédé) :
    #     le ballon revient à l'adversaire (coup franc, supériorité, penalty). Faute adverse au même instant (double
    #     faute) : excuse, comme toute autre ligne.
    #     P2-1447 / P2-1448 : idem après un tir hors cadre de l'équipe du temps mort (renvoi adverse) ou un sprint gagné
    #     par l'adversaire.
    already = {id(w) for w in timeout_wrong}
    def _loss_of(g, team):
        if g['type'] == 'perte':
            return g['equipe'] == team
        if g['type'] in ('faute', 'exclusion', 'penalty_concede'):  # P2-1444 : faute commise -> ballon à l'adversaire
            return g['equipe'] == team and g.get('issue') not in drawn_words
        if g['type'] == 'tir':  # P2-1447 : tir hors cadre -> renvoi pour l'adversaire
            return (g['equipe'] == team and g.get('issue') == 'hors_cadre' and g.get('situation') != 'tirs_au_but')
        return g['equipe'] == other_team(team) and (g['type'] == 'interception' or (g['type'] == 'relance' and g.get('issue') == 'reussie')
                                                    or (g['type'] == 'sprint' and g.get('issue') in ('', None, 'gagne')))  # P2-1448
    late_to = []
    for to in events:
        if to['type'] != 'temps_mort' or to['equipe'] not in ('A', 'B') or id(to) in already or not isinstance(to.get('t'), (int, float)):
            continue
        losses = [g for g in events if g['periode'] == to['periode'] and isinstance(g.get('t'), (int, float))
                  and 0 < to['t'] - g['t'] <= 3 and _loss_of(g, to['equipe'])]
        if not losses:
            continue
        x = max(losses, key=lambda g: g['t'])
        if not any(o is not to and o['periode'] == to['periode'] and isinstance(o.get('t'), (int, float))
                   and x['t'] <= o['t'] <= to['t'] and not (o['t'] <= x['t'] and _loss_of(o, to['equipe']))
                   and not (o['t'] > x['t'] and o['type'] == 'temps_mort' and o['equipe'] == to['equipe'])
                   for o in events):
            late_to.append((x, to))
    if late_to:
        x, to = late_to[0]
        kind = {'perte': 'perte', 'interception': 'interception', 'relance': 'relance réussie de la gardienne', 'faute': 'faute',
                'exclusion': 'exclusion', 'penalty_concede': 'penalty concédé', 'tir': 'tir hors cadre',
                'sprint': 'sprint gagné'}[x['type']]
        just_did = ("commettre une faute (le ballon revient à l'adversaire)" if x['type'] in ('faute', 'exclusion', 'penalty_concede')
                    else "tirer hors cadre (renvoi pour l'adversaire)" if x['type'] == 'tir'
                    else "perdre le sprint (le ballon est à l'adversaire)" if x['type'] == 'sprint' else 'perdre le ballon')
        issues.append(f"{_pl(len(late_to), '1 temps mort codé', f'{len(late_to)} temps morts codés')} pour l'équipe qui vient de "
                      f"{just_did}, "
                      f"sans autre action codée entre les deux (1er : {kind} {cap_ref(x['joueur']) + ' ' if x['joueur'] else ''}de "
                      f"{names[x['equipe']]} à {_clock(x)}, puis temps mort de {names[to['equipe']]} à {_clock(to)}) — seule l'équipe en "
                      "possession (ou l'une ou l'autre après un but) peut demander un temps mort : équipe du temps mort ou chrono à vérifier.")
    if len(issues) > MAX_ISSUES:
        issues = issues[:MAX_ISSUES] + [f"… et {len(issues) - MAX_ISSUES} {_pl(len(issues) - MAX_ISSUES, 'autre point', 'autres points')}."]
    return issues
