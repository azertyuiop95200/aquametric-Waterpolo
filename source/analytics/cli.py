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


def generate_report(csv_text, *, team_names=('Équipe A', 'Équipe B'), categorie='femmes', meta=None,
                    tracking=None, banner=None, title='Rapport de match', period_s=None, overtime_s=None,
                    pool_length=None, box_rows=None, fiabilite=None, rendu=None, rules=None):
    """Point d'entrée unique, utilisable depuis la route web (Flask/FastAPI) : renvoie (html, erreurs).

    ``pool_length`` : longueur du terrain réglée pour le match (20–30 m) ; absente = défaut de la catégorie.
    ``box_rows`` : lignes de la feuille de totaux par joueuse importée (couverture des familles, P1-348).
    ``rendu`` : ``'codage'`` (``report``, match codé ou importé) ou ``'video'`` (``report_video``, match du logiciel local
    tiré de l'analyse vidéo) ; absent = ``'video'`` quand la justesse mesurée de chaque famille (``fiabilite``) est fournie.
    ``rules`` : ``analytics.rules.rules_for(date du match)`` (exclusion, possession, longueur par défaut) ; absent = règles
    d'avant juillet 2025.
    """
    rendu = rendu or ('video' if fiabilite is not None else 'codage')
    pool = Pool.for_category(categorie, pool_length or (rules.pool_length(categorie) if rules else None))
    rows, errors = ev.load_events(csv_text, period_s=period_s or ev.PERIOD_S, overtime_s=overtime_s)
    S = ev.compute(rows, pool, {'A': team_names[0], 'B': team_names[1]}, rules=rules)
    rows, _shootout = ev.split_shootout(rows)  # la séance de tirs au but est rapportée à part (S['tirs_au_but'])
    rows = ev.drop_outside_positions(rows, pool)  # P1-155 : tirs hors du bassin non localisés (cartes, 3D)
    kw = {}
    if tracking:
        # Bloc d'équipe, 6 m et cartes : orientés sur le but attaqué en 1re mi-temps (changement de côté).
        oriented = spatial.orient_frames(tracking['frames'], pool, tracking.get('mi_temps_s'))
        kw = dict(spatial=spatial.summarize_frames(oriented, pool, tracking['attack']),
                  physics=spatial.track_physics(tracking['tracks']),
                  heat={T: spatial.heatmap(oriented, pool, T) for T in 'AB'},
                  tracking_quality=tracking.get('quality'),
                  attack=tracking.get('attack'),
                  player_heat=spatial.player_heatmaps(tracking['tracks'], pool, tracking.get('mi_temps_s')))
    from analytics import advanced, shot_context
    video = rendu == 'video'
    snaps = (shot_context.snapshots(rows, tracking['frames'], pool, tracking['attack'], **({'limit': 120} if video else {}))
             if tracking else [])
    cov = advanced.with_box_sheet(advanced.coverage(rows, tracking=bool(tracking), tracked_shots=len(snaps)), box_rows)
    if video:
        from analytics import report_video
        for r in cov:  # source et justesse mesurée de chaque famille, fournies par l'appelant (contrôles faits)
            r.update((fiabilite or {}).get(r['famille'], {}))
        html = report_video.build(S, title=title, meta=meta, pool=pool, banner=banner, events=rows, coverage=cov,
                                  snaps=snaps, **kw)
    else:
        kw.pop('attack', None)
        kw.pop('player_heat', None)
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
