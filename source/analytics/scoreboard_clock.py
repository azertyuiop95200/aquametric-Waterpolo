"""Période et chrono d'un instant vidéo, LUS au tableau d'affichage (lectures OCR de l'analyse vidéo).

Pur Python. Sert aux fichiers d'événements datés seulement par le temps vidéo (timelines Sportscode/Nacsport,
CSV avec la seule colonne video_s) : la période et le chrono ne sont jamais calculés par une règle de trois sur la
durée de la vidéo (le chrono s'arrête à chaque coup de sifflet) ; ils sont repris des lectures du tableau qui
encadrent l'instant, et seulement si ces lectures sont proches et cohérentes. Sinon l'événement est rejeté avec
la raison, rien n'est deviné.
"""
import math
import re
from bisect import bisect_left, bisect_right

MIN_CONFIDENCE = 0.45
MAX_GAP_S = 8.0       # lecture du tableau à plus de 8 s de l'instant : trop loin pour savoir ce qu'a fait le chrono
TOLERANCE_S = 1.5     # lectures entières du tableau, échantillonnage de la vidéo
EXACT_S = 0.5
NARROW_WINDOW_S = 3.0  # P2-1499 : fenêtre certaine maximale pour situer un chrono entre deux lectures espacées de 8 à 15 s
WIDE_GAP_S = 15.0      # P2-1499 : écart maximal entre deux lectures pour situer un chrono (fenêtre étroite exigée au-delà de 8 s)
STOPPED_GAP_S = 180.0  # P2-1576 : bandeau masqué pendant un arrêt (temps mort, blessure) : même chrono lu avant et après



def _fr(v, spec='g'):
    """Nombre à la française dans les messages (passage 188) : « 12,5 s », pas « 12.5 s »."""
    return format(v, spec).replace('.', ',')


def _link_parts_of(observations):
    """P2-2530 : parties (liens YouTube) des lectures d'un match capturé lien par lien (agrégat : chaque lecture porte
    ``partie``, instants recalés sur la chronologie du match) ; [] pour une vidéo importée ou un lien unique."""
    rows = []
    for o in observations or []:
        if not isinstance(o, dict) or o.get('partie') in (None, ''):
            continue
        try:
            rows.append((float(o.get('second')), int(o.get('partie'))))
        except (TypeError, ValueError):
            continue
    return sorted(rows) if len({p for _s, p in rows}) > 1 else []


_VIDEO_SECONDS = re.compile(r"(\d) s de vidéo(?! nouvelle)")
_ABSENT_FROM_VIDEO = re.compile(r"\b(absent(?:e|s|es)?) de la vidéo\b")


def in_match_videos(text):
    """P2-2542 : match YouTube en plusieurs liens : « morceau absent de la vidéo » → « morceau absent des vidéos du
    match » (aucun des liens ne le filme ; il n'y a pas une vidéo)."""
    return _ABSENT_FROM_VIDEO.sub(r"\1 des vidéos du match", text) if isinstance(text, str) else text


def _in_match_chronology(messages, observations):
    """P2-2541 : match YouTube capturé lien par lien (lectures ``partie``) : « 131,7 s de vidéo » → « 131,7 s de la
    chronologie du match » (il n'y a pas une vidéo de cette durée). Vidéo importée / lien unique : inchangé."""
    if not messages or not _link_parts_of(observations):
        return messages
    if isinstance(messages, str):
        return in_match_videos(_VIDEO_SECONDS.sub(r"\1 s de la chronologie du match", messages))
    return [in_match_videos(_VIDEO_SECONDS.sub(r"\1 s de la chronologie du match", m)) if isinstance(m, str) else m
            for m in messages]


def _span_unit(observations):
    """P2-2530 : « s de vidéo » ; match en plusieurs liens : « s de la chronologie du match » (il n'y a pas une vidéo)."""
    return "s de la chronologie du match" if _link_parts_of(observations) else "s de vidéo"


def link_switch_parts(observations, start, end):
    """P2-2540 : (vidéo d'avant, vidéo d'après) quand la fenêtre [start, end] de la chronologie du match va de la fin
    d'un lien YouTube du match au début du suivant ; None sinon (vidéo importée, lien unique, fenêtre dans une vidéo)."""
    rows = _link_parts_of(observations)
    try:
        start, end = float(start), float(end)
    except (TypeError, ValueError):
        return None
    before = [p for sec, p in rows if sec <= start + 0.05]
    after = [p for sec, p in rows if sec >= end - 0.05]
    if before and after and before[-1] != after[0]:
        return before[-1], after[0]
    return None


def _jump_name(observations, start, end):
    """P2-2530 : « un saut de la vidéo » ; fenêtre [start, end] qui va de la fin d'un lien YouTube du match au début du
    suivant : « au passage de la vidéo 1 à la vidéo 2 (lien suivant du match) » — ce n'est pas un saut DANS une vidéo."""
    sw = link_switch_parts(observations, start, end)
    if sw:
        return f"au passage de la vidéo {sw[0]} à la vidéo {sw[1]} (lien suivant du match)", "ce passage"
    fs = file_switch_parts(observations, start, end)
    if fs:
        name = f" « {fs[2]} »" if fs[2] else ""
        return f"au passage du fichier {fs[0]} au fichier {fs[1]}{name} (vidéo assemblée)", "ce passage"
    return "à un saut de la vidéo", "le saut"


def file_switch_parts(observations, start, end):
    """P2-2552 : vidéo assemblée de plusieurs fichiers importés (lectures étiquetées ``fichier`` / ``fichier_nom`` par
    l'application) : (fichier d'avant, fichier d'après, nom du fichier d'après) quand la fenêtre [start, end] va d'une
    lecture d'un fichier à une lecture du suivant ; None sinon (un seul fichier, lien, fenêtre dans un fichier)."""
    rows = []
    for o in observations or []:
        if not isinstance(o, dict) or o.get('fichier') in (None, ''):
            continue
        try:
            rows.append((float(o.get('second')), int(o.get('fichier')), str(o.get('fichier_nom') or '')))
        except (TypeError, ValueError):
            continue
    if len({f for _s, f, _n in rows}) < 2:
        return None
    rows.sort()
    try:
        start, end = float(start), float(end)
    except (TypeError, ValueError):
        return None
    before = [r for r in rows if r[0] <= start + 0.05]
    after = [r for r in rows if r[0] >= end - 0.05]
    if before and after and before[-1][1] != after[0][1]:
        return before[-1][1], after[0][1], after[0][2]
    return None


def usable_readings(observations):
    """Lectures fiables [(seconde vidéo, période, chrono restant s)] triées ; replays/pauses/faible confiance écartés."""
    out = []
    for o in observations or []:
        if not isinstance(o, dict) or o.get('is_replay') or o.get('is_break'):
            continue
        try:
            second, period, clock = float(o.get('second')), int(o.get('period')), int(o.get('clock_seconds'))
            confidence = float(o.get('ocr_confidence', 1.0) if o.get('ocr_confidence') is not None else 1.0)
        except (TypeError, ValueError, OverflowError):  # P1-212 : période « Infinity » (JSON) -> OverflowError
            continue
        if not math.isfinite(second) or not math.isfinite(confidence):
            continue  # P1-212 : seconde NaN gardée -> tri et recherche (bisect) des lectures faussés
        if confidence < MIN_CONFIDENCE or not 1 <= period <= 8 or not 0 <= clock <= 15 * 60 or second < 0:
            continue
        out.append((second, period, clock))
    out.sort()
    return _drop_isolated_misreads(out)


def _possible(a, b):
    """Chrono restant de ``b`` atteignable depuis ``a`` (même période) : il ne remonte pas et ne descend pas plus vite
    que le temps vidéo (il peut s'arrêter à chaque sifflet), à la tolérance des lectures entières près."""
    dt, dc = b[0] - a[0], a[2] - b[2]
    return -TOLERANCE_S <= dc <= dt + TOLERANCE_S


def _drop_isolated_misreads(readings):
    """P2-1290 : chrono mal lu de quelques secondes sous forte compression (« 5:05 » pour 5:09, confiance 88 %).

    Une lecture est écartée seulement quand ses deux voisines (même période, à moins de 2 × MAX_GAP_S l'une de l'autre)
    sont compatibles entre elles ET qu'elle est physiquement impossible face à l'une d'elles (chrono qui remonte, ou
    qui descend plus vite que la vidéo). Jamais corrigée ni remplacée : l'instant est alors daté par ses voisines
    cohérentes, ou laissé « à vérifier ». Toutes les lectures sont jugées sur la liste d'origine (aucun effet domino)."""
    drop = set()
    for i in range(1, len(readings) - 1):
        prev, cur, nxt = readings[i - 1], readings[i], readings[i + 1]
        if not prev[1] == cur[1] == nxt[1] or nxt[0] - prev[0] > 2 * MAX_GAP_S:
            continue
        if _possible(prev, nxt) and not (_possible(prev, cur) and _possible(cur, nxt)):
            drop.add(i)
    return [r for i, r in enumerate(readings) if i not in drop] if drop else readings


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
    if not prev or not nxt:
        return None, None, f"aucune lecture du tableau à moins de {_fr(MAX_GAP_S)} s avant ET après {_fr(s)} s"
    dt, dc = nxt[0] - prev[0], prev[2] - nxt[2]
    if s - prev[0] > MAX_GAP_S or nxt[0] - s > MAX_GAP_S:
        # P2-1499 : lectures espacées de 8 à 15 s (analyse d'un fichier) gardées seulement si le chrono a couru sans
        # arrêt entre elles (ou est resté arrêté) : sa valeur à l'instant est alors connue à la tolérance de lecture près.
        if not (dt <= WIDE_GAP_S and prev[1] == nxt[1] and (abs(dc - dt) <= TOLERANCE_S or 0 <= dc <= TOLERANCE_S)):
            if _stopped_through(readings, i - 1, i):
                return prev[1], float(prev[2]), None
            return None, None, f"aucune lecture du tableau à moins de {_fr(MAX_GAP_S)} s avant ET après {_fr(s)} s"
    if prev[1] != nxt[1]:
        return None, None, f"changement de période au tableau autour de {_fr(s)} s — instant à vérifier"
    if 0 <= dc <= TOLERANCE_S:
        return prev[1], float(prev[2]) - min(dc, s - prev[0]), None  # chrono arrêté (ou presque)
    if abs(dc - dt) <= TOLERANCE_S:
        return prev[1], max(0.0, float(prev[2]) - (s - prev[0])), None  # chrono qui tourne
    return None, None, (f"lectures du tableau incohérentes autour de {_fr(s)} s (chrono arrêté puis relancé, ou mal lu) "
                        "— instant à vérifier")


def _edge_window(s, readings, i, part_offsets=None):
    """P2-2295 (sonde 669, ``sonde_deux_fichiers.py --sans-chrono --dater`` : but du journal à 91 s, au début du fichier 2
    qui commence à 90 s, première lecture de ce fichier Q2 4:56 à 93,1 s) : ligne rejetée « instant au début de la partie 2
    … non daté (le chrono a pu être arrêté entre le début de la partie et la première lecture) ». Arrêté ou non, le chrono
    y est entre 4:56 et 4:58 (il ne remonte pas, ne court pas plus vite que la vidéo) et la période est la même (une
    période ne change pas en 2 s). Instant dans une partie vidéo, AVANT sa première lecture (ou après sa dernière), à moins
    de 2 × ``TOLERANCE_S`` d'elle, aucune jonction de fichiers entre les deux, lecture confirmée par sa voisine de la même
    partie : fenêtre (période, milieu, lo, hi) ; fin de période possible dans la fenêtre (chrono trop bas) : None."""
    bounds = sorted(float(o) for o in part_offsets or [] if _num(o))

    def same_part(a, b):
        return not any(min(a, b) < off <= max(a, b) for off in bounds)
    nxt = readings[i] if i < len(readings) else None
    prev = readings[i - 1] if i > 0 else None
    if nxt and 0 < nxt[0] - s <= 2 * TOLERANCE_S and same_part(s, nxt[0]) and (prev is None or not same_part(prev[0], s)):
        after = readings[i + 1] if i + 1 < len(readings) else None
        if after and after[1] == nxt[1] and after[0] - nxt[0] <= WIDE_GAP_S and same_part(nxt[0], after[0]) \
                and _possible(nxt, after):
            lo, hi = float(nxt[2]), float(nxt[2]) + (nxt[0] - s)
            return nxt[1], round((lo + hi) / 2, 1), lo, hi
    if prev and 0 < s - prev[0] <= 2 * TOLERANCE_S and same_part(prev[0], s) and (nxt is None or not same_part(s, nxt[0])):
        before = readings[i - 2] if i > 1 else None
        lo, hi = float(prev[2]) - (s - prev[0]), float(prev[2])
        if before and before[1] == prev[1] and prev[0] - before[0] <= WIDE_GAP_S and same_part(before[0], prev[0]) \
                and _possible(before, prev) and lo >= 0:
            return prev[1], round((lo + hi) / 2, 1), lo, hi
    return None


def _num(x):
    try:
        float(x)
        return True
    except (TypeError, ValueError):
        return False


def clock_window_at(second, readings, part_offsets=None):
    """P2-2293 (sonde 669, ``sonde_un_fichier_pause.py --tm-vide 12 --tm-exclusion --tm-decalage 3 --sans-chrono --dater``) :
    temps mort de Lille codé (journal sans chrono, daté par le tableau) pendant le bandeau masqué : lectures Q2 7:41 à
    128,9 s puis Q2 7:38 à 143,9 s (15 s de vidéo, 3 s de chrono : chrono arrêté une partie du temps, ni « arrêté » ni
    « qui tourne » pour ``clock_at``, ni le même chrono pour P2-1576) → ligne rejetée « aucune lecture du tableau à moins
    de 8 s », alors que le chrono à 133 s est forcément entre 7:38 et 7:41 (il ne remonte pas et ne court pas plus vite
    que la vidéo). Fenêtre [lo, hi] du chrono possible à l'instant entre les deux lectures qui l'encadrent ; acceptée
    seulement si elle tient dans 2 × ``TOLERANCE_S`` (chrono au milieu, à la tolérance des lectures près, comme un chrono
    arrêté interpolé), même période, trou ≤ ``STOPPED_GAP_S``, aucune limite de partie vidéo entre les deux, et chacune
    des deux lectures confirmée par sa voisine extérieure (une lecture fausse ne suffit pas). Renvoie
    (période, chrono au milieu, lo, hi) ou None."""
    try:
        s = float(second)
    except (TypeError, ValueError):
        return None
    times = [r[0] for r in readings or []]
    i = bisect_right(times, s)
    edge = _edge_window(s, readings, i, part_offsets)  # P2-2295 : instant au bord d'une partie vidéo
    if edge:
        return edge
    if i < 2 or i + 1 >= len(readings):
        return None
    before, prev, nxt, after = readings[i - 2], readings[i - 1], readings[i], readings[i + 1]
    if prev[1] != nxt[1] or nxt[0] - prev[0] > STOPPED_GAP_S or not _possible(prev, nxt):
        return None
    for off in part_offsets or []:
        try:
            if prev[0] < float(off) <= nxt[0]:
                return None
        except (TypeError, ValueError):
            return None
    if not (before[1] == prev[1] and prev[0] - before[0] <= WIDE_GAP_S and _possible(before, prev)
            and after[1] == nxt[1] and after[0] - nxt[0] <= WIDE_GAP_S and _possible(nxt, after)):
        return None
    lo = max(float(nxt[2]), float(prev[2]) - (s - prev[0]))
    hi = min(float(prev[2]), float(nxt[2]) + (nxt[0] - s))
    if hi < lo:  # lectures entières : bornes croisées à la tolérance près
        lo, hi = hi, lo
    if hi - lo > 2 * TOLERANCE_S:
        return None
    return prev[1], round((lo + hi) / 2, 1), lo, hi


def _stopped_through(readings, i, j):
    """P2-1576 : bandeau masqué (ou illisible) pendant un arrêt de jeu — temps mort, blessure — entre les lectures ``i``
    et ``j`` : le chrono est forcément resté arrêté pendant tout le trou s'il affiche la même valeur (à la seconde entière
    près : lectures entières, reprise juste avant la lecture suivante), dans la même période, juste avant et juste après
    (il ne remonte jamais dans une période) ; l'instant est daté au chrono lu avant le trou (± 1 s). Chacune des deux lectures doit être
    confirmée par sa voisine extérieure (même période, à moins de ``WIDE_GAP_S``, compatible) : une seule lecture fausse
    ne suffit pas. Trou plafonné à ``STOPPED_GAP_S`` ; sinon rien n'est affirmé."""
    if i < 1 or j + 1 >= len(readings):
        return False
    before, prev, nxt, after = readings[i - 1], readings[i], readings[j], readings[j + 1]
    if not (prev[1] == nxt[1] and 0 <= prev[2] - nxt[2] <= 1 and nxt[0] - prev[0] <= STOPPED_GAP_S):
        return False
    return (before[1] == prev[1] and prev[0] - before[0] <= WIDE_GAP_S and _possible(before, prev)
            and after[1] == nxt[1] and after[0] - nxt[0] <= WIDE_GAP_S and _possible(nxt, after))


def video_second_at(period, clock, readings):
    """P2-1479 : instant vidéo où le tableau affiche ``period`` / ``clock`` (chrono restant, s) — l'inverse de
    ``clock_at``, pour situer sur la vidéo une action codée sans instant vidéo (capture d'un lien, codage sans lecteur).

    Seul le PREMIER passage du chrono à cette valeur compte (un sifflet arrête le chrono : l'action a lieu quand il
    s'arrête). Il faut deux lectures fiables consécutives de la même période, à moins de ``MAX_GAP_S`` l'une de l'autre,
    l'une au-dessus du chrono, l'autre à ou sous lui, compatibles (chrono qui ne remonte pas, ne court pas plus vite que
    la vidéo). Renvoie {'second', 'low', 'high'} (instant estimé et fenêtre où il se trouve forcément) ou None :
    aucune paire, ou plusieurs passages éloignés (vidéos qui se recouvrent, lectures fausses) — rien n'est deviné."""
    try:
        p, c = int(period), float(clock)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(c):
        return None
    found = []
    for a, b in zip(readings or [], (readings or [])[1:]):
        if a[1] != p or b[1] != p or b[0] - a[0] > WIDE_GAP_S or not (a[2] > c >= b[2]) or not _possible(a, b):
            continue
        # Chronos lus en secondes entières : ± 1 s sur chaque lecture.
        low = a[0] + min(max(0.0, a[2] - c - 1), b[0] - a[0])  # au plus tôt : le chrono a couru dès la 1re lecture
        high = max(low, b[0] - max(0.0, c - b[2] - 1))  # au plus tard : il a couru juste avant la 2e
        if b[0] - a[0] > MAX_GAP_S and high - low > NARROW_WINDOW_S:
            # P2-1499 : lectures espacées de 8 à 15 s (analyse d'un fichier : une lecture toutes les ~12,6 s) admises
            # seulement si la fenêtre certaine reste étroite, c.-à-d. si le chrono a couru presque sans arrêt entre elles
            # (le chrono ne court jamais plus vite que la vidéo : la fenêtre est une borne sûre).
            continue
        second = min(max(a[0] + (a[2] - c) - 0.5, low), high)
        found.append({"second": round(second, 1), "low": round(low, 1), "high": round(high, 1)})
    if not found:
        return None
    if found[-1]["second"] - found[0]["second"] > 3.0:
        return None
    return found[0]


def clock_label(seconds):
    whole = int(round(seconds))
    return f'{whole // 60}:{whole % 60:02d}'


CHECK_TOLERANCE_S = 10   # chrono noté à la main : écart toléré avec le tableau
MAX_CHECK_MESSAGES = 5


def _mmss(seconds):
    whole = int(round(float(seconds)))
    return f'{whole // 60}:{whole % 60:02d}'


def _shift_span(bad, ok, unit="s de vidéo"):
    """P2-1393 : où se trouve l'écart constant dans la vidéo. Si les événements en écart forment un seul morceau
    continu (aucun événement concordant entre eux) et que d'autres concordent hors de ce morceau, le décalage est dit
    LIMITÉ à ce morceau (ex. une partie / un fichier codé à part) : à recaler là seulement."""
    times = sorted(float(e['video_s']) for e, *_x in bad)
    if not times or not ok:
        return ""
    lo, hi = times[0], times[-1]
    if any(lo < t < hi for t in ok):
        return f" (de {_fr(lo)} s à {_fr(hi)} {unit}, mêlés à des événements qui concordent)"
    side = "avant" if all(t < lo for t in ok) else "après" if all(t > hi for t in ok) else "avant et après"
    piece = ("décalage limité à ce morceau de la chronologie du match — un lien codé à part ?" if unit != "s de vidéo"
             else "décalage limité à ce morceau de la vidéo — une partie ou un fichier codé à part ?")
    return f" (de {_fr(lo)} s à {_fr(hi)} {unit} ; les {len(ok)} événement(s) contrôlé(s) {side} concordent : {piece})"


def coding_vs_board(events, readings, names=None, observations=None):
    """P2-2541 : voir ``_coding_vs_board`` ; match YouTube en plusieurs liens : instants dits dans la chronologie du match."""
    return _in_match_chronology(_coding_vs_board(events, readings, names, observations), observations)


def _coding_vs_board(events, readings, names=None, observations=None):
    """P1-64 : période/chrono CODÉS comparés au tableau lu à l'instant vidéo de chaque événement codé.

    Signale (jamais ne corrige) : période différente, ou chrono à plus de 10 s ; un écart quasi constant sur la
    plupart des événements est dit une seule fois (vidéo du codage décalée / autre fichier vidéo). Seuls les événements
    avec un instant vidéo ET encadrés par des lectures fiables sont contrôlés (sinon : rien n'est affirmé)."""
    names = names or {'A': 'Équipe A', 'B': 'Équipe B'}
    if not readings:
        return []
    checked, bad, ok, jumps = 0, [], [], []
    for e in events:
        video = e.get('video_s')
        if video in (None, '') or e.get('situation') == 'tirs_au_but':
            continue
        period, clock, reason = clock_at(video, readings)
        if reason:
            jump = _unfilmed_jump(e, readings, names, observations)  # P3-1670
            if jump:
                jumps.append(jump)
            continue
        checked += 1
        coded_p, coded_c = int(e['periode']), float(e['chrono'])
        if coded_p != period or abs(coded_c - clock) > CHECK_TOLERANCE_S:
            bad.append((e, period, clock, coded_c - clock if coded_p == period else None))
        else:
            ok.append(float(video))
    jumps = jumps[:MAX_CHECK_MESSAGES]
    if not bad:
        return jumps
    deltas = sorted(d for *_x, d in bad if d is not None)
    if checked >= 3 and len(deltas) >= 0.6 * checked:
        median = deltas[len(deltas) // 2]
        if all(abs(d - median) <= 3 for d in deltas):
            return jumps + [f"Écart constant d'environ {abs(median):.0f} s entre le chrono codé et le tableau lu par la vidéo "
                    f"sur {len(deltas)} des {checked} événements contrôlés{_shift_span(bad, ok, _span_unit(observations))} — vidéo du codage "
                    "décalée ou autre fichier vidéo : synchronisation à vérifier."]
    out = []
    changes = _board_goal_changes(_score_readings(observations)) if observations else []
    shifted = _all_goals_shifted(bad, checked, readings, changes, names)
    if shifted:
        return jumps + [shifted]
    for e, period, clock, _d in bad[:MAX_CHECK_MESSAGES]:
        who = names.get(e.get('equipe'), e.get('equipe', ''))
        kind = 'but' if e.get('type') == 'tir' and e.get('issue') == 'but' else e.get('type', '')  # P2-1520
        out.append(f"{who} {kind} codé P{e['periode']} {_mmss(e['chrono'])} ; le tableau lu à "
                   f"{_fr(float(e['video_s']))} {_span_unit(observations)} indique P{period} {_mmss(clock)} — "
                   + _which_is_wrong(e, readings, changes, period))
    if len(bad) > MAX_CHECK_MESSAGES:
        out.append(f"{len(bad) - MAX_CHECK_MESSAGES} autre(s) événement(s) codé(s) en écart avec le tableau — à vérifier.")
    return jumps + out


def _confirmed(readings, i, step):
    """Lecture ``i`` confirmée par sa voisine (``step`` = -1 : celle d'avant, +1 : celle d'après) : même période, à
    moins de ``WIDE_GAP_S``, chronos compatibles — une seule lecture fausse ne suffit pas à affirmer un saut."""
    j = i + step
    if not 0 <= j < len(readings):
        return False
    a, b = (readings[j], readings[i]) if step < 0 else (readings[i], readings[j])
    return a[1] == b[1] and b[0] - a[0] <= WIDE_GAP_S and _possible(a, b)


def _unfilmed_jump(e, readings, names, observations=None):
    """P3-1670 : action codée avec un instant vidéo pris entre deux lectures de périodes différentes (saut de la
    vidéo : fin ou début de période non filmé, deux fichiers bout à bout) alors que sa période / son chrono codés
    tombent dans le passage absent de la vidéo : le chrono ne peut pas avoir couru autant en si peu de vidéo (il ne
    remonte jamais et ne court pas plus vite que la vidéo). Avant, rien n'était dit (« changement de période autour de
    … ») et le lien ▶ de l'action menait à un moment qui ne la montre pas. Lectures confirmées par une voisine ; écart
    toléré ``CHECK_TOLERANCE_S`` (chrono noté à la main). Rien n'est corrigé."""
    span = unfilmed_jump_span(e, readings)
    if not span:
        return None
    prev, nxt = span
    v, coded_p, coded_c = float(e['video_s']), int(e['periode']), float(e['chrono'])
    return _unfilmed_jump_text(e, prev, nxt, names, v, coded_p, coded_c,
                               link_switch_parts(observations, prev[0], nxt[0]))


def unfilmed_jump_span(e, readings):
    """P3-1680 : (lecture d'avant, lecture d'après) du saut de la vidéo où tombe l'instant vidéo de ``e`` quand sa
    période / son chrono codés sont dans le passage absent (critères de ``_unfilmed_jump``) ; None sinon. Sert aussi
    à la liste des buts : le lien ▶ d'un tel but ouvre un instant qui ne le montre pas."""
    try:
        v, coded_p, coded_c = float(e['video_s']), int(e['periode']), float(e['chrono'])
    except (TypeError, ValueError, KeyError, OverflowError):
        return None
    if not readings:
        return None
    times = [r[0] for r in readings]
    i = bisect_right(times, v)
    if i == 0 or i >= len(readings):
        return None
    prev, nxt = readings[i - 1], readings[i]
    if nxt[1] <= prev[1] or v - prev[0] > MAX_GAP_S or nxt[0] - v > MAX_GAP_S:
        return None
    if not (_confirmed(readings, i - 1, -1) and _confirmed(readings, i, 1)):
        return None
    if coded_p == nxt[1]:
        impossible = coded_c - nxt[2] > (nxt[0] - v) + CHECK_TOLERANCE_S
    elif coded_p == prev[1]:
        impossible = prev[2] - coded_c > (v - prev[0]) + CHECK_TOLERANCE_S
    else:
        return None
    return (prev, nxt) if impossible else None


def _unfilmed_jump_text(e, prev, nxt, names, v, coded_p, coded_c, switch=None):
    who = (names or {}).get(e.get('equipe'), e.get('equipe', ''))
    kind = 'but' if e.get('type') == 'tir' and e.get('issue') == 'but' else e.get('type', '')
    if switch:  # P2-2540 : fin d'un lien YouTube du match, début du suivant — pas un saut dans une vidéo
        return (f"{who} {kind} codé P{coded_p} {_mmss(coded_c)} à {_fr(round(v, 1))} s de la chronologie du match : le "
                f"tableau lit P{prev[1]} {_mmss(prev[2])} à {_fr(round(prev[0], 1))} s (fin de la vidéo {switch[0]}) puis "
                f"P{nxt[1]} {_mmss(nxt[2])} à {_fr(round(nxt[0], 1))} s (début de la vidéo {switch[1]}) — ce moment du "
                "match tombe entre les deux, filmé par aucun des deux liens (passage de la vidéo "
                f"{switch[0]} à la vidéo {switch[1]}) : l'action n'est pas filmée et son instant ne la montre pas "
                "(chrono codé ou instant à vérifier, rien n'est corrigé).")
    return (f"{who} {kind} codé P{coded_p} {_mmss(coded_c)} à {_fr(round(v, 1))} s de vidéo : le tableau lit "
            f"P{prev[1]} {_mmss(prev[2])} à {_fr(round(prev[0], 1))} s puis P{nxt[1]} {_mmss(nxt[2])} à "
            f"{_fr(round(nxt[0], 1))} s — ce moment du match tombe entre les deux, dans un passage absent de la vidéo "
            "(saut de la vidéo à cet endroit) : l'action n'est pas filmée et son instant vidéo ne la montre pas "
            "(chrono codé ou instant vidéo à vérifier, rien n'est corrigé).")


WHICH_MARGIN_S = 8.0  # P2-1520 : instant (ou chrono situé) à moins de 8 s d'un changement de score lu = « au but »


def _all_goals_shifted(bad, checked, readings, changes, names=None):
    """P2-1950 (sonde 635 : timeline décalée de 30 s, 2 buts codés) : TOUS les événements contrôlés (au moins 2) sont des
    buts en écart, et le chrono codé de chacun est lu au tableau sur un changement de score lu DIFFÉRENT, au même
    décalage d'instant vidéo (± 5 s) : la timeline est décalée d'un bloc. Avant, chaque but était dit à part (« instant
    vidéo ou chrono codé à vérifier ») — l'écart constant P1-64 exige 3 événements ; ici, les changements de score lus
    confirment chaque but. Un seul message ; rien n'est corrigé.

    P3-1951 : un but dont le chrono codé n'est pas lu au tableau (partie pas encore capturée, non filmée) est admis si son
    écart de chrono avec le tableau est le même (± 3 s, même période) que le décalage des buts situés (au moins un)."""
    if not changes or checked < 2 or len(bad) != checked:
        return None
    shifts, used, unplaced = [], set(), []
    for e, _period, _clock, delta in bad:
        if e.get('type') != 'tir' or e.get('issue') != 'but':
            return None
        placed = video_second_at(e.get('periode'), e.get('chrono'), readings)
        if not placed:
            if delta is None:
                return None
            unplaced.append((e, delta))
            continue
        lo, hi = float(placed['low']), float(placed['high'])
        hits = [i for i, c in enumerate(changes) if max(c[0] - hi, lo - c[1], 0.0) <= WHICH_MARGIN_S]
        if len(hits) != 1 or hits[0] in used:
            return None
        used.add(hits[0])
        shifts.append(float(placed['second']) - float(e['video_s']))
    if not shifts:
        return None
    ordered = sorted(shifts)
    median = ordered[len(ordered) // 2]
    if abs(median) <= GOAL_MARGIN_S or any(abs(s - median) > 5 for s in shifts):
        return None
    if any(abs(-d - median) > 5 for _e, d in unplaced):  # chrono restant : plus petit au codage → lu plus loin
        return None
    vids = sorted(float(e['video_s']) for e, *_x in bad)
    head = (f"Les {len(bad)} buts codés contrôlés sont tous en écart avec le tableau lu par la vidéo (instants vidéo de "
            f"{_fr(round(vids[0], 1))} s à {_fr(round(vids[-1], 1))} s), et le chrono codé de chacun est lu au tableau "
            f"sur un changement de score, environ {_fr(round(abs(median)))} s "
            f"{'plus loin' if median > 0 else 'plus tôt'} dans la vidéo")
    if unplaced:
        names = names or {}
        who = ', '.join(f"{names.get(e.get('equipe'), e.get('equipe', ''))} P{e.get('periode')} {_mmss(float(e['chrono']))}"
                        for e, _d in unplaced)
        n_ok = len(bad) - len(unplaced)
        head = (f"Les {len(bad)} buts codés contrôlés sont tous en écart avec le tableau lu par la vidéo (instants vidéo de "
                f"{_fr(round(vids[0], 1))} s à {_fr(round(vids[-1], 1))} s) : le chrono codé de "
                + (f"{n_ok} d'entre eux est lu" if n_ok > 1 else "l'un d'eux est lu")
                + f" au tableau sur un changement de score, environ {_fr(round(abs(median)))} s "
                f"{'plus loin' if median > 0 else 'plus tôt'} dans la vidéo, et l'écart de chrono "
                + ("de l'autre" if len(unplaced) == 1 else "des autres") + f" ({who}, chrono "
                "codé pas lu au tableau : pas encore capturé ou non filmé) est le même")
    return (head + " — instants vidéo du codage décalés d'un bloc "
            "(timeline faite sur un autre fichier vidéo, ou démarrée à un autre moment ?) : synchronisation à vérifier "
            "(les liens ▶ de ces buts mènent ailleurs dans la vidéo ; rien n'est corrigé).")


def _which_is_wrong(e, readings, changes, board_period=None):
    """P2-1520 : pour un BUT codé en écart avec le tableau, le score lu tranche quand un seul des deux repères tombe sur
    un changement de score lu (à ``WHICH_MARGIN_S`` près) et que l'autre est à plus de ``GOAL_MARGIN_S`` de tout
    changement : instant vidéo au but → chrono codé à vérifier ; chrono codé situé au but → instant vidéo à vérifier.
    Sinon (autre action, rien de sûr) : message inchangé. Jamais corrigé."""
    default = "période, chrono ou instant vidéo à vérifier."
    if not changes or e.get('type') != 'tir' or e.get('issue') != 'but':
        return default
    video = float(e['video_s'])
    placed = video_second_at(e.get('periode'), e.get('chrono'), readings)

    def nearest(lo, hi):
        """(écart en s au changement de score lu le plus proche, (score avant, score après))."""
        return min(((max(c[0] - hi, lo - c[1], 0.0), (c[2], c[3])) for c in changes), key=lambda x: x[0])

    dv, cv = nearest(video, video)
    dc, cc = nearest(float(placed['low']), float(placed['high'])) if placed else (math.inf, None)
    if dv <= WHICH_MARGIN_S and placed and dc > GOAL_MARGIN_S:
        what = "chrono codé" if str(board_period) == str(e.get('periode')) else "période ou chrono codés"
        return (f"{what} à vérifier (à cet instant vidéo, le score lu au tableau passe de {cv[0][0]}–{cv[0][1]} à "
                f"{cv[1][0]}–{cv[1][1]}).")
    if dv <= WHICH_MARGIN_S and dc <= WHICH_MARGIN_S and cv != cc:
        # P2-1930 (sonde 633) : instant vidéo et chrono codé tombent chacun sur un changement de score lu, mais pas le même
        # (timeline décalée d'un but à l'autre) : les deux sont dits, sans trancher (avant : message générique).
        return (f"instant vidéo ou chrono codé à vérifier (à cet instant vidéo, le score lu passe de {cv[0][0]}–{cv[0][1]} "
                f"à {cv[1][0]}–{cv[1][1]} ; le chrono codé P{e['periode']} {_mmss(e['chrono'])} est lu au tableau vers "
                f"{_fr(float(placed['second']))} s de vidéo, où il passe de {cc[0][0]}–{cc[0][1]} à {cc[1][0]}–{cc[1][1]}).")
    if dc <= WHICH_MARGIN_S and dv > GOAL_MARGIN_S:
        return (f"instant vidéo du but à vérifier (le chrono codé P{e['periode']} {_mmss(e['chrono'])} est lu au tableau "
                f"vers {_fr(float(placed['second']))} s de vidéo, où le score lu passe de {cc[0][0]}–{cc[0][1]} à "
                f"{cc[1][0]}–{cc[1][1]}).")
    return default


GOAL_MARGIN_S = 20.0    # P2-1385 : délai d'affichage du but au tableau / instant noté à la main : rien n'est jugé à moins de 20 s
GOAL_SPAN_S = 90.0      # lectures du score cherchées jusqu'à 90 s avant / après le but codé
SCORE_CONFIDENCE = 0.65  # seuil de retenue des lectures du score (comme le moteur)


def _score_readings(observations):
    """Lectures du score fiables [(seconde vidéo, (gauche, droite))] triées ; replays / pauses / faible confiance écartés."""
    out = []
    for o in observations or []:
        if not isinstance(o, dict) or o.get('is_replay') or o.get('is_break'):
            continue
        try:
            second, left, right = float(o.get('second')), int(o.get('home_score')), int(o.get('away_score'))
            confidence = float(o.get('ocr_confidence') if o.get('ocr_confidence') is not None else 1.0)
        except (TypeError, ValueError, OverflowError):
            continue
        if not (math.isfinite(second) and math.isfinite(confidence)) or second < 0 or confidence < SCORE_CONFIDENCE:
            continue
        if not (0 <= left <= 40 and 0 <= right <= 40):
            continue
        out.append((second, (left, right)))
    out.sort()
    return out


def _refilmed_windows(observations):
    """P1-1546 : fenêtres des passages filmés deux fois (parties vidéo / liens YouTube qui se recouvrent), d'après les
    lectures marquées par ``analysis_diagnostics.mark_refilmed_observations`` : [(début, fin)] de la 2ᵉ fois filmée,
    qui rejoue les ``fin − début`` dernières secondes de la partie précédente."""
    out = set()
    for row in observations or []:
        if isinstance(row, dict) and row.get('replay_reason') == 'refilmed_overlap':
            w = row.get('refilmed_window')
            try:
                a, b = float(w[0]), float(w[1])
            except (TypeError, ValueError, IndexError, KeyError):
                continue
            if b > a:
                out.add((a, b))
    return sorted(out)


def _unrefilmed(video, observations, cache):
    """P1-1546 : instant vidéo codé PENDANT un passage filmé deux fois (début de la partie suivante, dont les lectures du
    tableau sont ignorées) ramené au même moment de la 1re fois filmée (fin de la partie précédente) : un but codé là est
    bien codé ; sans cela il passait pour absent du codage (« but oublié au codage ») et le but revu pour un but sans
    changement du tableau."""
    if 'refilmed' not in cache:
        cache['refilmed'] = _refilmed_windows(observations)
        # P1-2201 : passage d'un fichier plus ancien que le précédent : décalage mesuré entre les deux fois filmées
        cache['refilmed_shift'] = {(float(r['refilmed_window'][0]), float(r['refilmed_window'][1])): float(r['refilmed_shift'])
                                   for r in observations or [] if isinstance(r, dict) and r.get('refilmed_shift') is not None
                                   and r.get('refilmed_window')}
    for a, b in cache['refilmed']:
        if a <= video < b:
            return round(video - (cache.get('refilmed_shift') or {}).get((a, b), b - a), 3)
    return video


def _coded_at(e, video):
    """P3-1553 : « à X s de vidéo » d'un événement codé, avec l'instant CODÉ (``video_s``) : quand ``_unrefilmed`` l'a
    ramené à la 1re fois filmée, les deux sont dits (avant : seul l'instant ramené, que le codeur ne retrouve pas)."""
    try:
        coded = float(e.get('video_s'))
    except (TypeError, ValueError):
        coded = None
    if coded is None or not math.isfinite(coded) or abs(coded - video) < 0.05:
        return f"à {_fr(round(video, 1))} s de vidéo"
    return (f"à {_fr(round(coded, 1))} s de vidéo (passage filmé deux fois : même moment que "
            f"{_fr(round(video, 1))} s, 1re fois filmée)")


def _event_instant(e, observations, cache):
    """(instant vidéo, situé d'après le chrono ?) d'un événement codé : ``video_s`` s'il existe, sinon (P2-1505 /
    P2-1506) le premier passage du chrono codé au tableau lu (``video_second_at``, règle de la chronologie P2-1479) ;
    (None, False) si rien de sûr. ``cache`` garde les lectures du chrono d'un appel à l'autre."""
    try:
        video = float(e.get('video_s'))
    except (TypeError, ValueError):
        video = None
    if video is not None:
        if not math.isfinite(video):
            return None, False
        return _unrefilmed(video, observations, cache), False
    if e.get('periode') in (None, '') or e.get('chrono') in (None, ''):
        return None, False
    if 'readings' not in cache:
        cache['readings'] = usable_readings(observations)
    at = video_second_at(e.get('periode'), e.get('chrono'), cache['readings'])
    return (float(at['second']), True) if at else (None, False)


def coded_goals_vs_board(events, observations, names=None, placed_goals=False, period_s=None):
    """P2-2541 : voir ``_coded_goals_vs_board`` ; match YouTube en plusieurs liens : instants dits dans la chronologie du match."""
    return _in_match_chronology(_coded_goals_vs_board(events, observations, names, placed_goals, period_s), observations)


def _coded_goals_vs_board(events, observations, names=None, placed_goals=False, period_s=None):
    """P2-1385 : chaque but CODÉ (instant vidéo connu) comparé au score lu au tableau autour de cet instant.

    Le contrôle P1-64 ne regardait que la période / le chrono codés : un but codé à un instant où le tableau n'a pas
    bougé (but en trop, mauvais instant vidéo, autre fichier) passait sans un mot dès que le total concordait. Signalé
    (jamais corrigé ni retiré) seulement quand le score est lu IDENTIQUE au moins deux fois de suite de 20 à 90 s AVANT
    le but codé, au moins deux fois de suite de 20 à 90 s APRÈS, et à chaque lecture fiable entre les deux : le tableau
    n'a donc changé à aucun moment autour du but. Lectures absentes, peu sûres ou différentes : rien n'est affirmé.

    P2-1494 : but codé dans les 90 premières / dernières secondes lues (vidéo commencée ou arrêtée peu avant / après le
    but) : une seule lecture fiable de 20 à 90 s après (avant) suffit quand c'est la DERNIÈRE (PREMIÈRE) lecture fiable de
    la vidéo, l'autre côté restant lu au moins deux fois de suite.

    P2-1506 : ``placed_goals`` : buts codés SANS instant vidéo (période + chrono) aussi contrôlés, situés au premier
    passage de leur chrono au tableau lu (pages : fichier de stats ou capture d'un lien sans ``video_s``)."""
    names = names or {'A': 'Équipe A', 'B': 'Équipe B'}
    readings = _score_readings(observations)
    if not readings:
        return []
    times = [r[0] for r in readings]
    checked, bad, cache = 0, [], {}
    for e in events or []:
        if e.get('type') != 'tir' or e.get('issue') != 'but' or e.get('situation') == 'tirs_au_but':
            continue
        video, placed = _event_instant(e, observations, cache)  # P2-1506 : buts sans instant vidéo situés au chrono lu
        if video is None or (placed and not placed_goals):
            continue
        before = readings[bisect_left(times, video - GOAL_SPAN_S):bisect_right(times, video - GOAL_MARGIN_S)][-2:]
        after = readings[bisect_left(times, video + GOAL_MARGIN_S):bisect_right(times, video + GOAL_SPAN_S)][:2]
        edge_after = len(after) == 1 and after[-1][0] == times[-1]  # P2-1494 : fin de la vidéo
        edge_before = len(before) == 1 and before[0][0] == times[0]  # P2-1494 : début de la vidéo
        if not ((len(before) >= 2 or (edge_before and len(after) >= 2))
                and (len(after) >= 2 or (edge_after and len(before) >= 2))):
            continue
        checked += 1
        span = readings[bisect_left(times, before[0][0]):bisect_right(times, after[-1][0])]
        if len({score for _s, score in span}) == 1:
            bad.append((e, video, span[0][1], before[0][0], after[-1][0], placed))
    if not bad:
        return []
    timed_bad = [b for b in bad if not b[5]]
    timed_checked = checked - (len(bad) - len(timed_bad))
    # « vidéo du codage décalée » : seulement des buts AVEC instant vidéo (un but situé au chrono lu ne peut pas l'être)
    if timed_bad and len(timed_bad) == len(bad) and checked >= 3 and len(bad) >= 0.6 * checked:
        return [f"{len(bad)} des {checked} buts codés contrôlés tombent à un instant vidéo où le tableau lu ne change pas "
                "(même score lu de 20 à 90 s avant et après) — vidéo du codage décalée ou autre fichier vidéo : "
                "synchronisation à vérifier."]
    out = []
    for e, video, (left, right), start, end, placed in bad[:MAX_CHECK_MESSAGES]:
        who = names.get(e.get('equipe'), e.get('equipe', ''))
        when = f"P{e['periode']} {_mmss(e['chrono'])}" if e.get('periode') not in (None, '') and e.get('chrono') not in (None, '') else ''
        if placed:  # P2-1506
            out.append(f"{who} but codé {when} (≈ {_fr(round(video, 1))} s de vidéo d'après le chrono lu au tableau) ; le "
                       f"tableau lu affiche {left}–{right} sans changement de {_fr(round(start, 1))} s à "
                       f"{_fr(round(end, 1))} s — but, période ou chrono codés à vérifier.")
            continue
        before_change = _uncoded_change_before(events, observations, readings, (left, right), start)
        if before_change is not None:
            # P3-2051 (sonde 645 : partie 1 du lien capturée jusqu'à 0:50, score lu 1–0 → 1–1 avant la partie 2 ; but de
            # Lille codé P2 0:50, où le tableau ne bouge plus) : le changement lu juste avant, sans but codé près de lui, est
            # nommé ; le total codé est celui du tableau. Rien n'est déplacé.
            s0, s1, sc0 = before_change
            jump = video_jump_between(observations, s0, s1, period_s=period_s)
            if jump and _said_by_board_check(events, observations, e, s0, s1, placed_goals):
                continue  # P3-2135 : même but, même changement lu : déjà dit par le contrôle P2-2041 (board_goals_messages)
            if jump:
                # P3-2131 (sonde 653 : même cas, périodes de 7:00 réglées) : ce changement lu enjambe un morceau absent de
                # la vidéo (fin de la capture de la partie 1 → partie 2) — dit comme P2-2041, rien n'est déplacé.
                name, after_name = _jump_name(observations, s0, s1)  # P2-2530
                out.append(f"{who} but codé {when + ' ' if when else ''}{_coded_at(e, video)} ; le tableau lu affiche "
                           f"{left}–{right} sans changement de {_fr(round(start, 1))} s à {_fr(round(end, 1))} s, et il "
                           f"est passé de {sc0[0]}–{sc0[1]} à {left}–{right} juste avant, entre {_fr(round(s0, 1))} s et "
                           f"{_fr(round(s1, 1))} {_span_unit(observations)}, {name} ({jump}), sans but codé à moins de "
                           "20 s, alors que le total codé est celui du tableau : sans doute ce but, marqué pendant ce "
                           f"morceau absent de la vidéo, où il ne se voit pas, et codé après {after_name} — chrono et instant "
                           "vidéo codés à vérifier.")
                continue
            out.append(f"{who} but codé {when + ' ' if when else ''}{_coded_at(e, video)} ; le tableau lu affiche "
                       f"{left}–{right} sans changement de {_fr(round(start, 1))} s à {_fr(round(end, 1))} s, et il est "
                       f"passé de {sc0[0]}–{sc0[1]} à {left}–{right} juste avant, entre {_fr(round(s0, 1))} s et "
                       f"{_fr(round(s1, 1))} s de vidéo, sans but codé à moins de 20 s, alors que le total codé est celui "
                       "du tableau : sans doute ce but, marqué plus tôt — instant vidéo et chrono codés à vérifier.")
            continue
        out.append(f"{who} but codé {when + ' ' if when else ''}{_coded_at(e, video)} ; le tableau lu "
                   f"affiche {left}–{right} sans changement de {_fr(round(start, 1))} s à {_fr(round(end, 1))} s — but, "
                   "instant vidéo ou fichier vidéo à vérifier.")
    if len(bad) > MAX_CHECK_MESSAGES:
        out.append(f"{len(bad) - MAX_CHECK_MESSAGES} autre(s) but(s) codé(s) sans changement du tableau — à vérifier.")
    return out


def _said_by_board_check(events, observations, goal, s0, s1, placed_goals):
    """P3-2135 (sonde 653 : lien en 2 parties, partie 2 déjà à 1–1, but de Lille codé P2 0:50) : le changement lu (s0 → s1)
    est signalé par ``board_goals_messages`` comme but lu sans but codé, à un saut de la vidéo, ET y désigne ce même but codé
    après le saut (P2-2041) : les deux contrôles disaient la même chose deux fois."""
    try:
        found = board_goals_without_coded_goal(events, observations, placed_goals)
        late = _stray_goal_after_jump(events, observations, s1)
    except Exception:
        return False
    return (late is not None and late[0] is goal
            and any(abs(a - s0) < 0.5 and abs(b - s1) < 0.5 for a, b, *_rest in found))


def _uncoded_change_before(events, observations, readings, score, start):
    """P3-2051 : (dernière lecture avant, première lecture après, score avant) du changement de score lu (un but) qui mène
    au score ``score`` affiché dès ``start``, quand aucun but codé (instant vidéo codé) n'est à moins de 20 s de ce
    changement et que le nombre de buts codés est le total du dernier score lu ; None sinon."""
    every = _board_goal_changes(readings)
    changes = [ch for ch in every if tuple(ch[3]) == tuple(score) and ch[1] <= start + 0.5]
    if not changes:
        return None
    s0, s1, before, _after = changes[-1]
    others = [ch for ch in every if ch is not changes[-1]]
    goals, near = 0, False
    for g in events or []:
        if g.get('type') != 'tir' or g.get('issue') != 'but' or g.get('situation') == 'tirs_au_but':
            continue
        goals += 1
        try:
            video = float(g.get('video_s'))
        except (TypeError, ValueError):
            continue
        # un but codé près de ce changement mais sur un AUTRE changement lu (but précédent) en est expliqué
        if (math.isfinite(video) and s0 - GOAL_MARGIN_S <= video <= s1 + GOAL_MARGIN_S
                and not any(ch[0] - GOAL_MARGIN_S <= video <= ch[1] + GOAL_MARGIN_S for ch in others)):
            near = True
    if near or goals != sum(readings[-1][1]):
        return None
    return s0, s1, tuple(before)


def board_goals_without_coded_goal(events, observations, placed_goals=False):
    """P2-1386 : buts lus au tableau (le score passe de S à S + 1 but, chaque score lu au moins deux fois de suite) sans
    aucun but codé à moins de 20 s de la fenêtre entre les deux lectures. Contrôlé seulement à l'intérieur de la partie
    de la vidéo couverte par le codage (du premier au dernier événement codé AVEC instant vidéo) : un codage d'une seule
    période ne fait pas signaler les buts des autres. Signalé (jamais ajouté au codage) : but oublié au codage, ou
    instant vidéo du but codé à vérifier. Retourne [(début de fenêtre s, fin s, score avant, score après)]."""
    readings = _score_readings(observations)
    coded, cache, late = [], {}, []
    for e in events or []:
        if e.get('situation') == 'tirs_au_but':
            continue
        video, placed = _event_instant(e, observations, cache)  # P2-1506 : lignes sans instant vidéo situées au chrono lu
        if video is not None and (placed_goals or not placed):
            coded.append((video, e.get('type') == 'tir' and e.get('issue') == 'but'))
        elif video is None:  # P2-1539 : action codée qu'on ne sait pas situer dans la vidéo (après son arrêt, par ex.)
            try:
                late.append((int(e['periode']), -float(e['chrono'])))
            except (KeyError, TypeError, ValueError):
                pass
    goals = [v for v, is_goal in coded if is_goal]
    if not readings or not goals:
        return []
    first, last = min(v for v, _g in coded), max(v for v, _g in coded)
    latest = max(late) if late else None

    def coded_later(second):
        """P2-1539 : une action codée (non située) a lieu au moins 20 s de jeu APRÈS le chrono lu à ``second`` (partie
        Q3 codée jusqu'à Q3 6:30, vidéo arrêtée à Q3 7:00) : ce moment est dans la partie couverte par le codage."""
        if latest is None:
            return False
        if 'readings' not in cache:
            cache['readings'] = usable_readings(observations)
        p1, c1, _r = clock_at(second, cache['readings'])
        return p1 is not None and (latest[0] > p1 or (latest[0] == p1 and -latest[1] < c1 - GOAL_MARGIN_S))

    out = []
    for start, end, before, after in _board_goal_changes(readings):
        if start < first - GOAL_MARGIN_S or (end > last + GOAL_MARGIN_S and not coded_later(end)):
            continue
        if not any(start - GOAL_MARGIN_S <= g <= end + GOAL_MARGIN_S for g in goals):
            out.append((start, end, before, after))
    return out


def board_goal_cut(events, observations, period_s=None, overtime_s=None, placed_goals=True, a_side=None):
    """P2-1509 : premier but lu au tableau (S → S + 1, ``_board_goal_changes``) qui MANQUE au codage à ce moment : aucun
    but codé à moins de 20 s de la fenêtre ET, depuis le premier but lu dans la partie couverte par le codage, moins de
    buts codés (instant vidéo, ou chrono situé au tableau lu, P2-1506) que de buts lus. Le score codé est alors faux à
    partir de là : le déroulé du score (temps en tête, disette, dernière minute) n'est mesuré que jusqu'à la dernière
    lecture avant ce but (comme un but non filmé absent du codage, P2-1474). Un but codé au mauvais chrono (même nombre
    de buts) n'est pas une coupure (le message P2-1386 reste). Renvoie un morceau au format ``filmed_gaps`` (temps
    écoulés, ``tableau`` : fenêtre vidéo et scores) ou None (rien de sûr : lectures sans chrono, changement de période…).

    P2-1512 : avec le côté du bandeau de l'équipe A PROUVÉ par les noms lus (``a_side``, ``coded_team_side``), le compte
    se fait par équipe : un but de Lille lu au tableau, codé pour Granville (même total), est aussi une coupure
    (``tableau['equipe']`` : équipe du but lu ; ``tableau['autre_equipe']`` : un but de l'autre équipe est codé à ce
    moment)."""
    from analytics import events as ev
    readings = _score_readings(observations)
    coded, cache, unplaced, timed_goals = [], {}, [], []
    for e in events or []:
        if e.get('situation') == 'tirs_au_but':
            continue
        video, placed = _event_instant(e, observations, cache)
        is_goal = e.get('type') == 'tir' and e.get('issue') == 'but'
        if video is not None and (placed_goals or not placed):
            coded.append((video, is_goal, e.get('equipe')))
            if is_goal and not placed and e.get('t') is not None:
                timed_goals.append((float(e['t']), e.get('equipe'), video))  # P2-1711 : instant vidéo CODÉ + chrono codé
        elif is_goal and e.get('t') is not None:
            unplaced.append((float(e['t']), e.get('equipe')))  # but codé non situable dans la vidéo (chrono non lu)
    if not readings or not coded:
        return None
    first, last = min(c[0] for c in coded), max(c[0] for c in coded)
    sided = a_side in ('left', 'right')
    goals = sorted(v for v, g, _t in coded if g)
    team_goals = {T: sorted(v for v, g, t in coded if g and t == T) for T in 'AB'}
    # P2-1537 : codage poursuivi au-delà du dernier instant situé (actions codées sans instant vidéo, au chrono non lu :
    # partie Q3 codée jusqu'à Q3 6:30 alors que la vidéo s'arrête à Q3 7:00) : un but lu plus tard dans la vidéo, mais
    # avant la dernière action codée (temps écoulé), est aussi dans la partie couverte par le codage.
    coded_until = max((float(e['t']) for e in events or [] if e.get('t') is not None
                       and e.get('situation') != 'tirs_au_but'), default=None)

    def covered(ch):
        if ch[1] <= last + GOAL_MARGIN_S:
            return True
        if coded_until is None:
            return False
        clocks = cache.get('readings')
        if clocks is None:
            clocks = cache['readings'] = usable_readings(observations)
        p1, c1, _r = clock_at(ch[1], clocks)
        return p1 is not None and ev.elapsed(p1, c1, period_s or ev.PERIOD_S, overtime_s) < coded_until - GOAL_MARGIN_S

    changes = [ch for ch in _board_goal_changes(readings) if first - GOAL_MARGIN_S <= ch[0] and covered(ch)]
    if not changes:
        return None
    origin = changes[0][0] - GOAL_MARGIN_S
    seen = {'A': 0, 'B': 0}
    for n, (start, end, before, after) in enumerate(changes, 1):
        team = None
        if sided:
            team = 'A' if (after[0] > before[0]) == (a_side == 'left') else 'B'
            seen[team] += 1
        pool = team_goals[team] if team else goals
        if any(start - GOAL_MARGIN_S <= g <= end + GOAL_MARGIN_S for g in pool):
            continue
        if sum(1 for g in pool if origin <= g <= end + GOAL_MARGIN_S) >= (seen[team] if team else n):
            continue  # autant de buts codés que de buts lus : but codé ailleurs (chrono à vérifier), pas une coupure
        clocks = cache.get('readings')
        if clocks is None:
            clocks = cache['readings'] = usable_readings(observations)
        p0, c0, _r0 = clock_at(start, clocks)
        p1, c1, _r1 = clock_at(end, clocks)
        if p0 is None or p1 is None:
            return None
        if p0 != p1:
            # P2-2084 (sonde 648) : but lu entre la fin de Qp et le début de Qp+1, tout le jeu entre les deux lectures
            # (reste de Qp + début de Qp+1, durée de la page) tenant dans la vidéo écoulée (Q1 0:00 puis Q2 7:56 3 s plus
            # tard, ou Q2 au chrono plein arrêté) : rien de non filmé, but filmé et absent du codage : score codé faux dès
            # là. Jeu entre les lectures plus long que la vidéo (saut, morceau absent) : rien de sûr (inchangé).
            full = ev.period_length(p1, period_s or ev.PERIOD_S, overtime_s)
            if not (p1 == p0 + 1 and 0 <= c0 + (full - c1) <= (end - start) + TOLERANCE_S):
                return None
        elif c1 > c0:
            return None
        t0 = ev.elapsed(p0, c0, period_s or ev.PERIOD_S, overtime_s)
        t1 = max(ev.elapsed(p1, c1, period_s or ev.PERIOD_S, overtime_s), t0 + 0.5)
        # un but codé non situé au tableau peut être celui-ci : rien d'affirmé. P2-1537 : sauf un but de l'AUTRE équipe
        # quand le côté du bandeau est prouvé (but de Lille codé après la fin de la vidéo, but de Granville lu oublié)
        if any(u <= t1 + 60 and not (team and ut in ('A', 'B') and ut != team) for u, ut in unplaced):
            return None
        # P2-1711 : un but codé (de cette équipe si le côté est prouvé) AU CHRONO de ce passage au tableau (± 10 s), mais à
        # un instant vidéo éloigné (timeline d'un autre fichier, capture commencée plus loin dans le lien) : le but n'est
        # pas absent du codage, c'est son instant vidéo qui est à vérifier : pas de « score codé faux ».
        # Seulement un but codé qu'aucun passage au tableau n'explique déjà à son instant vidéo (sinon il est celui-là).
        all_changes = cache.get('changes')
        if all_changes is None:
            all_changes = cache['changes'] = _board_goal_changes(readings)
        if any(t0 - CHECK_TOLERANCE_S <= ct <= t1 + CHECK_TOLERANCE_S and not (team and tt in ('A', 'B') and tt != team)
               and not any(s0 - GOAL_MARGIN_S <= cv <= s1 + GOAL_MARGIN_S for s0, s1, _b, _a in all_changes)
               for ct, tt, cv in timed_goals):
            return None
        return {'debut': t0, 'fin': t1, 'buts': 1, 'periode': p0, 'chrono_avant': c0, 'chrono_apres': c1,
                'tableau': {'debut_s': start, 'fin_s': end, 'avant': list(before), 'apres': list(after), 'equipe': team,
                            'autre_equipe': bool(team) and any(start - GOAL_MARGIN_S <= g <= end + GOAL_MARGIN_S
                                                               for g in team_goals['B' if team == 'A' else 'A'])}}
    return None


def board_goal_shifts(events, observations, period_s=None, overtime_s=None, a_side=None, video_only=False):
    """P2-1514 : buts codés au MAUVAIS moment (même nombre de buts que le tableau, donc pas de coupure P2-1509) : chaque
    but lu au tableau sans but codé à moins de 20 s, apparié dans l'ordre à un but codé (instant vidéo, ou chrono situé au
    tableau, P2-1506) sans changement du tableau à moins de 20 s, de la même période (et de la même équipe quand le côté
    du bandeau est prouvé, ``a_side``). Seulement quand ces deux listes ont exactement la même longueur (par équipe si
    côté prouvé) et que chaque paire est dans la même période ; sinon rien (aucun appariement deviné). Le déroulé du
    score (temps en tête, disettes, dernière minute) est calculé d'après le chrono CODÉ : il est alors à vérifier.
    P2-1517 : aussi un but codé dont l'INSTANT VIDÉO (codé, pas déduit du chrono) est apparié à un passage au tableau
    mais dont le chrono codé tombe à plus de 20 s de la fenêtre lue (même période).
    P2-1518 : ``video_only=True`` renvoie à la place les buts dont seul l'INSTANT VIDÉO codé est décalé (paire P2-1514 au
    chrono codé juste, cas P2-1516) : même format, plus 'video_code' (instant vidéo codé).
    Renvoie [{'equipe', 'periode', 'chrono_code', 'debut_s', 'fin_s', 'avant', 'apres', 'chrono_avant', 'chrono_apres'}]."""
    readings = _score_readings(observations)
    coded, cache = [], {}
    for e in events or []:
        if e.get('situation') == 'tirs_au_but':
            continue
        video, _placed = _event_instant(e, observations, cache)
        if video is not None:
            coded.append((video, e))
    if not readings or not coded:
        return []
    first, last = min(c[0] for c in coded), max(c[0] for c in coded)
    goals = [(v, e) for v, e in coded if e.get('type') == 'tir' and e.get('issue') == 'but']
    changes = [ch for ch in _board_goal_changes(readings)
               if first - GOAL_MARGIN_S <= ch[0] and ch[1] <= last + GOAL_MARGIN_S]
    if not goals or not changes:
        return []
    sided = a_side in ('left', 'right')

    def team_of(ch):
        return ('A' if (ch[3][0] > ch[2][0]) == (a_side == 'left') else 'B') if sided else None

    # appariement un à un (le plus proche d'abord, à 20 s au plus, même équipe si côté prouvé) : un but codé proche de
    # DEUX passages au tableau n'en explique qu'un
    cands = []
    for i, ch in enumerate(changes):
        for j, (v, e) in enumerate(goals):
            gap = 0.0 if ch[0] <= v <= ch[1] else min(abs(v - ch[0]), abs(v - ch[1]))
            if gap <= GOAL_MARGIN_S and (not sided or team_of(ch) == e.get('equipe')):
                cands.append((gap, i, j))
    used_c, used_g, matched = set(), set(), []
    for _gap, i, j in sorted(cands):
        if i not in used_c and j not in used_g:
            used_c.add(i)
            used_g.add(j)
            matched.append((i, j))
    clocks = cache.get('readings')
    if clocks is None:
        clocks = cache['readings'] = usable_readings(observations)

    def shift(change, e):
        """Paire (passage au tableau, but codé) : décalage du chrono codé, None s'il est juste (± 20 s), False si la
        paire n'est pas comparable (période différente ou non lue, chrono codé absent)."""
        start, end, before, after = change
        p0, c0, _r0 = clock_at(start, clocks)
        p1, c1, _r1 = clock_at(end, clocks)
        try:
            same = p0 is not None and p0 == p1 and c1 <= c0 and int(e.get('periode')) == int(p0)
            coded_clock = float(e.get('chrono'))
        except (TypeError, ValueError):
            return False
        if not same:
            return False
        if c1 - GOAL_MARGIN_S <= coded_clock <= c0 + GOAL_MARGIN_S:
            return None  # chrono codé juste (seul l'instant vidéo est décalé, P2-1385) : le déroulé n'est pas faux
        return {'equipe': e.get('equipe'), 'periode': p0, 'chrono_code': e.get('chrono'), 'debut_s': start,
                'fin_s': end, 'avant': list(before), 'apres': list(after), 'chrono_avant': c0, 'chrono_apres': c1}
    shift.clocks = clocks

    # P2-1517 : but codé avec un instant vidéo JUSTE (apparié au passage au tableau) mais un chrono codé faux : le
    # déroulé, calculé au chrono codé, est faux de même (timeline vidéo à bouton chrono mal saisi)
    out = []
    for i, j in matched:
        _v, e = goals[j]
        if e.get('video_s') in (None, ''):
            continue  # situé d'après son propre chrono : apparié parce que le chrono est juste
        got = shift(changes[i], e)
        if got:
            out.append(got)
    moved = []
    lonely = _lonely_shifts(changes, goals, used_c, used_g, sided, team_of, shift, moved)
    if video_only:
        return moved if lonely is not None else []
    out += lonely or []
    return sorted(out, key=lambda g: g['debut_s'])


def _lonely_shifts(changes, goals, used_c, used_g, sided, team_of, shift, moved=None):
    """P2-1514 : buts lus sans but codé proche, appariés dans l'ordre aux buts codés sans passage proche (listes de même
    longueur, par équipe si côté prouvé, même période) ; None si aucun appariement sûr."""
    lonely_board = [ch for i, ch in enumerate(changes) if i not in used_c]
    lonely_goals = [x for j, x in enumerate(goals) if j not in used_g]
    if not lonely_board or len(lonely_board) != len(lonely_goals):
        return None
    if sided and any(ch[0] - GOAL_MARGIN_S <= v <= ch[1] + GOAL_MARGIN_S and team_of(ch) != e.get('equipe')
                     for v, e in lonely_goals for ch in lonely_board):
        return None  # but codé au moment d'un but (non apparié) de l'AUTRE équipe : équipe à vérifier, pas un chrono décalé

    if sided:
        pairs = []
        for T in 'AB':
            b = [ch for ch in lonely_board if team_of(ch) == T]
            g = [x for x in lonely_goals if x[1].get('equipe') == T]
            if len(b) != len(g):
                return None
            pairs += list(zip(b, g))
    else:
        pairs = list(zip(lonely_board, lonely_goals))
    out = []
    for change, (_v, e) in sorted(pairs, key=lambda p: p[0][0]):
        got = shift(change, e)
        if got is False:
            return None
        if got:
            out.append(got)
        elif moved is not None and e.get('video_s') not in (None, ''):
            # P2-1518 : chrono codé juste, instant vidéo codé loin du passage au tableau
            start, end, before, after = change
            p0, c0, _r0 = clock_at(start, shift.clocks)
            p1, c1, _r1 = clock_at(end, shift.clocks)
            moved.append({'equipe': e.get('equipe'), 'periode': p0, 'chrono_code': e.get('chrono'),
                          'video_code': float(e.get('video_s')), 'debut_s': start, 'fin_s': end, 'avant': list(before),
                          'apres': list(after), 'chrono_avant': c0, 'chrono_apres': c1})
    return out


def _board_goal_changes(readings):
    """Passages d'un score à ce score + 1 but : [(dernière lecture avant s, première lecture après s, avant, après)].
    Chaque score doit être lu au moins deux fois de suite ; score qui redescend ou saute de plusieurs buts (lecture
    douteuse, partie absente) : ignoré, rien n'est dit.

    P2-1495 (comme P2-1494) : au BORD de la vidéo (vidéo commencée juste avant ou arrêtée juste après un but), le
    PREMIER (DERNIER) score lu peut ne l'être qu'une fois : il est gardé quand c'est la première (dernière) lecture fiable
    de la vidéo et que le score voisin est lu au moins deux fois de suite. Une seule lecture des deux côtés : rien."""
    runs = []
    for second, score in readings:
        if runs and runs[-1][2] == score:
            runs[-1][1], runs[-1][3] = second, runs[-1][3] + 1
        else:
            runs.append([second, second, score, 1])
    keep = [r[3] >= 2 for r in runs]
    if len(runs) >= 2:
        keep[0] = keep[0] or runs[1][3] >= 2
        keep[-1] = keep[-1] or runs[-2][3] >= 2
    runs = [r for r, k in zip(runs, keep) if k]
    out = []
    for prev, nxt in zip(runs, runs[1:]):
        (a, b), (c, d) = prev[2], nxt[2]
        if c >= a and d >= b and (c - a) + (d - b) == 1:
            out.append((prev[1], nxt[0], prev[2], nxt[2]))
    return out


def board_change_at_video(video_s, observations, margin_s=6.0):
    """P2-2272 : changement de score (+1 but) lu au tableau AUTOUR de l'instant vidéo ``video_s`` (fenêtre
    [dernière lecture avant, première lecture après] élargie de ``margin_s``) → ``(début s, fin s, avant, après)``, sinon
    None. Sert à dire qu'un but codé dont le chrono tombe dans un morceau absent de la vidéo se voit pourtant à son instant
    vidéo codé (c'est alors le chrono codé qui est à vérifier). Rien n'est corrigé."""
    try:
        v = float(video_s)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(v):
        return None
    clocks = usable_readings(observations)
    for start, end, before, after in _board_goal_changes(_score_readings(observations)):
        if not start - margin_s <= v <= end + margin_s:
            continue
        # changement filmé seulement : même période lue de part et d'autre, chrono qui ne descend pas plus vite que la
        # vidéo (sinon le but est tombé dans un saut de la vidéo, où il ne se voit pas : P2-1527 reste dit)
        prev = [r for r in clocks if r[0] <= start + 0.05]
        nxt = [r for r in clocks if r[0] >= end - 0.05]
        if prev and nxt and prev[-1][1] == nxt[0][1] and _possible(prev[-1], nxt[0]):
            return (start, end, before, after)
    return None


def _chrono_on_own_team_change(e, near_change, changes, a_side, observations, cache):
    """P2-1930 : vrai quand la période / le chrono codés de ``e`` sont lus au tableau (``video_second_at``) à moins de
    ``WHICH_MARGIN_S`` d'UN SEUL changement de score, autre que ``near_change``, qui est un but de l'équipe codée."""
    if e.get('periode') in (None, '') or e.get('chrono') in (None, ''):
        return False
    if 'readings' not in cache:
        cache['readings'] = usable_readings(observations)
    at = video_second_at(e.get('periode'), e.get('chrono'), cache['readings'])
    if not at:
        return False
    lo, hi = float(at['low']), float(at['high'])
    hits = [c for c in changes if c[0] - WHICH_MARGIN_S <= hi and lo <= c[1] + WHICH_MARGIN_S]
    if len(hits) != 1 or hits[0] == near_change:
        return False
    start, end, before, after = hits[0]
    side = 'left' if after[0] > before[0] else 'right'
    return ('A' if side == a_side else 'B') == e.get('equipe')


def coded_goal_team_mismatch(events, observations, a_side, names=None):
    """P2-2541 : voir ``_coded_goal_team_mismatch`` ; match YouTube en plusieurs liens : instants dits dans la chronologie du match."""
    return _in_match_chronology(_coded_goal_team_mismatch(events, observations, a_side, names), observations)


def _coded_goal_team_mismatch(events, observations, a_side, names=None):
    """P2-1387 : but codé pour une équipe pendant que le tableau montre, au même moment, un but de L'AUTRE équipe.

    Seulement quand le côté du bandeau de l'équipe A est PROUVÉ par les noms lus (``a_side`` « left » / « right »,
    ``analysis_diagnostics.coded_team_side``) ; sinon rien. Le but codé doit tomber à moins de 20 s d'UN SEUL passage
    d'un but au tableau (S → S + 1), aucun but codé de l'autre équipe ne doit être proche de ce passage. Signalé,
    jamais corrigé : équipe du but (ou instant vidéo) à vérifier."""
    if a_side not in ('left', 'right'):
        return []
    names = names or {'A': 'Équipe A', 'B': 'Équipe B'}
    changes = _board_goal_changes(_score_readings(observations))
    if not changes:
        return []
    goals, placed, cache = [], set(), {}
    for e in events or []:
        if e.get('type') != 'tir' or e.get('issue') != 'but' or e.get('situation') == 'tirs_au_but' or e.get('equipe') not in ('A', 'B'):
            continue
        # P2-1505 : but codé sans instant vidéo (période + chrono : fichier de stats, capture d'un lien) situé d'après le
        # chrono lu au tableau (même règle que la chronologie, P2-1479) ; avant, jamais contrôlé.
        video, is_placed = _event_instant(e, observations, cache)
        if video is None:
            continue
        if is_placed:
            placed.add(id(e))
        goals.append((video, e))
    out = []
    for video, e in goals:
        near = [ch for ch in changes if ch[0] - GOAL_MARGIN_S <= video <= ch[1] + GOAL_MARGIN_S]
        if len(near) != 1:
            continue
        start, end, before, after = near[0]
        board_side = 'left' if after[0] > before[0] else 'right'
        board_team = 'A' if board_side == a_side else 'B'
        if board_team == e['equipe']:
            continue
        if any(o['equipe'] == board_team and start - GOAL_MARGIN_S <= v <= end + GOAL_MARGIN_S for v, o in goals):
            continue
        if id(e) not in placed and _chrono_on_own_team_change(e, near[0], changes, a_side, observations, cache):
            # P2-1930 (sonde 633 : timeline décalée de 30 s) : le chrono codé tombe sur un but de la BONNE équipe lu à un
            # autre instant : c'est l'instant vidéo qui est décalé (dit par le contrôle du chrono codé), pas l'équipe —
            # avant : « équipe du but à vérifier », faux indice.
            continue
        when = (_coded_at(e, video) if id(e) not in placed else
                f"à P{e['periode']} {clock_label(e['chrono'])} (≈ {_fr(round(video, 1))} s de vidéo d'après le chrono lu au tableau)")
        out.append(f"{names.get(e['equipe'], e['equipe'])} but codé {when} ; au même moment "
                   f"le tableau montre un but de {names.get(board_team, board_team)} ({before[0]}–{before[1]} → "
                   f"{after[0]}–{after[1]} entre {_fr(round(start, 1))} s et {_fr(round(end, 1))} s) — équipe du but à vérifier.")
    if len(out) > MAX_CHECK_MESSAGES:
        out = out[:MAX_CHECK_MESSAGES] + [f"{len(out) - MAX_CHECK_MESSAGES} autre(s) but(s) codé(s) pour l'autre équipe que "
                                          "celle du tableau — à vérifier."]
    return out


def _refilmed_inside(observations, s0, s1):
    """P3-2294 : secondes de vidéo de passage revu (fenêtres ``refilmed_window`` des lectures marquées
    ``refilmed_overlap``, P1-1534) comprises entre ``s0`` et ``s1``."""
    wins = set()
    for o in observations or []:
        if isinstance(o, dict) and o.get('replay_reason') == 'refilmed_overlap' and isinstance(o.get('refilmed_window'), list):
            try:
                wins.add((float(o['refilmed_window'][0]), float(o['refilmed_window'][1])))
            except (TypeError, ValueError, IndexError):
                continue
    return sum(max(0.0, min(b, s1) - max(a, s0)) for a, b in wins)


def video_jump_between(observations, start, end, assumed_period_s=480, tolerance_s=20, period_s=None):
    """P1-1526 : la fenêtre [start, end] (deux lectures successives du tableau) enjambe-t-elle un saut de la vidéo ?
    Texte « P1 0:00 puis P2 5:56 : début de P2 non filmé si les périodes durent plus de 5:59 » ou None. Même période :
    chrono qui perd plus que la vidéo écoulée (+ 20 s), affirmé. Période suivante : fin de Pp non filmée si son chrono
    restant dépasse la vidéo écoulée (affirmé) ; début de Pp+1 non filmé seulement « si les périodes durent plus de … »
    (durée non connue ici), et seulement si cela reste sous ``assumed_period_s``. Sonde du passage 570.
    P2-1528 : ``period_s`` = durée de période RÉGLÉE pour le match (None si seulement supposée) : le début de Pp+1 non
    filmé est alors affirmé (« début de P2 non filmé : environ 61 s de jeu, périodes de 7:00 »), plus « si … »."""
    readings = usable_readings(observations)
    before = [r for r in readings if r[0] <= start + 0.05]
    after = [r for r in readings if r[0] >= end - 0.05]
    if not before or not after:
        return None
    (s0, p0, c0), (s1, p1, c1) = before[-1], after[0]
    # P3-2294 (sonde 669, ``sonde_deux_fichiers.py --doublon video-reenc-avant``) : la vidéo du passage revu (fichier qui
    # remontre un passage déjà filmé, lectures ``refilmed_overlap``) ne contient aucun jeu nouveau : elle ne compte pas
    # comme vidéo où le jeu manquant aurait pu passer (avant : « P1 0:00 puis P2 5:57 en 93,1 s de vidéo : début de P2 non
    # filmé si les périodes durent plus de 7:30 », 90 s de Q1 revue comptées comme du jeu de P2).
    replay = _refilmed_inside(observations, s0, s1)
    span = max(0.0, s1 - s0 - replay)
    at = f"P{p0} {clock_label(c0)} puis P{p1} {clock_label(c1)}"
    vid = f"{_fr(round(span, 1))} s de vidéo" + (f" nouvelle (hors {_fr(round(replay, 1))} s de passage revu, filmé deux "
                                                 "fois)" if replay else "")
    if p1 == p0:
        missing = c0 - c1 - span
        return (f"{at} en {vid} : environ {int(round(missing))} s de jeu non filmées"
                if missing > tolerance_s else None)
    if p1 != p0 + 1:
        return None
    end_missing = c0 > tolerance_s + span
    floor = c1 + span
    if period_s and not end_missing and c0 > tolerance_s and period_s - c1 > tolerance_s:
        # P3-2132 (sonde 653 : partie 1 du lien capturée jusqu'à P1 0:40, partie 2 lue dès P2 1:30, 40,2 s plus loin) :
        # « début de P2 non filmé (environ 290 s) » comptait les 40 s de vidéo comme du jeu de P2 et taisait la fin de P1 ;
        # les deux bouts manquent, ensemble au moins 0:40 + 5:30 − 40,2 s (comme le déroulé : « dont au moins 5:30 »).
        missing = c0 + period_s - floor
        if missing > tolerance_s:
            return (f"{at} en {vid} : fin de P{p0} et début de P{p1} non filmés (au moins "
                    f"{int(round(missing))} s de jeu, périodes de {clock_label(period_s)})")
        return None
    if period_s and not end_missing:  # P2-1528 : durée réglée : le début manquant de Pp+1 est sûr (ou absent)
        missing = period_s - floor
        if missing <= tolerance_s:
            return None
        return (f"{at} en {vid} : début de P{p1} non filmé (environ {int(round(missing))} s "
                f"de jeu, périodes de {clock_label(period_s)})")
    if period_s and end_missing:
        missing = period_s - floor
        return (f"{at} en {vid} : fin de P{p0} non filmée"
                + (f" (et début de P{p1}, périodes de {clock_label(period_s)})" if missing > tolerance_s else ""))
    start_maybe = floor + tolerance_s < assumed_period_s
    from analytics.cli import SHORTEST_PERIOD_S
    # P3-2042 : chrono lu après le saut sous la plus courte période possible (3:00) : début de Pp+1 forcément absent
    # (comme ``autonomous_engine._across_period_jump_note``, P3-2031) ; plus de « si les périodes durent plus de 1:30 ».
    start_sure = floor + tolerance_s <= SHORTEST_PERIOD_S
    if end_missing:
        return (f"{at} en {vid} : fin de P{p0} non filmée"
                + (f" (et début de P{p1} : une période dure au moins {clock_label(SHORTEST_PERIOD_S)})" if start_sure else
                   f" (et début de P{p1} si les périodes durent plus de {clock_label(floor)})" if start_maybe else ""))
    if start_sure:
        return (f"{at} en {vid} : début de P{p1} non filmé (une période dure au moins "
                f"{clock_label(SHORTEST_PERIOD_S)})")
    if c0 > tolerance_s:
        # P3-2150 (lacune 653 (2) : fin de Pp lue à 0:40, couvrable par la vidéo du saut, durée non réglée) : « début de
        # Pp+1 non filmé si les périodes durent plus de 2:10 » comptait toute la vidéo du saut comme du jeu de Pp+1 et
        # taisait le cas où la fin de Pp occupe cette vidéo : un morceau (fin de Pp ou début de Pp+1) manque dès que les
        # périodes durent plus que le chrono lu après le saut + la vidéo du saut − la fin de Pp.
        floor_any = max(c1, floor - c0)
        if floor_any + tolerance_s <= SHORTEST_PERIOD_S:
            return (f"{at} en {vid} : fin de P{p0} ou début de P{p1} non filmés (une période "
                    f"dure au moins {clock_label(SHORTEST_PERIOD_S)})")
        if floor_any + tolerance_s < assumed_period_s:
            return (f"{at} en {vid} : fin de P{p0} ou début de P{p1} non filmés si les périodes "
                    f"durent plus de {clock_label(floor_any)}"
                    + (f" (début de P{p1} s'ils durent plus de {clock_label(floor)})" if start_maybe else ""))
        return None
    if start_maybe:
        return (f"{at} en {vid} : début de P{p1} non filmé si les périodes durent plus de "
                f"{clock_label(floor)}")
    return None


def _goal_whose_chrono_is_here(events, observations, start, end):
    """P3-1940 : (but codé, instant vidéo codé) du SEUL but codé avec instant vidéo CODÉ, loin (> 20 s) de tout changement de
    score lu, dont la période / le chrono codés sont lus au tableau (``video_second_at``) à moins de ``WHICH_MARGIN_S`` de la
    fenêtre [start, end] ; None sinon (aucun, plusieurs, ou chrono non lu : rien n'est deviné)."""
    readings = usable_readings(observations)
    changes = _board_goal_changes(_score_readings(observations))
    hits = []
    for g in events or []:
        if g.get('type') != 'tir' or g.get('issue') != 'but' or g.get('situation') == 'tirs_au_but':
            continue
        try:
            video = float(g.get('video_s'))
        except (TypeError, ValueError):
            continue
        if not math.isfinite(video) or any(ch[0] - GOAL_MARGIN_S <= video <= ch[1] + GOAL_MARGIN_S for ch in changes):
            continue
        if g.get('periode') in (None, '') or g.get('chrono') in (None, ''):
            continue
        at = video_second_at(g.get('periode'), g.get('chrono'), readings)
        if at and float(at['low']) <= end + WHICH_MARGIN_S and start - WHICH_MARGIN_S <= float(at['high']):
            hits.append((g, video))
    return hits[0] if len(hits) == 1 else None


def _stray_goal_after_jump(events, observations, jump_end):
    """P2-2041 : (but codé, instant vidéo codé) du SEUL but codé (instant vidéo codé) loin de tout changement de score
    lu, codé APRÈS ``jump_end`` (fin du saut de la vidéo où le tableau a changé), quand le nombre de buts codés est
    exactement le total du dernier score lu ; None sinon (aucun, plusieurs, codé avant, total différent)."""
    readings = _score_readings(observations)
    if not readings:
        return None
    changes = _board_goal_changes(readings)
    goals, strays = 0, []
    for g in events or []:
        if g.get('type') != 'tir' or g.get('issue') != 'but' or g.get('situation') == 'tirs_au_but':
            continue
        goals += 1
        try:
            video = float(g.get('video_s'))
        except (TypeError, ValueError):
            continue
        if math.isfinite(video) and not any(ch[0] - GOAL_MARGIN_S <= video <= ch[1] + GOAL_MARGIN_S for ch in changes):
            strays.append((g, video))
    if goals != sum(readings[-1][1]) or len(strays) != 1 or strays[0][1] <= jump_end + GOAL_MARGIN_S:
        return None
    return strays[0]


def board_goals_messages(events, observations, names=None, placed_goals=False, period_s=None, rejected=None):
    """P2-2541 : voir ``_board_goals_messages`` ; match YouTube en plusieurs liens : instants dits dans la chronologie du match."""
    return _in_match_chronology(_board_goals_messages(events, observations, names, placed_goals, period_s, rejected),
                                observations)


def _rejected_goal_here(rejected, observations, start, end):
    """P2-2604 (sonde 700 : but de Lille « P2 7:08 » rejeté à l'import, chrono invalide sur des périodes réglées à 7:00) :
    SEUL but rejeté au dernier import (``rejected`` : champs bruts période / chrono / équipe) dont la période et le chrono
    sont lus au tableau (à 5 s près) à moins de 20 s de la fenêtre [start, end] du changement de score ; None sinon."""
    from analytics.events import parse_clock
    readings = usable_readings(observations)
    hits = []
    for r in rejected or []:
        try:
            period, clock = int(str(r.get('periode')).strip().lstrip('PpQq')), parse_clock(r.get('chrono'))
        except (TypeError, ValueError, AttributeError):
            continue
        if clock is None:
            continue
        if any(p == period and abs(c - clock) <= 5 and start - GOAL_MARGIN_S <= sec <= end + GOAL_MARGIN_S
               for sec, p, c in readings):
            hits.append(r)
    return hits[0] if len(hits) == 1 else None


def _board_goals_messages(events, observations, names=None, placed_goals=False, period_s=None, rejected=None):
    """Messages du contrôle P2-1386 (5 au plus, reste compté). ``period_s`` : durée de période réglée (P2-1528)."""
    found = board_goals_without_coded_goal(events, observations, placed_goals)
    # P2-1508 : codage sans aucun instant vidéo (buts situés au chrono lu, P2-1506) : c'est la période / le chrono du but
    # codé qui est à vérifier, pas un « instant vidéo » que personne n'a saisi.
    timed = any(_event_instant(e, observations, {'readings': []})[0] is not None for e in events or [])
    what = "instant vidéo du but codé" if timed or not placed_goals else "période ou chrono du but codé"
    out = []
    names = names or {'A': 'Équipe A', 'B': 'Équipe B'}
    for s, e, (a, b), (c, d) in found[:MAX_CHECK_MESSAGES]:
        own = _goal_whose_chrono_is_here(events, observations, s, e) if timed else None
        if own is not None:
            # P3-1940 (sonde 634 : timeline faite sur un autre fichier, décalée de 30 s) : le chrono codé d'un but codé ailleurs
            # tombe sur ce passage au tableau — l'hypothèse « but oublié au codage » n'est plus la seule, l'instant de ce but
            # codé est nommé (le contrôle du chrono codé le dit aussi) ; rien n'est déplacé.
            g, at = own
            out.append(f"But lu au tableau ({a}–{b} → {c}–{d}) entre {_fr(round(s, 1))} s et {_fr(round(e, 1))} s de vidéo, "
                       f"sans but codé à moins de 20 s ; le chrono codé du but de {names.get(g.get('equipe'), g.get('equipe'))} "
                       f"(P{g.get('periode')} {clock_label(g.get('chrono'))}, codé à {_fr(round(at, 1))} s de vidéo) est lu au "
                       "tableau à ce moment — instant vidéo de ce but codé à vérifier, sinon but oublié au codage.")
            continue
        jump = video_jump_between(observations, s, e, period_s=period_s)
        late = _stray_goal_after_jump(events, observations, e) if jump else None
        if late is not None:
            # P2-2041 (sonde 644 : timeline importée, but de Lille codé P2 0:50 alors que Q2 est lue à 1–1 dès 1:30) : le
            # seul but codé hors de tout changement lu l'est APRÈS ce saut et le total codé est celui du tableau : ce n'est
            # pas un « but oublié au codage », c'est sans doute ce but-ci codé trop tard. Rien n'est déplacé.
            g, at = late
            name, after_name = _jump_name(observations, s, e)  # P2-2530
            out.append(f"But lu au tableau ({a}–{b} → {c}–{d}) entre {_fr(round(s, 1))} s et {_fr(round(e, 1))} "
                       f"{_span_unit(observations)}, {name} ({jump}) : le but a pu être marqué pendant ce morceau absent de la "
                       f"vidéo, où il ne se voit pas ; le but de {names.get(g.get('equipe'), g.get('equipe'))} codé "
                       f"P{g.get('periode')} {clock_label(g.get('chrono'))} ({_fr(round(at, 1))} {_span_unit(observations)}), où le tableau "
                       "ne change pas, est le seul but codé hors d'un changement lu et le total codé est celui du "
                       f"tableau : sans doute ce but, codé après {after_name} — chrono et instant vidéo codés à vérifier.")
            continue
        if jump:  # P1-1526 : but marqué sans doute hors de la vidéo (2ᵉ fichier commencé en cours de période)
            name, _after = _jump_name(observations, s, e)  # P2-2530
            out.append(f"But lu au tableau ({a}–{b} → {c}–{d}) entre {_fr(round(s, 1))} s et {_fr(round(e, 1))} "
                       f"{_span_unit(observations)}, {name} ({jump}) : le but a pu être marqué pendant ce morceau absent de la "
                       "vidéo, où il ne se voit pas (rien à coder depuis la vidéo) ; sinon but oublié au codage, ou "
                       f"{what} à vérifier.")
            continue
        gone = _rejected_goal_here(rejected, observations, s, e)
        if gone is not None:
            # P2-2604 : le but codé de ce moment a été rejeté à l'import (chrono au-delà de la durée réglée…) : pas un but
            # « oublié au codage » ; c'est la ligne rejetée qui est à recoder. Rien n'est compté.
            who = names.get(gone.get('equipe'), gone.get('equipe')) if gone.get('equipe') in ('A', 'B') else None
            why = str(gone.get('error') or '').partition(' : ')[2].strip()[:120]
            out.append(f"But lu au tableau ({a}–{b} → {c}–{d}) entre {_fr(round(s, 1))} s et {_fr(round(e, 1))} s de vidéo, "
                       f"sans but compté à moins de 20 s ; le but {'de ' + who + ' ' if who else ''}codé "
                       f"P{str(gone.get('periode')).strip().lstrip('PpQq')} {gone.get('chrono')}, rejeté au dernier import "
                       f"({why + ' ; ' if why else ''}non compté), est lu au tableau à ce moment : sans doute ce but — "
                       + ("le tableau affiche ce chrono : la durée de période réglée est sans doute trop courte (la corriger, "
                          "puis réimporter le fichier ; recoder le même chrono serait refusé de même)."
                          if 'chrono invalide (période de' in why else "corriger la cause du rejet, ou le recoder."))
            continue
        out.append(f"But lu au tableau ({a}–{b} → {c}–{d}) entre {_fr(round(s, 1))} s et {_fr(round(e, 1))} s de vidéo, "
                   f"sans but codé à moins de 20 s — but oublié au codage, ou {what} à vérifier.")
    if len(found) > MAX_CHECK_MESSAGES:
        out.append(f"{len(found) - MAX_CHECK_MESSAGES} autre(s) but(s) lu(s) au tableau sans but codé proche — à vérifier.")
    return out


PERIOD_END_WINDOW_S = 10  # lecture « en fin de période » : chrono restant ≤ 10 s


def _period_end_scores(observations):
    """P2-1565 : score lu au tableau en fin de chaque période {période: ((gauche, droite), seconde vidéo, chrono)}.

    Lectures fiables (ni replay, ni pause, ni passage filmé deux fois, confiance du score suffisante) de chaque période ;
    retenu seulement quand la DERNIÈRE lecture de la période a un chrono restant ≤ ``PERIOD_END_WINDOW_S`` et que la
    lecture précédente de la même période donne le même score (une lecture isolée ne suffit pas)."""
    rows = {}
    for o in observations or []:
        if not isinstance(o, dict) or o.get('is_replay') or o.get('is_break'):
            continue
        try:
            second, period, clock = float(o.get('second')), int(o.get('period')), int(o.get('clock_seconds'))
            left, right = int(o.get('home_score')), int(o.get('away_score'))
            confidence = float(o.get('ocr_confidence') if o.get('ocr_confidence') is not None else 1.0)
        except (TypeError, ValueError, OverflowError):
            continue
        if not (math.isfinite(second) and math.isfinite(confidence)) or second < 0 or confidence < SCORE_CONFIDENCE:
            continue
        if not (1 <= period <= 8 and 0 <= clock <= 15 * 60 and 0 <= left <= 40 and 0 <= right <= 40):
            continue
        rows.setdefault(period, []).append((second, clock, (left, right)))
    out = {}
    for period, found in rows.items():
        found.sort()
        if len(found) >= 2 and found[-1][1] <= PERIOD_END_WINDOW_S and found[-1][2] == found[-2][2]:
            out[period] = (found[-1][2], found[-1][0], found[-1][1])
    # P3-1569 : fin de période non filmée → score lu au DÉBUT de la période suivante (aucun jeu pendant la pause) :
    # deux premières lectures de la période suivante au même score, la première avec le chrono encore plein
    # (≥ chrono le plus haut lu dans le match − PERIOD_END_WINDOW_S, durée de période d'au moins 5 min lue).
    full = max((c for found in rows.values() for _, c, _ in found), default=0)
    if full >= 5 * 60:
        for period in sorted(rows):
            nxt = rows.get(period + 1)
            if period in out or not nxt or len(nxt) < 2:
                continue
            if nxt[0][1] >= full - PERIOD_END_WINDOW_S and nxt[0][2] == nxt[1][2] and nxt[0][0] > rows[period][-1][0]:
                out[period] = (nxt[0][2], nxt[0][0], nxt[0][1], period + 1)
    return out


def _last_stable_in_period(observations):
    """P2-1692 : dernière lecture fiable de chaque période confirmée par la lecture précédente de la même période (même
    score) : {période: ((gauche, droite), seconde vidéo, chrono)} — mêmes filtres que ``_period_end_scores``."""
    rows = {}
    for o in observations or []:
        if not isinstance(o, dict) or o.get('is_replay') or o.get('is_break'):
            continue
        try:
            second, period, clock = float(o.get('second')), int(o.get('period')), int(o.get('clock_seconds'))
            left, right = int(o.get('home_score')), int(o.get('away_score'))
            confidence = float(o.get('ocr_confidence') if o.get('ocr_confidence') is not None else 1.0)
        except (TypeError, ValueError, OverflowError):
            continue
        if not (math.isfinite(second) and math.isfinite(confidence)) or second < 0 or confidence < SCORE_CONFIDENCE:
            continue
        if not (1 <= period <= 8 and 0 <= clock <= 15 * 60 and 0 <= left <= 40 and 0 <= right <= 40):
            continue
        rows.setdefault(period, []).append((second, clock, (left, right)))
    out = {}
    for period, found in rows.items():
        found.sort()
        for i in range(len(found) - 1, 0, -1):
            if found[i][2] == found[i - 1][2]:
                out[period] = (found[i][2], found[i][0], found[i][1])
                break
    return out


def _first_stable_in_period(observations):
    """P2-1721 : première lecture fiable de chaque période confirmée par la lecture suivante de la même période (même score) :
    {période: ((gauche, droite), seconde vidéo, chrono)} — mêmes filtres que ``_last_stable_in_period``."""
    rows = {}
    for o in observations or []:
        if not isinstance(o, dict) or o.get('is_replay') or o.get('is_break'):
            continue
        try:
            second, period, clock = float(o.get('second')), int(o.get('period')), int(o.get('clock_seconds'))
            left, right = int(o.get('home_score')), int(o.get('away_score'))
            confidence = float(o.get('ocr_confidence') if o.get('ocr_confidence') is not None else 1.0)
        except (TypeError, ValueError, OverflowError):
            continue
        if not (math.isfinite(second) and math.isfinite(confidence)) or second < 0 or confidence < SCORE_CONFIDENCE:
            continue
        if not (1 <= period <= 8 and 0 <= clock <= 15 * 60 and 0 <= left <= 40 and 0 <= right <= 40):
            continue
        rows.setdefault(period, []).append((second, clock, (left, right)))
    out = {}
    for period, found in rows.items():
        found.sort()
        for i in range(len(found) - 1):
            if found[i][2] == found[i + 1][2]:
                out[period] = (found[i][2], found[i][0], found[i][1])
                break
    return out


def _pending_end_txt(pending, end_period, before, after_second):
    """P3-1900 : fin de période non lue parce que la partie du lien qui la contient est capturée trop court (P2-1731) :
    « (fin de période non lue au tableau : pas encore capturée, partie 1 du lien capturée seulement sur 0:28) ». Seulement
    quand le passage pas encore mesuré tombe entre la dernière lecture de la période et la lecture suivante."""
    for item in pending or []:
        try:
            start, stop = float(item['from_s']), float(item['to_s'])
        except (KeyError, TypeError, ValueError):
            continue
        if before is not None and start < float(before) - 1:
            continue
        if not start < float(after_second) or stop > float(after_second) + 1:
            continue
        txt = str(item.get('txt') or '').strip()
        return 'fin de période non lue au tableau : pas encore capturée' + (f', {txt}' if txt else '')
    return 'fin de période non lue au tableau'


def _board_behind_sheets(next_p, k, cum, first, a_side, names, source, halves, end_period, pending=None, stable=None,
                         coded=None):
    """P2-1721 : fin de la période non lue, mais le tableau lu au début de la période SUIVANTE (première lecture stable) compte
    MOINS de buts pour une équipe que les feuilles (ou le tableau d'équipes) cumulées jusqu'à la fin de cette période : un score
    ne redescend pas, l'un des deux est faux (avant : rien, seul le tableau en avance était dit, P2-1692). Côtés inconnus : seul
    le cas sans aucune attribution possible. « À vérifier », rien n'est corrigé."""
    board = first.get(next_p)
    if not board:
        return None
    (left, right), second, clock = board
    if a_side in ('left', 'right'):
        a, b = (left, right) if a_side == 'left' else (right, left)
        behind = [names[T] for T, v in (('A', a), ('B', b)) if v < cum[T]]
        if not behind:
            return None
        read = f"{names['A']} {a}–{b} {names['B']}"
        who = ' et '.join(behind) + (' ont' if len(behind) > 1 else ' a') + ' moins de buts au tableau de score'
    else:
        if (left >= cum['A'] and right >= cum['B']) or (right >= cum['A'] and left >= cum['B']):
            return None
        read = f"{left}–{right} (gauche–droite du bandeau, équipes non lues)"
        who = 'le tableau de score compte moins de buts'
    if source == 'tableau':
        doc = ("le tableau d'équipes " + ((('de la 1re mi-temps' if k == 1 else 'des deux mi-temps') if halves
                                           else ('de P1' if k == 1 else f'cumulé de P1 à P{k}'))))
        tail = "tableau d'équipes ou lecture du tableau de score à vérifier"
        where = "que dans le tableau d'équipes"
    else:
        doc = (('la feuille de MT1' if k == 1 else 'les feuilles de MT1 + MT2') if halves
               else ('la feuille de P1' if k == 1 else f'les feuilles de P1 à P{k}'))
        tail = 'feuille ou lecture du tableau à vérifier'
        where = 'que sur les feuilles'
    last = (stable or {}).get(end_period)
    head = _pending_end_txt(pending, end_period, last[1] if last else None, second)
    # P3-2781 (sonde 718) : le tableau lu ensuite borne les buts marqués jusqu'à la fin de la période (un score ne redescend
    # pas) ; quand le codage (périodes 1…fin toutes codées) compte déjà autant, pour chaque équipe en retard, que ce tableau,
    # le codage est complet pour elle et la feuille (ou le tableau d'équipes) est plutôt en cause, comme le dit la ligne de
    # la période quand la fin est lue (P3-2705). Côtés non prouvés : inchangé.
    by_coding = ''
    if a_side in ('left', 'right') and coded:
        upto = _coded_cum_upto(coded, end_period)
        behind_t = [T for T, v in (('A', a), ('B', b)) if v < cum[T]]
        if upto and behind_t and all(upto[0 if T == 'A' else 1] == (a if T == 'A' else b) for T in behind_t):
            checked = "le tableau d'équipes" if source == 'tableau' else 'la feuille'
            counts = ' et '.join(f"{names[T]} {upto[0 if T == 'A' else 1]} but{'s' if upto[0 if T == 'A' else 1] > 1 else ''}"
                                 for T in behind_t)
            by_coding = (f" ; le codage compte déjà {counts} jusqu'à P{end_period}, autant que ce tableau lu ensuite : "
                         f"{checked} est plutôt à vérifier")
    return (f"P{end_period} ({head}) : tableau lu ensuite en P{next_p} {_mmss(clock)} "
            f"({_fr(round(second, 1))} s de vidéo) {read}, alors que {doc} compte{'nt' if doc.startswith('les ') else ''} "
            f"{names['A']} {cum['A']} – {cum['B']} {names['B']} jusqu'à la fin de P{end_period} : {who} pendant P{next_p} "
            f"{where} à la fin de P{end_period} — {tail} (un score ne redescend pas{by_coding} ; rien n'est corrigé).")


def _board_ahead_of_sheets(period, k, cum, stable, a_side, names, source, halves, end_period=None, coded=None):
    """P2-1692 : fin de période non lue, mais le tableau lu PENDANT la période compte déjà plus de buts pour une équipe que
    les feuilles (ou le tableau d'équipes) cumulées jusqu'à la FIN de cette période : un score ne redescend pas, l'un des
    deux est faux. Dit « à vérifier », rien n'est corrigé ; un tableau qui compte moins (buts marqués plus tard) : rien."""
    board = stable.get(period)
    if not board:
        return None
    end_period = end_period or period
    (left, right), second, clock = board
    if a_side in ('left', 'right'):
        a, b = (left, right) if a_side == 'left' else (right, left)
        ahead = [names[T] for T, v in (('A', a), ('B', b)) if v > cum[T]]
        if not ahead:
            return None
        read = f"{names['A']} {a}–{b} {names['B']}"
        who = (' et '.join(ahead) + (' ont' if len(ahead) > 1 else ' a') + ' déjà plus de buts au tableau de score')
    else:
        if (left <= cum['A'] and right <= cum['B']) or (right <= cum['A'] and left <= cum['B']):
            return None
        read = f"{left}–{right} (gauche–droite du bandeau, équipes non lues)"
        who = 'le tableau de score compte déjà plus de buts'
    if source == 'tableau':
        doc = ("le tableau d'équipes " + ((('de la 1re mi-temps' if k == 1 else 'des deux mi-temps') if halves
                                           else ('de P1' if k == 1 else f'cumulé de P1 à P{k}'))))
        tail = "tableau d'équipes ou lecture du tableau de score à vérifier"
        where = "que dans le tableau d'équipes"
    else:
        doc = (('la feuille de MT1' if k == 1 else 'les feuilles de MT1 + MT2') if halves
               else ('la feuille de P1' if k == 1 else f'les feuilles de P1 à P{k}'))
        tail = 'feuille ou lecture du tableau à vérifier'
        where = 'que sur les feuilles'
    # P3-1931 (lacune 632) : mi-temps : « P3 (fin de P4 non lue au tableau) » ne disait pas que P4 termine la 2e mi-temps
    # (feuille ou tableau de MT2) → « P3 (fin de MT2, P4, non lue au tableau) », « jusqu'à la fin de MT2 (P4) ».
    if end_period == period:
        head, until = 'fin de période non lue au tableau', f'P{end_period}'
    elif halves:
        head, until = f'fin de MT{k}, P{end_period}, non lue au tableau', f'MT{k} (P{end_period})'
    else:
        head, until = f'fin de P{end_period} non lue au tableau', f'P{end_period}'
    # P3-2790 (sonde 719) : le tableau lu pendant la période compte déjà plus de buts qu'un fichier jusqu'à la fin de la
    # période ; quand les buts codés avant la fin de cette période (périodes non codées comptées pour rien : minimum) en
    # comptent au moins autant pour chaque équipe en avance, deux sources disent plus de buts que le fichier : celui-ci est
    # plutôt à vérifier (comme P3-2781 pour un tableau en retard). Côtés non prouvés : inchangé.
    by_coding = ''
    if a_side in ('left', 'right') and coded:
        low = _coded_cum_at_least(coded, end_period)
        ahead_t = [T for T, v in (('A', a), ('B', b)) if v > cum[T]]
        if low and ahead_t and all(low[0 if T == 'A' else 1] >= (a if T == 'A' else b) for T in ahead_t):
            checked = "le tableau d'équipes" if source == 'tableau' else 'la feuille'
            counts = ' et '.join(f"{names[T]} {low[0 if T == 'A' else 1]} but{'s' if low[0 if T == 'A' else 1] > 1 else ''}"
                                 for T in ahead_t)
            by_coding = (f" ; le codage compte aussi {counts} avant la fin de {until}, au moins autant que ce tableau lu : "
                         f"{checked} est plutôt à vérifier")
    return (f"P{period} ({head}) : tableau lu en P{period} {_mmss(clock)} "
            f"({_fr(round(second, 1))} s de vidéo) {read}, alors que {doc} compte{'nt' if doc.startswith('les ') else ''} "
            f"{names['A']} {cum['A']} – {cum['B']} {names['B']} jusqu'à la fin de {until} : {who} {where} — {tail} "
            f"(un score ne redescend pas{by_coding} ; rien n'est corrigé).")


def _coded_cum_at_least(coded, end_period):
    """P3-2790 : buts codés (A, B) de P1 à ``end_period`` ; une période non codée compte pour rien (minimum des buts marqués
    d'après le codage). None si aucune de ces périodes n'est codée ou valeur illisible."""
    if not coded:
        return None
    total, seen = [0, 0], False
    for p in range(1, int(end_period) + 1):
        v = coded.get(p)
        if not isinstance(v, dict):
            continue
        try:
            total = [total[0] + int(v['A']), total[1] + int(v['B'])]
        except (KeyError, TypeError, ValueError):
            return None
        seen = True
    return tuple(total) if seen else None


def _other_cum_agrees(other, keys, k, read):
    """P2-2691 : cumul des buts de l'autre fichier de la 1re période jusqu'à ``k`` (inclus) quand il égale ``read`` (A, B) ;
    None sinon (valeur absente : jamais prise pour zéro)."""
    if not other or not read:
        return None
    total = [0, 0]
    for key in keys:
        if key > k:
            break
        try:
            v = other.get(key) or {}
            total = [total[0] + int(v['A']), total[1] + int(v['B'])]
        except (KeyError, TypeError, ValueError, AttributeError):
            return None
    return tuple(total) if tuple(total) == tuple(read) else None


def _coded_cum_upto(coded, end_period):
    """P3-2781 : buts codés (A, B) cumulés de P1 à ``end_period``, toutes ces périodes codées ; None sinon."""
    if not coded:
        return None
    total = [0, 0]
    for p in range(1, int(end_period) + 1):
        v = coded.get(p)
        if not isinstance(v, dict):
            return None
        try:
            total = [total[0] + int(v['A']), total[1] + int(v['B'])]
        except (KeyError, TypeError, ValueError):
            return None
    return tuple(total)


def _coded_cum_agrees(coded, end_period, read):
    """P3-2780 : buts codés cumulés de P1 à ``end_period`` quand toutes ces périodes sont codées et que le cumul égale ``read``
    (A, B) ; None sinon."""
    if not coded or not read:
        return None
    total = [0, 0]
    for p in range(1, int(end_period) + 1):
        v = coded.get(p)
        if not isinstance(v, dict):
            return None
        try:
            total = [total[0] + int(v['A']), total[1] + int(v['B'])]
        except (KeyError, TypeError, ValueError):
            return None
    return tuple(total) if tuple(total) == tuple(read) else None


def period_sheets_vs_board(period_goals, observations, a_side=None, names=None, halves=False, source='feuille',
                           pending=None, other=None, coded=None):
    """P2-1565 : feuilles par joueuse de période (ou de mi-temps) additionnées comparées au score lu au tableau EN FIN de
    période. Score des feuilles cumulé depuis P1 (toutes les feuilles précédentes doivent avoir leurs buts) ; comparé
    seulement quand le tableau a été lu de façon stable en fin de cette période (``_period_end_scores``). Côtés du bandeau
    connus par les noms lus (``a_side``) : score par équipe ; sinon les deux nombres sans ordre (gauche–droite dits).
    Signal « feuille ou lecture à vérifier », rien n'est corrigé. Un écart égal à celui de la fin de période précédente
    n'est pas répété (« même écart … »).

    P2-1566 : ``source`` = « tableau » pour le score par période (ou par mi-temps) d'un tableau de totaux par équipe importé.
    P3-1900 : ``pending`` = passages pas encore capturés des parties du lien capturées trop court (``from_s``, ``to_s``,
    ``txt``) : une fin de période non lue qui y tombe est dite « pas encore capturée ».
    P2-2691 (sonde 709) : ``other`` = buts par période (même découpage) de L'AUTRE fichier importé (tableau d'équipes pour
    une feuille par joueuse, et inversement) : quand son cumul jusqu'à la fin de la période égale le score lu au tableau
    (côtés du bandeau prouvés), le fichier contrôlé est dit « plutôt à vérifier » au lieu de « feuille ou lecture ».
    P3-2780 (sonde 718) : ``coded`` = buts codés par période (quarts 1…4, seulement les périodes où une action est codée) : quand
    le codage cumulé jusqu'à la fin de la période (toutes les périodes précédentes codées) égale le score lu au tableau (côtés
    prouvés), même conclusion (« le codage compte aussi … comme le tableau lu : la feuille est plutôt à vérifier ») — la ligne
    de la période le disait déjà (P3-2705), la ligne « Fin de P1 » laissait le doute entre feuille et lecture."""
    names = names or {'A': 'Équipe A', 'B': 'Équipe B'}
    if not period_goals:
        return []
    ends = _period_end_scores(observations)
    stable = _last_stable_in_period(observations)
    first = _first_stable_in_period(observations)
    if not ends and not stable:
        return []
    cum, out, last_diff = {'A': 0, 'B': 0}, [], None
    keys = (1, 2) if halves else (1, 2, 3, 4)
    for k in keys:
        sheet = period_goals.get(k)
        if not sheet or sheet.get('A') is None or sheet.get('B') is None:
            break  # cumul impossible au-delà d'une feuille absente ou sans buts lisibles
        try:
            cum = {T: cum[T] + int(sheet[T]) for T in ('A', 'B')}
        except (TypeError, ValueError):
            break
        end_period = (2 * k) if halves else k
        board = ends.get(end_period)
        if not board:
            # P2-1692 : mi-temps : lecture de P2, sinon de P1 (dans la 1re mi-temps)
            read_p = next((p for p in ((end_period, end_period - 1) if halves else (end_period,)) if p in stable), None)
            ahead = (_board_ahead_of_sheets(read_p, k, cum, stable, a_side, names, source, halves, end_period,
                                            coded=coded)
                     if read_p else None)
            if ahead:
                out.append(ahead)
            behind = _board_behind_sheets(end_period + 1, k, cum, first, a_side, names, source, halves, end_period,
                                          pending=pending, stable=stable, coded=coded)
            if behind:  # P2-1721
                out.append(behind)
                # P3-1860 (sonde 626) : écart au début de la période suivante retenu comme écart de cette période — la fin de
                # période suivante avec le même écart disait un « nouvel » écart (« fin de P1 et P2 » dans l'en-tête) au lieu
                # de « même écart … » ; seulement quand le tableau n'est en avance pour aucune équipe (sinon buts déjà marqués).
                nxt = first.get(end_period + 1)
                if nxt and a_side in ('left', 'right'):
                    (nl, nr) = nxt[0]
                    na, nb = (nl, nr) if a_side == 'left' else (nr, nl)
                    if na <= cum['A'] and nb <= cum['B']:
                        last_diff = (cum['A'] - na, cum['B'] - nb)
            continue
        (left, right), second, clock = board[:3]
        if source == 'tableau':
            sheets = ("tableau d'équipes, score " + (('de la 1re mi-temps' if k == 1 else 'des deux mi-temps') if halves
                                                      else ('de P1' if k == 1 else f'cumulé de P1 à P{k}')))
        else:
            sheets = (('feuille de MT1' if k == 1 else 'feuilles de MT1 + MT2') if halves  # P3-1820 : un seul fichier en MT1
                      else ('feuille de P1' if k == 1 else f"feuilles de P1 à P{k}"))
        board_word = 'tableau de score' if source == 'tableau' else 'tableau'
        where = f"{board_word} lu à la fin de P{end_period} (P{end_period} {_mmss(clock)}, {_fr(round(second, 1))} s de vidéo)"
        if len(board) > 3:  # P3-1569 : lu au début de la période suivante
            where = (f"{board_word} lu au début de P{board[3]} (fin de P{end_period} non filmée ; P{board[3]} {_mmss(clock)}, "
                     f"{_fr(round(second, 1))} s de vidéo)")
        if a_side in ('left', 'right'):
            a, b = (left, right) if a_side == 'left' else (right, left)
            if (a, b) == (cum['A'], cum['B']):
                last_diff = (0, 0)
                continue
            diff = (cum['A'] - a, cum['B'] - b)
            read = f"{names['A']} {a}–{b} {names['B']}"
        else:
            if sorted((left, right)) == sorted((cum['A'], cum['B'])):
                last_diff = (0, 0)
                continue
            diff = ('?', tuple(sorted((cum['A'], cum['B']))), tuple(sorted((left, right))))
            read = f"{left}–{right} (gauche–droite du bandeau, équipes non lues)"
        if diff == last_diff:
            what = "le tableau d'équipes et le tableau de score" if source == 'tableau' else 'les feuilles et le tableau'
            out.append(f"Fin de P{end_period} : même écart entre {what} qu'à la fin de la période "
                       "précédente (aucun écart nouveau dans cette période).")
            continue
        last_diff = diff
        agree = _other_cum_agrees(other, keys, k, (a, b) if a_side in ('left', 'right') else None)
        if agree:
            what = ('la feuille par joueuse' if source == 'tableau' else "le tableau d'équipes") + (
                (' de la 1re mi-temps' if k == 1 else ' des deux mi-temps') if halves
                else (' de P1' if k == 1 else f' de P1 à P{k}'))
            checked = "le tableau d'équipes" if source == 'tableau' else 'la feuille'
            out.append(f"Fin de P{end_period} : {sheets} {names['A']} {cum['A']} – {cum['B']} {names['B']}, {where} {read} — "
                       f"{what} compte {names['A']} {agree[0]} – {agree[1]} {names['B']}, comme le tableau lu : {checked} "
                       "est plutôt à vérifier (rien n'est corrigé).")
            continue
        by_coding = _coded_cum_agrees(coded, end_period, (a, b) if a_side in ('left', 'right') else None)
        if by_coding:
            checked = "le tableau d'équipes" if source == 'tableau' else 'la feuille'
            out.append(f"Fin de P{end_period} : {sheets} {names['A']} {cum['A']} – {cum['B']} {names['B']}, {where} {read} — "
                       f"le codage compte aussi {names['A']} {by_coding[0]} – {by_coding[1]} {names['B']} jusqu'à P{end_period}, "
                       f"comme le tableau lu : {checked} est plutôt à vérifier (rien n'est corrigé).")
            continue
        out.append(f"Fin de P{end_period} : {sheets} {names['A']} {cum['A']} – {cum['B']} {names['B']}, {where} {read} — "
                   + ("tableau d'équipes ou lecture du tableau de score" if source == 'tableau' else "feuille ou lecture du tableau")
                   + " à vérifier (rien n'est corrigé).")
    if _link_parts_of(observations):
        # P2-2530 : match en plusieurs liens : instants des lectures = chronologie du match, pas une vidéo de cette durée
        out = [m.replace(" s de vidéo)", " s de la chronologie du match)") for m in out]
    return out


def coded_goals_off_capture(events, observations, names=None, period_s=None, overtime_s=None):
    """P2-1712 : buts codés AVEC instant vidéo situé HORS de la partie lue au tableau (timeline faite sur un autre fichier,
    capture d'un lien commencée plus loin), dont le chrono codé (± 10 s) correspond à UN seul passage au score lu sans but
    codé proche à son instant vidéo : l'instant vidéo du codage est à vérifier (les liens ▶ mènent ailleurs). Écart
    quasi constant (± 5 s) sur au moins deux buts : dit une seule fois. Rien n'est corrigé ; [] si rien de sûr."""
    from analytics import events as ev
    names = names or {'A': 'Équipe A', 'B': 'Équipe B'}
    readings = _score_readings(observations)
    if not readings:
        return []
    clocks = usable_readings(observations)
    lo, hi = readings[0][0], readings[-1][0]
    goals = []
    for e in events or []:
        if e.get('situation') == 'tirs_au_but' or e.get('type') != 'tir' or e.get('issue') != 'but':
            continue
        try:
            video, t = float(e.get('video_s')), float(e.get('t'))
        except (TypeError, ValueError):
            continue
        if math.isfinite(video) and math.isfinite(t):
            goals.append((video, t, e))
    inside = [v for v, _t, _e in goals if lo - GOAL_MARGIN_S <= v <= hi + GOAL_MARGIN_S]
    windows = []
    for start, end, before, after in _board_goal_changes(readings):
        if any(start - GOAL_MARGIN_S <= v <= end + GOAL_MARGIN_S for v in inside):
            continue
        p0, c0, _r0 = clock_at(start, clocks)
        p1, c1, _r1 = clock_at(end, clocks)
        if p0 is None or p1 is None or p0 != p1 or c1 > c0:
            continue
        t0 = ev.elapsed(p0, c0, period_s or ev.PERIOD_S, overtime_s)
        t1 = ev.elapsed(p1, c1, period_s or ev.PERIOD_S, overtime_s)
        windows.append((t0, t1, start, end, before, after))
    pairs = []
    for video, t, e in goals:
        if lo - GOAL_MARGIN_S <= video <= hi + GOAL_MARGIN_S:
            continue
        hits = [w for w in windows if w[0] - CHECK_TOLERANCE_S <= t <= w[1] + CHECK_TOLERANCE_S]
        if len(hits) == 1:
            pairs.append((video, e, hits[0], (hits[0][2] + hits[0][3]) / 2 - video))
    if not pairs:
        return []
    span = f"de {_fr(round(lo, 1))} s à {_fr(round(hi, 1))} s"
    deltas = sorted(p[3] for p in pairs)
    median = deltas[len(deltas) // 2]
    if len(pairs) >= 2 and all(abs(d - median) <= 5 for d in deltas):
        vids = sorted(p[0] for p in pairs)
        return [f"{len(pairs)} buts codés à des instants vidéo ({_fr(round(vids[0], 1))} s à {_fr(round(vids[-1], 1))} s) hors "
                f"de la partie lue au tableau ({span}), mais leurs chronos codés correspondent chacun à un passage du score "
                f"lu dans cette partie, environ {_fr(round(abs(median)))} s {'plus loin' if median > 0 else 'plus tôt'} — "
                "instants vidéo du codage décalés (timeline faite sur un autre fichier vidéo ?) : synchronisation à "
                "vérifier (les liens ▶ de ces buts mènent ailleurs dans la vidéo)."]
    out = []
    for video, e, (_t0, _t1, start, end, before, after), _d in pairs[:MAX_CHECK_MESSAGES]:
        who = names.get(e.get('equipe'), e.get('equipe', ''))
        out.append(f"{who} but codé P{e.get('periode')} {_mmss(float(e.get('chrono') or 0))} à {_fr(round(video, 1))} s de "
                   f"vidéo, hors de la partie lue au tableau ({span}) ; ce chrono correspond au passage "
                   f"{before[0]}–{before[1]} → {after[0]}–{after[1]} lu entre {_fr(round(start, 1))} s et "
                   f"{_fr(round(end, 1))} s — instant vidéo du codage à vérifier (autre fichier vidéo ?).")
    return out
