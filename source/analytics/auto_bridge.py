"""Observations automatiques de la vidéo (moteur d'actions) -> lignes du moteur statistique.

Aucune saisie manuelle : chaque observation retenue par le moteur (champ `counted`) devient
une ligne du rapport. Les observations d'équipe inconnue sont comptées à part, jamais attribuées.
Les positions de tir proviennent de la zone déclarée (approximation signalée dans le rapport).
"""
from collections import Counter

SHOT = {'goal': 'but', 'shot_on_target': 'arret', 'shot_off_target': 'hors_cadre', 'shot_blocked': 'contre',
        'shot_unknown': 'inconnue'}
SIMPLE = {'turnover': ('perte', ''), 'interception': ('interception', ''), 'block': ('contre', ''),
          'duel_won': ('duel', 'gagne'), 'duel_lost': ('duel', 'perdu'), 'foul': ('faute', ''),
          'exclusion_committed': ('exclusion', ''), 'penalty_committed': ('penalty_concede', ''),
          'goalkeeper_restart': ('relance', 'reussie'), 'rotation_in': ('entree', ''), 'rotation_out': ('sortie', '')}
EARNED = {'exclusion_earned': 'exclusion', 'penalty_earned': 'penalty_concede'}
PHASE = {'power_play': 'superiorite', 'penalty_kill': 'inferiorite', 'counterattack': 'contre_attaque',
         'centre_play': 'centre'}
ZONE_XY = {'wing_left': (3.0, 2.5), 'flat_left': (5.0, 6.0), 'point': (7.0, 10.0), 'flat_right': (5.0, 14.0),
           'wing_right': (3.0, 17.5), 'centre': (2.0, 10.0), 'post_left': (1.5, 8.5), 'post_right': (1.5, 11.5),
           'penalty': (5.0, 10.0)}
OUTCOME = {'goal': 'but', 'save': 'tir_rate', 'off_target': 'tir_rate', 'post': 'tir_rate', 'blocked': 'tir_rate',
           'bad_pass': 'perte', 'steal': 'perte', 'offensive_foul': 'perte', 'handling': 'perte',
           'shot_clock': 'fin_30s', 'period_end': 'fin_periode'}


def _team(side):
    return {'for': 'A', 'against': 'B'}.get(side)


def _clock(e, part, multi_part):
    period = e.get('period') or (part if multi_part else 1)
    period = max(1, min(int(period), 20))
    gc = e.get('game_clock_seconds')
    if gc is None:
        gc = max(0.0, 480.0 - float(e.get('second', 0)) % 480.0)     # approximation, signalée
    return period, f'{int(gc // 60)}:{int(gc % 60):02d}'


SHOT_KINDS = {'goal', 'shot_on_target', 'shot_off_target', 'shot_blocked', 'shot_unknown'}


def _other_side(side):
    return {'for': 'against', 'against': 'for'}.get(side)


def infer_sides(events):
    """Équipe déduite des règles du jeu, jamais de la couleur des bonnets (instable d'une
    séquence à l'autre dans les réponses du modèle) :
    - un arrêt de l'équipe X à moins de 2 s d'un tir -> le tir est de l'autre équipe (et réciproquement) ;
    - après un but, l'équipe qui l'a encaissé relance : début de possession de X dans les 20 s
      -> but de l'autre équipe.
    Renvoie (événements, nombre d'attributions déduites)."""
    ev = sorted((dict(e) for e in events), key=lambda e: (e.get('video_part', 1), float(e.get('second', 0) or 0)))
    inferred = 0
    for i, e in enumerate(ev):
        if e.get('side') in ('for', 'against') or not e.get('counted'):
            continue
        t, part, kind = float(e.get('second', 0) or 0), e.get('video_part', 1), e.get('event_type')
        near = [o for o in ev if o is not e and o.get('video_part', 1) == part and o.get('counted')
                and o.get('side') in ('for', 'against')]
        guess = None
        if kind in ('shot_on_target', 'shot_unknown', 'goal'):
            saves = [o for o in near if o.get('event_type') == 'save' and abs(float(o['second']) - t) <= 2.0]
            if saves and kind != 'goal':
                guess = _other_side(saves[0]['side'])
            if guess is None and kind == 'goal':
                restarts = [o for o in near if o.get('event_type') == 'possession_start' and 0 < float(o['second']) - t <= 20]
                if restarts:
                    guess = _other_side(min(restarts, key=lambda o: float(o['second']))['side'])
        elif kind == 'save':
            shots = [o for o in near if o.get('event_type') in SHOT_KINDS and o.get('event_type') != 'goal'
                     and abs(float(o['second']) - t) <= 2.0]  # un but n'est jamais arrêté
            if shots:
                guess = _other_side(shots[0]['side'])
        if guess:
            e['side'] = guess
            e['side_inferred'] = True
            inferred += 1
    return ev, inferred


def dedupe(events):
    """Même équipe, même joueuse, à moins de 1,5 s : un but annule le tir cadré/arrêté
    concurrent ; deux observations identiques n'en font qu'une. Renvoie (événements, retirés)."""
    ev = sorted(events, key=lambda e: (e.get('video_part', 1), float(e.get('second', 0) or 0)))
    drop = set()
    for i, e in enumerate(ev):
        if not e.get('counted') or id(e) in drop:
            continue
        for o in ev[i + 1:]:
            if o.get('video_part', 1) != e.get('video_part', 1) or float(o['second']) - float(e['second']) > 1.5:
                break
            if not o.get('counted') or o.get('side') != e.get('side'):
                continue
            same_actor = (o.get('cap_number') or None) == (e.get('cap_number') or None)
            kinds = {e.get('event_type'), o.get('event_type')}
            if o.get('event_type') == e.get('event_type') and same_actor:
                drop.add(id(o))
            elif 'goal' in kinds and kinds & {'shot_on_target', 'shot_unknown'} and same_actor:
                drop.add(id(e) if e.get('event_type') != 'goal' else id(o))
    kept = [e for e in ev if id(e) not in drop]
    return kept, len(ev) - len(kept)


def observations_to_rows(events):
    """events : observations `counted` du moteur d'actions, avec `video_part` (1..n)."""
    events, removed = dedupe(events)
    events, inferred = infer_sides(events)
    parts = {e.get('video_part', 1) for e in events}
    multi = len(parts) > 1
    rows, stats = [], Counter()
    open_poss = {}
    for e in sorted(events, key=lambda e: (e.get('video_part', 1), e.get('second', 0))):
        if not e.get('counted'):
            stats['non_retenues'] += 1
            continue
        kind, side = e.get('event_type'), e.get('side')
        team = _team(side)
        if team is None:
            stats['equipe_inconnue'] += 1
            continue
        period, chrono = _clock(e, e.get('video_part', 1), multi)
        if e.get('game_clock_seconds') is None and kind != 'possession_end':
            stats['chrono_estime'] += 1
        cap = str(e['cap_number']) if e.get('cap_number') else ''
        base = dict(periode=period, chrono=chrono, equipe=team, joueur=cap, video_s=e.get('second', ''),
                    situation='', note=(e.get('evidence') or '')[:160])
        if kind in SHOT:
            sit = 'penalty' if e.get('shot_type') == 'penalty' or e.get('zone') == 'penalty' else PHASE.get(e.get('phase'), 'indeterminee')
            xy = ZONE_XY.get(e.get('zone'))
            if xy:
                stats['tirs_zone_estimee'] += 1
            rows.append(dict(base, type='tir', issue=SHOT[kind], situation=sit,
                             x=xy[0] if xy else '', y=xy[1] if xy else ''))
        elif kind == 'pass_complete':
            rec = e.get('receiver_cap_number')
            rows.append(dict(base, type='passe', issue='reussie', joueur2=str(rec) if rec else ''))
        elif kind == 'bad_pass':
            rows.append(dict(base, type='passe', issue='ratee'))
        elif kind in SIMPLE:
            t, issue = SIMPLE[kind]
            rows.append(dict(base, type=t, issue=issue))
        elif kind in EARNED:
            # Même décision déjà enregistrée côté fautif : une seule ligne.
            committed = kind.replace('earned', 'committed')
            if any(o.get('counted') and o.get('event_type') == committed and o.get('side') == _other_side(side)
                   and abs(float(o.get('second', 0)) - float(e.get('second', 0))) <= 8 for o in events):
                continue
            other = 'B' if team == 'A' else 'A'
            rows.append(dict(base, equipe=other, joueur='', joueur2=cap, type=EARNED[kind], issue=''))
        elif kind == 'possession_start':
            row = dict(base, type='possession', issue='', situation=PHASE.get(e.get('phase'), 'indeterminee'))
            rows.append(row)
            open_poss[team] = row
        elif kind == 'possession_end':
            row = open_poss.pop(team, None)
            if row is not None:
                row['issue'] = OUTCOME.get(e.get('possession_outcome'), '')
        else:
            stats['non_converties'] += 1
    for r in rows:                                   # possession sans fin observée
        if r['type'] == 'possession' and not r['issue']:
            r['issue'] = 'fin_periode'
            stats['possessions_sans_fin'] += 1
    stats['retenues'] = len(rows)
    stats['doublons_retires'] = removed
    stats['equipe_deduite'] = inferred
    stats['periodes_fiables'] = sum(1 for e in events if e.get('period') or e.get('game_clock_seconds') is not None) >= 0.5 * max(1, len(rows))
    return rows, dict(stats)
