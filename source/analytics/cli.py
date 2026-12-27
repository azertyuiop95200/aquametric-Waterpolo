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


def filmed_gaps(trous, rows, period_s, overtime_s=None, quiet=False):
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
        if p_end != period:
            gap['periode_apres'] = p_end
        out.append(gap)
    return out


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
    rows, _shootout = ev.split_shootout(rows)  # la séance de tirs au but est rapportée à part (S['tirs_au_but'])
    end = filmed_end((meta or {}).get('fin_video'), rows, period_s or ev.PERIOD_S, overtime_s)
    begin = filmed_start((meta or {}).get('debut_video'), rows, period_s or ev.PERIOD_S, overtime_s)
    if end is not None:  # P2-1468 : vidéo arrêtée en cours de période
        S['fin_video'] = dict(meta['fin_video'])
        bound_windows_to_video(S, rows, end, (rules.exclusion_s if rules else None))
    if begin is not None:  # P2-1469 : vidéo commencée en cours de période
        S['debut_video'] = dict(meta['debut_video'])
    holes = filmed_gaps((meta or {}).get('trous_video'), rows, period_s or ev.PERIOD_S, overtime_s)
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
    if (end is not None or begin is not None or holes) and S.get('deroule_score'):
        S['deroule_score'] = ev.score_flow(S['timeline'], S.get('bornes_periodes') or {}, filmed_end=end,
                                           filmed_start=begin, unfilmed=holes)
    if shifts and S.get('deroule_score'):
        S['deroule_score'] = dict(S['deroule_score'], buts_decales=shifts)
    quiet = [g for g in filmed_gaps((meta or {}).get('trous_video'), rows, period_s or ev.PERIOD_S, overtime_s, quiet=True)
             if (begin is None or g['debut'] >= begin) and (end is None or g['fin'] <= end)]
    if quiet and (S.get('deroule_score') or {}).get('temps'):
        # P2-1498 : morceaux non filmés sans changement de score dans le temps mesuré : temps en tête exact (score lu
        # au tableau avant et après), mais à ne pas appeler « jeu filmé ».
        S['deroule_score'] = dict(S['deroule_score'], trous_score_inchange=quiet)
    # P2-1501 : morceau non filmé (score inchangé) qui borne aussi le CODAGE (aucune action codée dedans) : avis sous le
    # score, comme la fin de vidéo (P2-1468) — les actions de ces moments ne sont pas codées.
    unfilmed = [g for g in quiet if not any(e.get('t') is not None and g['debut'] + 10 < e['t'] < g['fin'] - 10 for e in rows)]
    if unfilmed:
        S['trous_video_sans_but'] = unfilmed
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
    html = report.build(S, title=title, meta=meta, pool=pool, banner=banner, events=rows, coverage=cov, snaps=snaps,
                        period_s=period_s, overtime_s=overtime_s, **kw)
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
