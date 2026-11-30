"""Vidéo -> positions en mètres -> statistiques spatiales et physiques.

calibration.json :
{
  "categorie": "femmes",
  "image_cle_s": 186.0,                      # instant de l'image où les points sont cliqués
  "points": [[u, v, X, Y], ...],             # >= 4 : pixel (u,v) <-> bassin (X,Y) en mètres
  "attaque": {"A": "droite", "B": "gauche"}, # but attaqué en 1re période (inversé à la mi-temps)
  "periodes_s": [[0, 600], [600, 1200]]      # optionnel : bornes vidéo de chaque période
}
Bons repères : intersections ligne de but / bords, plots 2 m-5 m-6 m sur le bord opposé,
coins des buts, ligne médiane. Éviter 4 points alignés.
"""
import json

import cv2
import numpy as np

from analytics.camera_motion import CameraMotion
from analytics.pool import Pool, apply_h, fit_homography
from analytics.teams import assign, cap_colour, fit_team_colours
from services.local_object_tracking import detect


def read_at(cap, second):
    cap.set(cv2.CAP_PROP_POS_MSEC, second * 1000)
    ok, f = cap.read()
    return f if ok else None


def run(video_path, calibration, *, step_s=0.2, start_s=0, end_s=None, progress=None):
    cal = json.loads(open(calibration).read()) if isinstance(calibration, str) else calibration
    pool = Pool.for_category(cal.get('categorie', 'femmes'))
    pts = np.asarray(cal['points'], float)
    H_key, err = fit_homography(pts[:, :2], pts[:, 2:])
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise ValueError(f'Vidéo illisible : {video_path}')
    dur = cap.get(cv2.CAP_PROP_FRAME_COUNT) / (cap.get(cv2.CAP_PROP_FPS) or 25)
    end_s = min(end_s or dur, dur)
    key = read_at(cap, cal['image_cle_s'])
    cam = CameraMotion(key, H_key)

    raw, colours, lost = [], [], 0
    t = start_s
    while t < end_s:
        f = read_at(cap, t)
        if f is None:
            break
        H, q = cam.update(f)
        if H is None:
            lost += 1
        else:
            heads = [d for d in detect(f) if d['kind'] == 'head']
            h, w = f.shape[:2]
            uv = [(d['x'] * w, d['y'] * h) for d in heads]
            xy = apply_h(H, uv) if uv else []
            row = []
            for d, (X, Y) in zip(heads, xy):
                if pool.inside(X, Y):
                    c = cap_colour(f, d['x'], d['y'])
                    colours.append(c)
                    row.append(dict(x=float(X), y=float(Y), colour=c))
            raw.append(dict(t=t, players=row, camera=q))
        if progress:
            progress(t, end_s)
        t += step_s
    cap.release()

    model = fit_team_colours(colours)
    frames = []
    for r in raw:
        ps = []
        for p in r['players']:
            team, conf = assign(p['colour'], model)
            if team is not None:
                gk = pool.depth_from_goal(p['x'], 'gauche') < 1.5 or pool.depth_from_goal(p['x'], 'droite') < 1.5
                ps.append(dict(team='AB'[team], x=p['x'], y=p['y'], gk=gk, conf=conf))
        frames.append(dict(t=r['t'], players=ps))
    tracks = link_tracks(frames)
    quality = dict(erreur_calibration_m=err, images=len(raw) + lost, images_perdues=lost,
                   separation_couleurs=model['separation'], tailles_clusters=model['sizes'],
                   moy_joueuses_par_image=float(np.mean([len(f['players']) for f in frames])) if frames else 0)
    return dict(pool=pool, frames=frames, tracks=tracks, quality=quality, attack=cal.get('attaque', {'A': 'droite', 'B': 'gauche'}))


def link_tracks(frames, gate_m=1.2):
    """Association plus-proche-voisin mutuelle par équipe, en mètres (pistes anonymes)."""
    from math import hypot
    tracks, active, nid = {}, {}, 1
    last_t = None
    for f in frames:
        dt = f['t'] - last_t if last_t is not None else None
        new = {}
        for team in 'AB':
            ps = [p for p in f['players'] if p['team'] == team]
            cand = {i: a for i, a in active.items() if a['team'] == team}
            used = set()
            for p in ps:
                best = min(((hypot(p['x'] - a['x'], p['y'] - a['y']), i) for i, a in cand.items() if i not in used), default=None)
                if best and dt and dt <= 0.5 and best[0] <= gate_m:
                    i = best[1]; used.add(i)
                else:
                    i = nid; nid += 1; tracks[i] = dict(team=team, points=[])
                tracks[i]['points'].append((f['t'], p['x'], p['y']))
                new[i] = dict(p)
        active, last_t = new, f['t']
    return tracks
