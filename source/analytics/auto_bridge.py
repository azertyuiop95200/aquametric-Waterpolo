"""Observations automatiques de la vidéo (moteur d'actions) -> lignes du moteur statistique.

Aucune saisie manuelle : chaque observation retenue par le moteur (champ `counted`) devient
une ligne du rapport. Les observations d'équipe inconnue sont comptées à part, jamais attribuées.
Les positions de tir proviennent de la zone déclarée (approximation signalée dans le rapport).
"""
from collections import Counter

SHOT = {'goal': 'but', 'shot_on_target': 'arret', 'shot_off_target': 'hors_cadre', 'shot_blocked': 'contre'}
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


def observations_to_rows(events):
    """events : observations `counted` du moteur d'actions, avec `video_part` (1..n)."""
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
            sit = 'penalty' if e.get('shot_type') == 'penalty' or e.get('zone') == 'penalty' else PHASE.get(e.get('phase'), 'jeu_place')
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
            other = 'B' if team == 'A' else 'A'
            rows.append(dict(base, equipe=other, joueur='', joueur2=cap, type=EARNED[kind], issue=''))
        elif kind == 'possession_start':
            row = dict(base, type='possession', issue='', situation=PHASE.get(e.get('phase'), 'jeu_place'))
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
    return rows, dict(stats)
