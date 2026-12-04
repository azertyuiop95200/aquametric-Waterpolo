"""Période et chrono d'un instant vidéo, LUS au tableau d'affichage (lectures OCR de l'analyse vidéo).

Pur Python. Sert aux fichiers d'événements datés seulement par le temps vidéo (timelines Sportscode/Nacsport,
CSV avec la seule colonne video_s) : la période et le chrono ne sont jamais calculés par une règle de trois sur la
durée de la vidéo (le chrono s'arrête à chaque coup de sifflet) ; ils sont repris des lectures du tableau qui
encadrent l'instant, et seulement si ces lectures sont proches et cohérentes. Sinon l'événement est rejeté avec
la raison, rien n'est deviné.
"""
from bisect import bisect_left, bisect_right

MIN_CONFIDENCE = 0.45
MAX_GAP_S = 8.0       # lecture du tableau à plus de 8 s de l'instant : trop loin pour savoir ce qu'a fait le chrono
TOLERANCE_S = 1.5     # lectures entières du tableau, échantillonnage de la vidéo
EXACT_S = 0.5


def usable_readings(observations):
    """Lectures fiables [(seconde vidéo, période, chrono restant s)] triées ; replays/pauses/faible confiance écartés."""
    out = []
    for o in observations or []:
        if not isinstance(o, dict) or o.get('is_replay') or o.get('is_break'):
            continue
        try:
            second, period, clock = float(o.get('second')), int(o.get('period')), int(o.get('clock_seconds'))
            confidence = float(o.get('ocr_confidence', 1.0) if o.get('ocr_confidence') is not None else 1.0)
        except (TypeError, ValueError):
            continue
        if confidence < MIN_CONFIDENCE or not 1 <= period <= 8 or not 0 <= clock <= 15 * 60 or second < 0:
            continue
        out.append((second, period, clock))
    out.sort()
    return out


def clock_at(second, readings):
    """(période, chrono restant en s, None) ou (None, None, raison) pour l'instant vidéo ``second``."""
    if not readings:
        return None, None, "aucune lecture du tableau (période/chrono) dans l'analyse vidéo"
    try:
        s = float(second)
    except (TypeError, ValueError):
        return None, None, 'temps vidéo illisible'
    times = [r[0] for r in readings]
    exact = [r for r in readings[bisect_left(times, s - EXACT_S):bisect_right(times, s + EXACT_S)]]
    if exact and len({(r[1], r[2]) for r in exact}) == 1:
        return exact[0][1], float(exact[0][2]), None
    i = bisect_right(times, s)
    prev = readings[i - 1] if i > 0 else None
    nxt = readings[i] if i < len(readings) else None
    if not prev or not nxt or s - prev[0] > MAX_GAP_S or nxt[0] - s > MAX_GAP_S:
        return None, None, f"aucune lecture du tableau à moins de {MAX_GAP_S:g} s avant ET après {s:g} s"
    if prev[1] != nxt[1]:
        return None, None, f"changement de période au tableau autour de {s:g} s — instant à vérifier"
    dt, dc = nxt[0] - prev[0], prev[2] - nxt[2]
    if 0 <= dc <= TOLERANCE_S:
        return prev[1], float(prev[2]) - min(dc, s - prev[0]), None  # chrono arrêté (ou presque)
    if abs(dc - dt) <= TOLERANCE_S:
        return prev[1], max(0.0, float(prev[2]) - (s - prev[0])), None  # chrono qui tourne
    return None, None, (f"lectures du tableau incohérentes autour de {s:g} s (chrono arrêté puis relancé, ou mal lu) "
                        "— instant à vérifier")


def clock_label(seconds):
    whole = int(round(seconds))
    return f'{whole // 60}:{whole % 60:02d}'
