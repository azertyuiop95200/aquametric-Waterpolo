"""Ligne de commande.

  python -m analytics.cli --evenements match.csv --equipes "Granville,Adversaire" --sortie rapport.html
  python -m analytics.cli --evenements match.csv --video Q1.mp4 --calibration calibration.json --sortie rapport.html
"""
import argparse
import json
import sys
from pathlib import Path

from analytics import events as ev
from analytics import report, spatial
from analytics.pool import Pool
from analytics.rules import rules_for, rules_note


def filmed_end(fin_video, rows, period_s, overtime_s=None, tolerance_s=10):
    """P2-1468 : temps écoulé de la fin de la vidéo (``services.analysis_diagnostics.video_end_unfilmed`` : période et
    dernier chrono lus au tableau) quand elle borne le codage : période = dernière période codée, aucune action codée
    plus de ``tolerance_s`` après. Sinon None (codage d'une autre source, ou au-delà de la vidéo : rien n'est borné)."""
    try:
        period, clock = int(fin_video['period']), float(fin_video['clock'])
    except (TypeError, ValueError, KeyError):
        return None
    if clock <= 0 or not rows or period != max(e['periode'] for e in rows):
        return None
    end = ev.elapsed(period, clock, period_s, overtime_s)
    if any(e.get('t') is not None and e['t'] > end + tolerance_s for e in rows):
        return None
    return end


def filmed_end_uncoded(fin_video, rows):
    """P2-1535 : fin de la vidéo (``video_end_unfilmed``) lue dans une période APRÈS la dernière période codée (partie Q3
    ajoutée, filmée mais pas encore codée) : ``filmed_end`` ne borne rien (rien n'est codé après), mais l'arrêt de la
    vidéo reste à dire. Renvoie ``{'period', 'clock', 'last_coded', 'filmed_uncoded', 'later_periods'}`` ou None."""
    try:
        period, clock = int(fin_video['period']), float(fin_video['clock'])
    except (TypeError, ValueError, KeyError):
        return None
    coded = [e['periode'] for e in rows or [] if isinstance(e.get('periode'), int)]
    if clock <= 0 or not coded or not 1 <= period <= 4 or period <= max(coded):
        return None
    last = max(coded)
    return {'period': period, 'clock': clock, 'last_coded': last,
            'filmed_uncoded': list(range(last + 1, period)),
            'later_periods': [q for q in (fin_video.get('later_periods') or range(period + 1, 5)) if int(q) > period]}


def filmed_end_at_period_end(fin_video, rows):
    """P2-2671 (sonde 707 `sonde_youtube_capture.py --debut 30 --xml --duree 7`) : vidéo arrêtée à la FIN de la dernière
    période codée (dernier chrono lu 0:00) alors que des périodes réglementaires suivent : ``filmed_end`` ne borne rien
    (période entière), et la page Statistiques ne disait pas que P2, P3, P4 n'étaient pas filmées (la page résultat le
    disait). Renvoie ``{'period', 'later_periods'}`` ou None. Rien n'est compté."""
    try:
        period, clock = int(fin_video['period']), float(fin_video['clock'])
    except (TypeError, ValueError, KeyError):
        return None
    coded = [e['periode'] for e in rows or [] if isinstance(e.get('periode'), int)]
    if clock > 0 or not coded or not 1 <= period <= 3 or period != max(coded):
        return None
    later = [int(q) for q in (fin_video.get('later_periods') or range(period + 1, 5)) if int(q) > period]
    if not later:
        return None
    from analytics.box_score import _waiting_parts_txt
    waiting = _waiting_parts_txt(fin_video)  # captures du lien arrêtées avant ses dernières parties : pas « non filmées »
    return {'period': period, 'later_periods': later, **({'waiting': waiting} if waiting else {})}


def coded_after_video_end(fin_video, rows, goals, period_s, overtime_s=None, tolerance_s=10):
    """P2-1536 : vidéo arrêtée (``video_end_unfilmed`` : période et dernier chrono lus) PENDANT le temps codé, mais codage
    poursuivi au-delà (partie Q3 ajoutée puis codage importé jusqu'à Q3 6:30 alors que la vidéo s'arrête à Q3 7:00) :
    ``filmed_end`` ne borne rien (actions codées après), et rien ne disait que ces actions ne sont pas filmées.
    Renvoie ``{'period', 'clock', 'fin', 'actions', 'buts', 'non_filme'}`` (temps écoulé ``fin`` de l'arrêt, actions et buts
    codés plus de ``tolerance_s`` après, temps codé non filmé jusqu'à la fin de la dernière période codée) ou None."""
    try:
        period, clock = int(fin_video['period']), float(fin_video['clock'])
    except (TypeError, ValueError, KeyError):
        return None
    coded = [e['periode'] for e in rows or [] if isinstance(e.get('periode'), int)]
    if clock <= 0 or not coded or period > max(coded):
        return None
    end = ev.elapsed(period, clock, period_s, overtime_s)
    later = [e for e in rows if e.get('t') is not None and e['t'] > end + tolerance_s]
    if not later:
        return None
    late_goals = [g for g in goals or [] if g.get('t') is not None and g['t'] > end + tolerance_s]
    tail = ev.elapsed(max(coded), 0, period_s, overtime_s) - end
    return {'period': period, 'clock': clock, 'fin': end, 'actions': len(later), 'buts': len(late_goals),
            'non_filme': max(0.0, tail), 'last_period': max(coded)}  # P3-2061 : période jusqu'où ce temps est compté


def bound_windows_to_video(S, rows, end, excl_window=None):
    """P2-1497 : suites des temps morts (35 s) et des exclusions (18 / 20 s) coupées par la fin de la vidéo qui borne le
    codage (``filmed_end``) : « sans tir » / « non suivie d'un but » n'y est pas mesuré (suite non filmée, non codée) —
    compté à part, et la ligne de faute dit « non (fin de vidéo) »."""
    if S.get('apres_temps_mort'):
        S['apres_temps_mort'] = ev.after_timeouts(rows, filmed_end=end)
    window = excl_window or ev.EXCLUSION_WINDOW_S
    if S.get('apres_exclusion'):
        S['apres_exclusion'] = ev.after_exclusions(rows, window, filmed_end=end)
    for f in S.get('fautes_graves') or []:
        if (not f.get('but_adverse_20s') and f.get('t') is not None and 0 <= end - f['t'] < window
                and int(f.get('chrono') or 0) >= window):
            f['fin_video'] = True


def filmed_start(debut_video, rows, period_s, overtime_s=None, tolerance_s=10):
    """P2-1469 : temps écoulé du début de la vidéo (``video_start_in_period`` : période et premier chrono lus) quand il
    borne le codage : période = première période codée, aucune action codée plus de ``tolerance_s`` avant. Sinon None."""
    try:
        period, clock = int(debut_video['period']), float(debut_video['clock'])
    except (TypeError, ValueError, KeyError):
        return None
    if not rows or period != min(e['periode'] for e in rows):
        return None
    start = ev.elapsed(period, clock, period_s, overtime_s)
    if any(e.get('t') is not None and e['t'] < start - tolerance_s for e in rows):
        return None
    return start


def events_in_unfilmed(events, trous, rows, period_s=None, overtime_s=None, margin_s=5):
    """P2-1527 : [(événement, morceau)] des événements AVEC instant vidéo (``video_s``) dont le temps écoulé codé (``t``)
    tombe dans un morceau absent de la vidéo (``filmed_gaps``, score changé ou non ; marge ``margin_s``) : leur lien
    vidéo ouvre un instant où l'action ne se voit pas."""
    p = period_s or ev.PERIOD_S
    gaps = [g for g in filmed_gaps(trous, rows, p, overtime_s) + filmed_gaps(trous, rows, p, overtime_s, quiet=True)
            if g.get('debut') is not None and g.get('fin') is not None]
    out = []
    for e in events or []:
        if e.get('video_s') is None or e.get('t') is None:
            continue
        hole = next((g for g in gaps if g['debut'] + margin_s < float(e['t']) < g['fin'] - margin_s), None)
        if hole:
            out.append((e, hole))
    return out


def filmed_gaps(trous, rows, period_s, overtime_s=None, quiet=False, a_side=None):
    """P2-1474 : morceaux absents de la vidéo À L'INTÉRIEUR d'une période codée (``unfilmed_gaps`` du diagnostic, sans
    ``kind``) pendant lesquels le score lu au tableau a changé → ``{'debut', 'fin', 'buts', 'periode', 'chrono_avant',
    'chrono_apres'}`` en temps écoulé. Un morceau sans changement de score, d'une période non codée ou sans scores lus :
    ignoré (rien à borner).

    P2-1475 : aussi les morceaux à la JONCTION de deux périodes (``period_end`` : fin de Qp non filmée, ``period_start`` :
    début de Qp+1 non filmé, ``period_junction`` : les deux, P2-1260 / P2-1261) : de ``chrono_avant`` en Qp (ou du début
    de Qp+1) jusqu'à la fin de Qp (ou ``chrono_apres`` en Qp+1). ``periode_apres`` : période où le morceau finit ;
    ``chrono_avant`` / ``chrono_apres`` None = bord de période (fin de Qp / début de Qp+1).

    P2-1498 : ``quiet=True`` rend au contraire les morceaux où le score lu au tableau est le MÊME avant et après (``buts``
    0) : temps en tête exact, mais ce temps n'est pas « filmé »."""
    out = []
    periods = {e['periode'] for e in rows or []}
    for g in trous or []:
        try:
            kind = g.get('kind')
            period = int(g['period'])
            before, after = [int(x) for x in g['score_before']], [int(x) for x in g['score_after']]
            if kind in (None, ''):
                cb, ca, p_end = float(g['clock_before']), float(g['clock_after']), period
                if ca >= cb:
                    continue
            elif kind in ('period_end', 'period_start', 'period_junction'):
                p_end = period + 1
                cb = float(g['clock_before']) if kind != 'period_start' else None
                ca = float(g['clock_after']) if kind != 'period_end' else None
            else:
                continue
        except (TypeError, ValueError, KeyError, AttributeError):
            continue
        goals = sum(after) - sum(before)
        if quiet:
            if before != after:
                continue
        elif goals <= 0 or min(a - b for a, b in zip(after, before)) < 0:
            continue
        if not ({period, p_end} & periods) or (kind == 'period_end' and period not in periods) or (
                kind == 'period_start' and p_end not in periods):
            continue
        start = ev.elapsed(period, cb, period_s, overtime_s) if cb is not None else ev.elapsed(p_end, ev.period_length(
            p_end, period_s, overtime_s), period_s, overtime_s)
        stop = ev.elapsed(p_end, ca, period_s, overtime_s) if ca is not None else ev.elapsed(period, 0, period_s, overtime_s)
        if stop <= start:
            continue
        gap = {'debut': start, 'fin': stop, 'buts': goals, 'periode': period, 'chrono_avant': cb, 'chrono_apres': ca}
        if not quiet and a_side in ('left', 'right'):  # P3-2172 : côté du bandeau prouvé : buts du morceau par équipe
            left, right = after[0] - before[0], after[1] - before[1]
            gap['buts_equipes'] = {'A': left, 'B': right} if a_side == 'left' else {'A': right, 'B': left}
        try:  # P3-1980 : jeu non filmé au moins (chrono − vidéo écoulée entre les deux lectures), dit par la page résultat
            low = float(g['missing_play_s'])
        except (TypeError, ValueError, KeyError):
            low = None
        if low is not None and 0 < low < stop - start - 1:
            gap['non_filme_min'] = round(low, 1)
        if g.get('assumed_length') and not g.get('length_set'):  # P2-1522 : durée de période supposée (non réglée)
            gap['duree_supposee'] = int(g['assumed_length'])
            if g.get('sure') and ca is not None:
                # P3-2032 : début de période forcément absent (P3-2031) : sa présence est affirmée, seule sa durée reste
                # supposée ; borne basse sûre = plus courte période possible − chrono lu.
                gap['debut_sur_min'] = max(0, SHORTEST_PERIOD_S - int(ca)) + (int(cb) if cb is not None else 0)  # P2-2091
        if p_end != period:
            gap['periode_apres'] = p_end
        if kind == 'period_end' and not quiet and g.get('clock_next_read') is not None:
            # P2-2561 : fin de Qp non filmée où le score a changé, Qp+1 lue dès un chrono plus court qu'une période : le
            # début de Qp+1 manque peut-être aussi (le but a pu y être marqué) ; dit, rien n'est compté en plus.
            try:
                floor = float(g['clock_next_read']) + float(g.get('video_elapsed_s') or 0)
            except (TypeError, ValueError):
                floor = None
            if floor is not None and floor + 20 < ev.period_length(p_end, period_s, overtime_s):
                gap['debut_suivant_si'] = int(round(floor))
                if floor + 20 <= SHORTEST_PERIOD_S:
                    gap['debut_suivant_sur'] = True
        if isinstance(g.get('file_switch'), dict):  # P2-2550 : au passage d'un fichier importé au suivant
            gap['passage_fichiers'] = dict(g['file_switch'])
        elif isinstance(g.get('link_switch'), dict):  # P2-2584 : au passage d'un lien YouTube du match au suivant
            gap['passage_fichiers'] = dict(g['link_switch'])
        if g.get('uncaptured'):  # P2-2091 : passage du lien pas encore capturé (dans le lien, pas « non filmé »)
            gap['non_capture'] = int(g['uncaptured'])
        elif g.get('uncaptured_end'):  # P3-2160 : seule la fin de la partie du lien est pas encore capturée
            gap['non_capture_fin'] = int(g['uncaptured_end'])
        out.append(gap)
    return out


def cut_goal_coded_later(cut, trous, rows, timeline, observations, a_side, period_s, overtime_s=None):
    """P2-2040 : buts du morceau absent de la vidéo qui coupe le déroulé (``coupure_non_filmee`` sans ``tableau``),
    absents du codage DANS le morceau mais codés APRÈS lui : [{'equipe', 'periode', 'chrono', 't'}] (premiers buts codés
    de l'équipe qui a marqué pendant le morceau, d'après le tableau), seulement si le score codé de chaque équipe à la fin
    du codage est exactement le dernier score lu au tableau (aucun but ne manque au total). Côté du bandeau inconnu : les
    deux équipes doivent avoir marqué autant pendant le morceau, ou une seule équipe dont le compte se lit sans ambiguïté
    (scores lus et codés égaux dans un seul ordre). Sinon None (rien n'est deviné)."""
    from analytics.scoreboard_clock import _score_readings
    hole = None
    for g in trous or []:
        got = filmed_gaps([g], rows, period_s, overtime_s)
        if got and abs(got[0]['debut'] - cut['debut']) < 0.5 and abs(got[0]['fin'] - cut['fin']) < 0.5:
            hole = g
            break
    readings = _score_readings(observations)
    if hole is None or not readings or not timeline:
        return None
    try:
        before, after = [int(x) for x in hole['score_before']], [int(x) for x in hole['score_after']]
    except (KeyError, TypeError, ValueError):
        return None
    last = readings[-1][1]
    coded = {T: sum(1 for g in timeline if g.get('equipe') == T) for T in 'AB'}
    if a_side in ('left', 'right'):
        order = ('A', 'B') if a_side == 'left' else ('B', 'A')
    else:
        options = [o for o in (('A', 'B'), ('B', 'A')) if (coded[o[0]], coded[o[1]]) == tuple(last)]
        if len(options) != 1 and not (options and after[0] - before[0] == after[1] - before[1]):
            return None
        order = options[0] if options else None
    if order is None or (coded[order[0]], coded[order[1]]) != tuple(last):
        return None
    out = []
    for side, T in enumerate(order):
        # P2-2122 (sonde 652) : but de l'équipe déjà codé DANS le morceau (but de Granville codé P1 1:00 dans « P1 1:02 →
        # P2 1:30 », 0–0 → 1–1) : seul le reste doit être codé après (avant, aucun but de Granville après → None).
        inside = sum(1 for g in timeline if g.get('equipe') == T and g.get('t') is not None and cut['debut'] < g['t'] < cut['fin'])
        n = after[side] - before[side] - inside
        if n <= 0:
            continue
        later = sorted((g for g in timeline if g.get('equipe') == T and g.get('t') is not None and g['t'] >= cut['fin']),
                       key=lambda g: g['t'])
        if len(later) < n:
            return None
        out += [{'equipe': T, 'periode': g.get('periode'), 'chrono': g.get('chrono'), 't': g['t']} for g in later[:n]]
    return sorted(out, key=lambda g: g['t']) or None


def short_part_gaps(short, period_s, overtime_s=None, known=None, length_set=False, tolerance_s=20):
    """P2-2091 : partie d'un lien YouTube dont la dernière capture s'arrête avant sa fin (``short_captured_parts`` du
    diagnostic, avec ``read_before`` / ``read_after`` : dernière lecture du tableau dans la partie, première après) : le
    passage entre les deux n'est pas vu, mais la vidéo écoulée de la chronologie (durée de la partie) le faisait passer pour
    filmé (aucun morceau absent détecté). Morceaux au format du diagnostic : même période → morceau intérieur ; période
    suivante → fin de Qp + début de Qp+1 (``period_junction``, durée de période réglée ou supposée ``assumed_length``),
    seulement la fin si Qp+1 est lue au chrono plein ou en prolongation. ``uncaptured`` : partie du lien. Un morceau déjà
    donné (``known``, même lecture de départ) n'est pas répété ; périodes non consécutives ou scores inconnus : ignoré."""
    out = []
    seconds = [float(g['second_before']) for g in known or [] if isinstance(g, dict) and g.get('second_before') is not None]
    for item in short or []:
        try:
            b, a = item['read_before'], item['read_after']
            bp, ap, bc, ac = int(b['period']), int(a['period']), float(b['clock']), float(a['clock'])
            before, after = [int(x) for x in item['score_before']], [int(x) for x in item['score_after']]
        except (TypeError, ValueError, KeyError):
            continue
        if any(abs(sec - float(b.get('second') or 0)) <= 1 for sec in seconds):
            # P3-2160 (sonde 656) : morceau déjà donné par le diagnostic (jonction « au moins 5:30 absentes ») qui commence
            # à la dernière lecture de la partie courte : sa fin de partie est dans le lien, pas encore capturée — le dire.
            for i, g in enumerate(known or []):
                try:
                    same = isinstance(g, dict) and abs(float(g['second_before']) - float(b.get('second') or 0)) <= 1
                except (TypeError, ValueError, KeyError):
                    same = False
                if same and not g.get('uncaptured') and item.get('part'):
                    known[i] = dict(g, uncaptured_end=int(item['part']))
            continue
        piece = {'period': bp, 'score_before': before, 'score_after': after, 'uncaptured': int(item.get('part') or 0),
                 'clock_before': bc, 'second_before': b.get('second'), 'second_after': a.get('second')}
        if item.get('outside_links_s'):
            # P2-2291 : plus de jeu au chrono que de vidéo entre les deux lectures : seule la fin de la partie est dans le lien
            # (pas encore capturée), le reste n'est dans aucun lien (non filmé)
            piece['uncaptured_end'] = piece.pop('uncaptured')
        if ap == bp:
            if ac >= bc - 1:
                continue
            piece.update(kind=None, clock_after=ac, missing_play_s=round(bc - ac, 1))
        elif ap == bp + 1:
            length = ev.period_length(ap, period_s, overtime_s)
            if ap > 4 or length - ac <= tolerance_s:
                piece.update(kind='period_end', clock_after=None, missing_play_s=round(bc, 1))
            else:
                piece.update(kind='period_junction', clock_after=ac, missing_play_s=round(bc + length - ac, 1),
                             period_length_s=int(length))
                if length_set:
                    piece['length_set'] = True
                else:
                    piece['assumed_length'] = int(length)
                    if ac + tolerance_s <= SHORTEST_PERIOD_S:
                        piece['sure'] = True
        else:
            continue
        out.append(piece)
    return out


SHORTEST_PERIOD_S = 180  # P3-1960 / P3-2031 : aucune période (même de jeunes) ne dure moins de 3:00


def assumed_period_starts(observations, rows, period_s, overtime_s=None, known=None, tolerance_s=20, jump_s=10,
                          any_period=False):
    """P2-1522 : début d'une période Qp (2 à 4) absent de la vidéo, sous l'hypothèse de durée de période de la page
    (``period_s``, défaut 8:00), quand la durée n'est pas réglée et que le diagnostic ne le dit donc pas (P2-1261) :
    fichiers successifs dont le 2ᵉ commence en cours de Qp. Exige : Qp codée ; dernière lecture de Qp-1 à ≤ 20 s de la
    fin (ou fin de Qp-1 déjà dite non filmée par le diagnostic) ; première lecture de Qp à ≤ ``jump_s`` s de vidéo de celle-ci (saut de la vidéo, rien de filmé entre les deux)
    et confirmée par la lecture suivante de Qp (chrono qui décompte) ; plus de 20 s de jeu manquant ; scores lus juste
    avant et juste après. Renvoie des morceaux au format du diagnostic (``kind`` « period_start ») avec
    ``assumed_length`` ; un morceau déjà donné par le diagnostic (``known``) n'est pas répété."""
    from analytics.scoreboard_clock import (_possible, _refilmed_windows, _score_readings, file_switch_parts,
                                           usable_readings)
    readings, scores = usable_readings(observations), _score_readings(observations)
    refilmed = _refilmed_windows(observations)

    def _filmed_between(a, b):
        # P2-2081 (sonde 648) : passage filmé deux fois (même partie importée deux fois, P1-1534) entre les deux lectures :
        # ses lectures sont écartées, sa durée n'est pas une vidéo « nouvelle » entre la fin de Qp-1 et Qp.
        return b - a - sum(max(0.0, min(b, w1) - max(a, w0)) for w0, w1 in refilmed)
    coded = {e['periode'] for e in rows or []}
    done = {int(g['period']) for g in known or [] if isinstance(g, dict) and g.get('kind') in (
        'period_start', 'period_junction') and str(g.get('period', '')).isdigit()}
    ends = {int(g['period']) for g in known or [] if isinstance(g, dict) and g.get('kind') == 'period_end'
            and str(g.get('period', '')).isdigit()}  # fin de Qp-1 non filmée déjà dite (sans durée réglée, P2-1261)
    out = []
    for i in range(1, len(readings) - 1):
        prev, cur, nxt = readings[i - 1], readings[i], readings[i + 1]
        p = cur[1]
        # P2-2080 (sonde 648) : 2ᵉ fichier ouvert sur un chrono ARRÊTÉ (Q2 6:00 affiché 20 s avant l'engagement) : la
        # lecture suivante répète le même chrono, la confirmation par un décompte se fait sur la première lecture de Qp
        # au chrono différent (toutes celles d'avant : même période, même chrono).
        j = i + 1
        while j + 1 < len(readings) and readings[j][1] == p and readings[j][2] == cur[2]:
            j += 1
        if j > i + 1 and readings[j][1] == p:
            nxt = readings[j]
        if not 2 <= p <= 4 or prev[1] != p - 1 or nxt[1] != p or (p not in coded and not any_period) or (p - 1) in done:
            continue
        length = ev.period_length(p, period_s, overtime_s)
        if (prev[2] > tolerance_s and (p - 1) not in ends) or _filmed_between(prev[0], cur[0]) > jump_s or cur[2] - nxt[2] < 1 or not _possible(cur, nxt):
            continue
        if length - cur[2] <= tolerance_s:
            continue
        before = [sc for sec, sc in scores if prev[0] - 30 <= sec <= prev[0]]
        after = [sc for sec, sc in scores if cur[0] <= sec <= cur[0] + 30]
        if not before or not after:
            continue
        if prev[2] > tolerance_s and before[-1] != after[0]:
            continue  # but entre les deux : déjà compté dans la fin de Qp-1 non filmée, jamais deux fois
        piece = {'kind': 'period_start', 'period': p - 1, 'clock_after': cur[2], 'score_before': list(before[-1]),
                 'score_after': list(after[0]), 'assumed_length': int(length)}
        if cur[2] + tolerance_s <= SHORTEST_PERIOD_S:
            piece['sure'] = True  # P3-2031 : aucune période ne dure ce chrono : début de Qp forcément absent
        fs = file_switch_parts(observations, prev[0], cur[0])
        if fs:  # P2-2560 : vidéo assemblée (lectures étiquetées ``fichier``) : morceau au passage d'un fichier au suivant
            piece['file_switch'] = {'from': fs[0], 'to': fs[1], 'name': fs[2]}
        out.append(piece)
        done.add(p - 1)
    return out



def _mark_link_switches(S, observations, shifts, off_video):
    """P2-2540 : match YouTube capturé lien par lien (lectures de l'agrégat étiquetées ``partie``) : instants de la
    chronologie du match, pas d'une vidéo ; fenêtre qui va de la fin d'un lien au début du suivant = « passage de la
    vidéo 1 à la vidéo 2 », pas un saut dans la vidéo. Vidéo importée / lien unique : rien n'est posé."""
    try:
        from analytics.scoreboard_clock import _link_parts_of, link_switch_parts
        if not observations or not _link_parts_of(observations):
            return
        S['chronologie_liens'] = True
        for g in shifts or []:
            sw = link_switch_parts(observations, g.get('debut_s'), g.get('fin_s'))
            if sw:
                g['passage_liens'] = list(sw)
        for o in off_video or []:
            if o.get('saut'):
                sw = link_switch_parts(observations, o['saut']['avant'][0], o['saut']['apres'][0])
                if sw:
                    o['saut']['passage_liens'] = list(sw)
        b = ((S.get('deroule_score') or {}).get('coupure_non_filmee') or {}).get('tableau')
        if isinstance(b, dict):
            sw = link_switch_parts(observations, b.get('debut_s'), b.get('fin_s'))
            if sw:
                b['passage_liens'] = list(sw)
    except Exception:  # noqa: BLE001 — une précision de libellé ne casse jamais le rapport
        return

def generate_report(csv_text, *, team_names=('Équipe A', 'Équipe B'), categorie='femmes', meta=None,
                    tracking=None, banner=None, title='Rapport de match', period_s=None, overtime_s=None,
                    pool_length=None, box_rows=None, rules=None, team_sheet=None):
    """Point d'entrée unique, utilisable depuis la route web (Flask/FastAPI) : renvoie (html, erreurs).

    ``pool_length`` : longueur du terrain réglée pour le match (20–30 m) ; absente = défaut de la catégorie.
    ``box_rows`` : lignes de la feuille de totaux par joueuse importée (couverture des familles, P1-348).
    ``team_sheet`` : tableau de totaux par équipe importé (``analytics.team_sheet``), sans feuille par joueuse (P2-1202).
    ``rules`` : ``analytics.rules.rules_for(date du match)`` (exclusion, possession, longueur par défaut) ; absent = règles
    d'avant juillet 2025.
    """
    pool = Pool.for_category(categorie, pool_length or (rules.pool_length(categorie) if rules else None))
    rows, errors = ev.load_events(csv_text, period_s=period_s or ev.PERIOD_S, overtime_s=overtime_s)
    S = ev.compute(rows, pool, {'A': team_names[0], 'B': team_names[1]}, rules=rules)
    ev.drop_minutes_if_length_contradicted(S, (meta or {}).get('duree_contredite'), period_s)  # P1-2600
    rows, _shootout = ev.split_shootout(rows)  # la séance de tirs au but est rapportée à part (S['tirs_au_but'])
    end = filmed_end((meta or {}).get('fin_video'), rows, period_s or ev.PERIOD_S, overtime_s)
    begin = filmed_start((meta or {}).get('debut_video'), rows, period_s or ev.PERIOD_S, overtime_s)
    if end is not None:  # P2-1468 : vidéo arrêtée en cours de période
        S['fin_video'] = dict(meta['fin_video'])
        bound_windows_to_video(S, rows, end, (rules.exclusion_s if rules else None))
    elif (meta or {}).get('fin_video'):  # P2-1535 : vidéo arrêtée dans une période filmée mais non codée
        uncoded_end = filmed_end_uncoded(meta['fin_video'], rows)
        period_end = filmed_end_at_period_end(meta['fin_video'], rows)  # P2-2671
        if period_end:
            S['fin_video_fin_periode'] = period_end
        elif uncoded_end:
            S['fin_video_non_codee'] = uncoded_end
        else:  # P2-1536 : vidéo arrêtée pendant le temps codé, codage poursuivi au-delà (actions non filmées)
            overrun = coded_after_video_end(meta['fin_video'], rows, S.get('timeline'), period_s or ev.PERIOD_S,
                                            overtime_s)
            if overrun:
                S['codage_apres_video'] = overrun
    if begin is not None:  # P2-1469 : vidéo commencée en cours de période
        S['debut_video'] = dict(meta['debut_video'])
    sup = (meta or {}).get('debut_video_suppose')
    if begin is None and isinstance(sup, dict) and rows:  # P2-1880 : début peut-être non filmé (durée non réglée)
        try:
            first_coded = min(e['periode'] for e in rows)
            # P2-2661 (sonde 706 `sonde_deux_fichiers.py --q1-sans-bandeau --duree 8:00`) : fichier 1 sans aucune lecture du
            # tableau, où P1 est codée, puis première lecture en P2 : rien n'était dit (« sur 11:30 de jeu filmé » alors que
            # P1 n'est pas contrôlée par le tableau et que le début de P2 peut manquer) — même avis que P1-2312.
            unread_before = (int(sup['period']) > first_coded
                             and bool(((sup.get('unread_files') or {}).get('files'))))
            if (int(sup['period']) == first_coded or unread_before) and sup.get('clock') is not None:
                S['debut_video_suppose'] = dict(sup)
        except (TypeError, ValueError, KeyError):
            pass
    rej = (meta or {}).get('buts_rejetes')  # P3-1620 : buts rejetés au dernier import (non comptés, instant inconnu)
    if isinstance(rej, dict) and any(isinstance(v, int) and v > 0 for v in rej.values()):
        S['buts_rejetes'] = {k: v for k, v in rej.items() if k in ('A', 'B', '?') and isinstance(v, int) and v > 0}
    files = (meta or {}).get('buts_periodes_fichiers')  # P2-2726 : buts par quart des fichiers importés
    if isinstance(files, list) and files:
        S['buts_periodes_fichiers'] = [f for f in files if isinstance(f, dict) and isinstance(f.get('periodes'), dict)]
    cap = (meta or {}).get('captures_youtube_hors_fichier')
    if isinstance(cap, dict) and cap.get('periods'):  # P2-1547 : capture du lien YouTube remplacée par un fichier importé
        coded = {e.get('periode') for e in rows or []}
        S['captures_youtube_hors_fichier'] = dict(cap, periodes_codees=[q for q in cap['periods'] if q in coded])
    if (meta or {}).get('fichiers_recouvrement'):  # P1-1534 : fichiers vidéo qui se recouvrent (passage filmé deux fois)
        S['fichiers_recouvrement'] = [dict(o) for o in meta['fichiers_recouvrement'] if isinstance(o, dict)]
    trous = list((meta or {}).get('trous_video') or [])
    trous += short_part_gaps((meta or {}).get('parties_capture_courte'), period_s or ev.PERIOD_S, overtime_s, known=trous,
                             length_set=bool((meta or {}).get('duree_periode_reglee')))
    if (meta or {}).get('observations_tableau'):  # P2-1522 : début de période non filmé, durée de la page supposée
        extra = assumed_period_starts(meta['observations_tableau'], rows, period_s or ev.PERIOD_S, overtime_s, known=trous)
        if meta.get('duree_periode_reglee'):
            extra = [dict(g, length_set=True) for g in extra]
        trous += extra
    holes = filmed_gaps(trous, rows, period_s or ev.PERIOD_S, overtime_s,
                        a_side=(meta or {}).get('cote_equipe_a'))  # P3-2172
    shifts = []
    if (meta or {}).get('observations_tableau') and S.get('deroule_score'):
        # P2-1509 : but lu au tableau, filmé, absent du codage : score codé faux ensuite (déroulé mesuré jusque-là)
        from analytics.scoreboard_clock import board_goal_cut
        board_cut = board_goal_cut(rows, meta['observations_tableau'], period_s or ev.PERIOD_S, overtime_s,
                                   a_side=meta.get('cote_equipe_a'))  # P2-1512 : côté du bandeau prouvé : par équipe
        if board_cut:
            holes = sorted(holes + [board_cut], key=lambda g: g['debut'])
        else:  # P2-1514 : même nombre de buts, mais but(s) codé(s) au mauvais moment : déroulé à vérifier
            from analytics.scoreboard_clock import board_goal_shifts
            shifts = board_goal_shifts(rows, meta['observations_tableau'], period_s or ev.PERIOD_S, overtime_s,
                                       a_side=meta.get('cote_equipe_a'))
            # P2-1518 : instant vidéo seul décalé (chrono juste) : lien de la liste des buts à vérifier
            moved = board_goal_shifts(rows, meta['observations_tableau'], period_s or ev.PERIOD_S, overtime_s,
                                      a_side=meta.get('cote_equipe_a'), video_only=True)
            if moved:
                S['buts_video_decales'] = moved
    # P2-1527 : but codé AVEC instant vidéo mais au chrono situé dans un morceau absent de la vidéo (2ᵉ fichier commencé
    # en cours de Q2, but de Lille codé à Q2 7:10 et à 1 s du fichier ; sonde du passage 570) : le lien « ▶ » de la
    # liste des buts ouvre un instant où ce but ne se voit pas. Morceaux prouvés et supposés (P2-1522), avec marge 5 s.
    off_video = [{'equipe': e.get('equipe'), 'periode': e.get('periode'), 'chrono': e.get('chrono'),
                  'video_s': e.get('video_s'), 'morceau': hole}
                 for e, hole in events_in_unfilmed(S.get('timeline') or [], trous, rows, period_s, overtime_s)]
    if off_video and (meta or {}).get('observations_tableau'):
        # P2-2272 : le tableau change (+1 but) à l'instant vidéo codé : le but se voit là, c'est le chrono codé qui ment
        from analytics.scoreboard_clock import board_change_at_video
        for o in off_video:  # S['timeline'] : les buts codés
            seen = board_change_at_video(o.get('video_s'), meta['observations_tableau'])
            if seen:
                o['vu'] = {'debut': round(seen[0], 1), 'fin': round(seen[1], 1), 'avant': list(seen[2]),
                           'apres': list(seen[3])}
    if (meta or {}).get('observations_tableau'):
        # P3-1680 : but codé avec un instant vidéo au SAUT de la vidéo (fin / début de période non filmé) et un chrono
        # dans le passage absent (P3-1670), sans morceau connu : le lien « ▶ » ne le montre pas non plus.
        from analytics.scoreboard_clock import unfilmed_jump_span, usable_readings
        readings = usable_readings(meta['observations_tableau'])
        known = {(o['equipe'], o['periode'], o['chrono'], o['video_s']) for o in off_video}
        for e in S.get('timeline') or []:
            key = (e.get('equipe'), e.get('periode'), e.get('chrono'), e.get('video_s'))
            span = None if key in known else unfilmed_jump_span(e, readings)
            if span:
                off_video.append({'equipe': key[0], 'periode': key[1], 'chrono': key[2], 'video_s': key[3],
                                  'saut': {'avant': list(span[0][:3]), 'apres': list(span[1][:3])}})
    if off_video:
        S['buts_hors_video'] = off_video
    if (end is not None or begin is not None or holes) and S.get('deroule_score'):
        S['deroule_score'] = ev.score_flow(S['timeline'], S.get('bornes_periodes') or {}, filmed_end=end,
                                           filmed_start=begin, unfilmed=holes)
    if shifts and S.get('deroule_score'):
        S['deroule_score'] = dict(S['deroule_score'], buts_decales=shifts)
    cut = (S.get('deroule_score') or {}).get('coupure_non_filmee')
    if cut and not cut.get('tableau') and (meta or {}).get('observations_tableau'):
        # P2-2040 : but marqué pendant un morceau absent de la vidéo, codé APRÈS ce morceau (timeline importée : but de
        # Lille codé P2 0:50 alors que le tableau montre 1–1 dès P2 1:30) : pas « absent du codage ».
        late = cut_goal_coded_later(cut, trous, rows, S.get('timeline') or [], meta['observations_tableau'],
                                    meta.get('cote_equipe_a'), period_s or ev.PERIOD_S, overtime_s)
        if late:
            S['deroule_score'] = dict(S['deroule_score'], coupure_non_filmee=dict(cut, code_plus_tard=late))
    _mark_link_switches(S, (meta or {}).get('observations_tableau'), shifts, off_video)  # P2-2540
    quiet = [g for g in filmed_gaps(trous, rows, period_s or ev.PERIOD_S, overtime_s, quiet=True)
             if (begin is None or g['debut'] >= begin) and (end is None or g['fin'] <= end)]
    if quiet and (S.get('deroule_score') or {}).get('temps'):
        # P2-1498 : morceaux non filmés sans changement de score dans le temps mesuré : temps en tête exact (score lu
        # au tableau avant et après), mais à ne pas appeler « jeu filmé ».
        S['deroule_score'] = dict(S['deroule_score'], trous_score_inchange=quiet)
    longer = (meta or {}).get('duree_contredite')
    if (isinstance(longer, dict) and longer.get('clock') is not None and (S.get('deroule_score') or {}).get('temps')
            and int(longer['clock']) > int(period_s or ev.PERIOD_S) + 5):
        # P1-2590 (sonde 699 : périodes réglées à 7:00, tableau lu « Q2 7:44 ») : temps en tête et plus longue période sans
        # marquer sont des temps ÉCOULÉS calculés sur la durée réglée ; un chrono lu au-dessus de cette durée donne un temps
        # négatif dans la période (« Granville 0:51 en tête … sur 1:21 de jeu filmé » : 1:00 de P1 moins les 0:09 de
        # « P2 7:09 » sous 7:00). Non mesurés, raison dite ; changements en tête, écarts, séries (ordre des buts) gardés.
        S['deroule_score'] = dict(S['deroule_score'], temps=None, disette_max=None,
                                  duree_contredite={'period': int(longer.get('period') or 1),
                                                    'clock': int(longer['clock']),
                                                    'length': int(period_s or ev.PERIOD_S)})
    # P2-1501 : morceau non filmé (score inchangé) qui borne aussi le CODAGE (aucune action codée dedans) : avis sous le
    # score, comme la fin de vidéo (P2-1468) — les actions de ces moments ne sont pas codées.
    unfilmed = [g for g in quiet if not any(e.get('t') is not None and g['debut'] + 10 < e['t'] < g['fin'] - 10 for e in rows)]
    if unfilmed:
        S['trous_video_sans_but'] = unfilmed
    # P2-1529 : morceau absent de la vidéo PENDANT LEQUEL le score a changé, à l'intérieur du temps codé (2ᵉ fichier commencé
    # à Q2 6:00, but de Lille au début de Q2 non filmé ; sonde du passage 571) : la période est codée en partie, les points
    # clés la comparaient comme entière (seuls les morceaux sans but étaient dits, P2-1523).
    scored = [g for g in filmed_gaps(trous, rows, period_s or ev.PERIOD_S, overtime_s)
              if (begin is None or g['debut'] >= begin) and (end is None or g['fin'] <= end)]
    if scored:
        S['trous_video_avec_but'] = scored
    rows = ev.drop_outside_positions(rows, pool)  # P1-155 : tirs hors du bassin non localisés (cartes, 3D)
    kw = {}
    if tracking:
        # Bloc d'équipe, 6 m et cartes : orientés sur le but attaqué en 1re mi-temps (changement de côté).
        oriented = spatial.orient_frames(tracking['frames'], pool, tracking.get('mi_temps_s'))
        kw = dict(spatial=spatial.summarize_frames(oriented, pool, tracking['attack']),
                  physics=spatial.track_physics(tracking['tracks']),
                  heat={T: spatial.heatmap(oriented, pool, T) for T in 'AB'},
                  tracking_quality=tracking.get('quality'))
    from analytics import advanced, shot_context
    snaps = shot_context.snapshots(rows, tracking['frames'], pool, tracking['attack']) if tracking else []
    cov = advanced.with_box_sheet(advanced.coverage(rows, tracking=bool(tracking), tracked_shots=len(snaps)), box_rows)
    if not box_rows:
        cov = advanced.with_team_sheet(cov, team_sheet)
    if S.get('minutes_duree_contredite'):  # P1-2600 : minutes non mesurées, +/- gardé
        cov = [dict(r, statut='Partiel', prerequis='+/- mesuré ; minutes non mesurées (durée de période réglée contredite '
                    'par le tableau lu : vérifier la durée dans « Coder le match »)')
               if r.get('famille') == 'Temps de jeu, rotations' and r.get('statut') == 'Mesuré' else r for r in cov]
    html = report.build(S, title=title, meta=meta, pool=pool, banner=banner, events=rows, coverage=cov, snaps=snaps,
                        period_s=period_s, overtime_s=overtime_s, **kw)
    if S.get('chronologie_liens'):  # P2-2542 : match en plusieurs liens : un morceau non filmé l'est par tous les liens
        from analytics.scoreboard_clock import in_match_videos
        html = in_match_videos(html)
    if categorie == 'hommes':  # P2-213 : rapport rédigé au féminin → accordé au masculin pour un match masculin
        from analytics.wording import masculinize_html, masculinize_text
        html = masculinize_html(html)
        errors = [masculinize_text(e) if isinstance(e, str) else e for e in errors]
    return html, errors


def main(argv=None):
    ap = argparse.ArgumentParser(description='Rapport statistique AquaMetric')
    ap.add_argument('--evenements', required=True)
    ap.add_argument('--equipes', default='Équipe A,Équipe B')
    ap.add_argument('--categorie', default='femmes', choices=['femmes', 'hommes'])
    ap.add_argument('--video'); ap.add_argument('--calibration')
    ap.add_argument('--duree-periode', default='', help='durée d\'une période en minutes (défaut 8 ; jeunes 7 ou 6)')
    ap.add_argument('--duree-prolongation', default='', help='durée d\'une prolongation en minutes (défaut = période)')
    ap.add_argument('--date', default='', help='date du match (AAAA-MM-JJ) : règles de la saison ; absente = règles actuelles')
    ap.add_argument('--pas', type=float, default=0.2, help='pas d\'analyse vidéo (s)')
    ap.add_argument('--sortie', default='rapport.html')
    a = ap.parse_args(argv)
    tracking = None
    if a.video and a.calibration:
        from analytics.pipeline import run
        tracking = run(a.video, a.calibration, step_s=a.pas,
                       progress=lambda t, T: print(f'\r{t:.0f}/{T:.0f} s', end='', file=sys.stderr))
        print(file=sys.stderr)
    html, errors = generate_report(Path(a.evenements).read_text(encoding='utf-8'), team_names=a.equipes.split(',', 1),
                                   categorie=a.categorie, tracking=tracking,
                                   period_s=ev.parse_period_length(a.duree_periode),
                                   overtime_s=ev.parse_period_length(a.duree_prolongation),
                                   rules=rules_for(a.date), meta={'date': a.date, 'regles_note': rules_note(a.date)})
    Path(a.sortie).write_text(html, encoding='utf-8')
    for e in errors:
        print('⚠', e, file=sys.stderr)
    print(f'Rapport écrit : {a.sortie} ({len(errors)} {"ligne ignorée" if len(errors) < 2 else "lignes ignorées"})')


if __name__ == '__main__':
    main()
