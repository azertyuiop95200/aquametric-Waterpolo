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


def generate_report(csv_text, *, team_names=('Équipe A', 'Équipe B'), categorie='femmes', meta=None,
                    tracking=None, banner=None, title='Rapport de match', timeline='match'):
    """Point d'entrée unique, utilisable depuis la route web (Flask/FastAPI) : renvoie (html, erreurs)."""
    pool = Pool.for_category(categorie)
    rows, errors = ev.load_events(csv_text)
    if timeline == 'video':
        # Périodes non lues par le modèle : on n'invente pas de périodes. La chronologie suit le
        # temps de la vidéo et la dynamique est découpée en tranches de 10 min de vidéo.
        for e in rows:
            if e.get('video_s') is not None:
                e['t'] = float(e['video_s'])
                e['periode'] = 1 + int(float(e['video_s']) // 600)
        rows.sort(key=lambda e: (e['t'], e['type'] != 'possession'))
    S = ev.compute(rows, pool, {'A': team_names[0], 'B': team_names[1]})
    S['mode_temps'] = timeline
    kw = {}
    if tracking:
        kw = dict(spatial=spatial.summarize_frames(tracking['frames'], pool, tracking['attack']),
                  physics=spatial.track_physics(tracking['tracks']),
                  heat={T: spatial.heatmap(tracking['frames'], pool, T) for T in 'AB'},
                  tracking_quality=tracking.get('quality'))
    from analytics import advanced, shot_context
    snaps = shot_context.snapshots(rows, tracking['frames'], pool, tracking['attack']) if tracking else []
    cov = advanced.coverage(rows, tracking=bool(tracking), tracked_shots=len(snaps))
    html = report.build(S, title=title, meta=meta, pool=pool, banner=banner, events=rows, coverage=cov, snaps=snaps, **kw)
    return html, errors


def main(argv=None):
    ap = argparse.ArgumentParser(description='Rapport statistique AquaMetric')
    ap.add_argument('--evenements', required=True)
    ap.add_argument('--equipes', default='Équipe A,Équipe B')
    ap.add_argument('--categorie', default='femmes', choices=['femmes', 'hommes'])
    ap.add_argument('--video'); ap.add_argument('--calibration')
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
                                   categorie=a.categorie, tracking=tracking)
    Path(a.sortie).write_text(html, encoding='utf-8')
    for e in errors:
        print('⚠', e, file=sys.stderr)
    print(f'Rapport écrit : {a.sortie} ({len(errors)} ligne(s) ignorée(s))')


if __name__ == '__main__':
    main()
