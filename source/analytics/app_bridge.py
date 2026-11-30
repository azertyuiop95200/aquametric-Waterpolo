"""Pont entre l'appli AquaMetric (Event, EventContext, Player) et le moteur statistique.

Pur Python (aucun import FastAPI/SQLAlchemy) pour rester testable isolément.
"""
import csv
import io

from analytics.events import load_events

COLS = ['periode', 'chrono', 'equipe', 'joueur', 'type', 'issue', 'situation', 'x', 'y', 'joueur2', 'video_s', 'note']
MAX_EVENTS = 3000

# Événements vérifiés de l'appli -> (type, issue, équipe relative à la perspective)
APP_MAP = {
    'goal': ('tir', 'but', 'same'), 'shot_on_target': ('tir', 'arret', 'same'),
    'shot_off_target': ('tir', 'hors_cadre', 'same'), 'shot_blocked': ('tir', 'contre', 'same'),
    'block': ('contre', '', 'same'), 'interception': ('interception', '', 'same'),
    'turnover': ('perte', '', 'same'), 'bad_pass': ('perte', '', 'same'),
    'exclusion_committed': ('exclusion', '', 'same'), 'exclusion': ('exclusion', '', 'same'),
    'exclusion_earned': ('exclusion', '', 'other'),
    'penalty_committed': ('penalty_concede', '', 'same'), 'penalty_earned': ('penalty_concede', '', 'other'),
    'pass_complete': ('passe', 'reussie', 'same'), 'duel_won': ('duel', 'gagne', 'same'),
    'duel_lost': ('duel', 'perdu', 'same'), 'foul': ('faute', '', 'same'),
}
PHASE_MAP = {'power_play': 'superiorite', 'penalty_kill': 'inferiorite', 'counterattack': 'contre_attaque',
             'centre_play': 'centre'}


def rows_to_csv(rows):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=COLS, extrasaction='ignore', lineterminator='\n')
    w.writeheader()
    for r in rows:
        w.writerow({c: '' if r.get(c) is None else str(r.get(c))[:300] for c in COLS})
    return buf.getvalue()


def validate_payload(payload):
    """Données envoyées par la page de codage -> (lignes nettoyées, erreurs). Lève ValueError si structure invalide."""
    if not isinstance(payload, dict) or not isinstance(payload.get('events'), list):
        raise ValueError('Format attendu : {"events": [...], "equipes": [A, B]}')
    events = payload['events']
    if len(events) > MAX_EVENTS:
        raise ValueError(f'Trop d\'événements (max {MAX_EVENTS}).')
    if not all(isinstance(e, dict) for e in events):
        raise ValueError('Chaque événement doit être un objet.')
    text = rows_to_csv(events)
    parsed, errors = load_events(text)
    names = payload.get('equipes') or []
    names = [str(n).strip()[:80] for n in names][:2] if isinstance(names, list) else []
    return text, parsed, errors, names


def _clock_from_second(second):
    s = max(0.0, float(second or 0))
    periode = min(4, int(s // 480) + 1)
    rem = 480 - (s - (periode - 1) * 480)
    rem = max(0.0, min(480.0, rem))
    return periode, f'{int(rem // 60)}:{int(rem % 60):02d}'


def app_events_to_rows(events):
    """Événements vérifiés de l'appli -> lignes du moteur. Équipe A = perspective 'for'.

    Le temps vidéo est converti en période/chrono par tranches de 8 min : c'est une
    approximation signalée dans le rapport (le chrono réel s'arrête à chaque coup de sifflet).
    """
    rows = []
    for e in events:
        m = APP_MAP.get(getattr(e, 'event_type', ''))
        ctx = getattr(e, 'context_meta', None)
        persp = getattr(ctx, 'perspective', 'for') if ctx else 'for'
        if not m or persp not in ('for', 'against'):
            continue
        typ, issue, rel = m
        team = 'A' if persp == 'for' else 'B'
        if rel == 'other':
            team = 'B' if team == 'A' else 'A'
        player = getattr(e, 'player', None)
        cap = getattr(player, 'cap_number', None) if player is not None else None
        joueur = str(cap) if cap is not None else (getattr(player, 'name', '') if player is not None and rel == 'same' else '')
        periode, chrono = _clock_from_second(getattr(e, 'second', 0))
        phase = getattr(ctx, 'phase_tag', 'auto') if ctx else 'auto'
        rows.append(dict(periode=periode, chrono=chrono, equipe=team, joueur=joueur if rel == 'same' else '',
                         type=typ, issue=issue, situation=PHASE_MAP.get(phase, 'jeu_place') if typ == 'tir' else '',
                         joueur2=joueur if rel == 'other' else '', video_s=getattr(e, 'second', ''),
                         note=(getattr(e, 'note', '') or '')[:200]))
    return rows
