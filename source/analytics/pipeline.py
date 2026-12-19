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

from analytics import head_height
from analytics.camera_motion import CameraMotion
from analytics.pool import Pool, apply_h, fit_homography
from analytics.teams import assign, cap_colour, fit_team_colours
from services.local_object_tracking import detect



def _fr(v, spec='g'):
    """Nombre à la française dans les messages (passage 188) : « 12,5 s », pas « 12.5 s »."""
    return format(v, spec).replace('.', ',')

def cap_patch_radius(det, w, h):
    """Demi-côté (px) de la zone où lire la couleur du bonnet : taille du bonnet détecté quand elle est connue.

    P1-342 : la zone fixe de 6 px (720p) débordait d'un bonnet lointain de 3–4 px de rayon (eau, visage) et
    attribuait la mauvaise équipe (13 % d'erreurs sur le banc P2-305) ; sans boîte, comportement d'avant (None)."""
    box = det.get('bbox')
    if not box or len(box) != 4:
        return None
    side = min((box[2] - box[0]) * w, (box[3] - box[1]) * h)
    if not side > 0:
        return None
    return int(max(1, min(round(6 * h / 720), round(0.4 * side))))


def _pixel_aspect(video_path):
    """P1-411 : rapport d'aspect des pixels stockés (1.0 si carrés ou inconnu), lu par ffmpeg."""
    try:
        from services.video_duration import sample_aspect
        ratio = sample_aspect(video_path)
    except Exception:  # pragma: no cover - outil CLI sans services/
        return 1.0
    if not ratio:
        return 1.0
    num, den = (int(x) for x in ratio.split(':'))
    return num / den


def read_at(cap, second):
    cap.set(cv2.CAP_PROP_POS_MSEC, second * 1000)
    ok, f = cap.read()
    return f if ok else None


class FrameReader:
    """P2-704 : lecture des images d'une vidéo à des instants CROISSANTS, sans repositionner le décodeur à chaque fois.

    ``cap.set(CAP_PROP_POS_MSEC)`` relit depuis l'image clé précédente à CHAQUE image analysée : 75 % du temps du
    suivi (0,49 s par image sur une vidéo de 150 s, et de plus en plus loin dans la vidéo). Quand l'instant demandé
    est un peu plus loin que l'image courante, les images intermédiaires sont simplement passées (``grab``, sans
    conversion) ; sinon (retour en arrière, grand saut, cadence inconnue) repositionnement comme avant. Même image
    que ``read_at`` : index ``floor(t × cadence + 0,5)``, la règle d'OpenCV (vérifié par test image par image)."""

    MAX_SKIP_S = 20.0

    def __init__(self, cap):
        self.cap = cap
        self.fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        self.next = None        # index de l'image que renverrait ``cap.read()``

    def read_at(self, second):
        second = max(0.0, float(second))
        if self.fps > 0 and self.next is not None:
            k = int(np.floor(second * self.fps + 0.5))
            gap = k - self.next
            if 0 <= gap <= self.MAX_SKIP_S * self.fps:
                for _ in range(gap):
                    if not self.cap.grab():
                        self.next = None
                        return None
                return self._read()
        self.cap.set(cv2.CAP_PROP_POS_MSEC, second * 1000)
        return self._read()

    def _read(self):
        ok, f = self.cap.read()
        if not ok:
            self.next = None
            return None
        pos = self.cap.get(cv2.CAP_PROP_POS_FRAMES)
        self.next = int(round(pos)) if self.fps > 0 and pos and pos > 0 else None
        return f


def run(video_path, calibration, *, step_s=0.2, start_s=0, end_s=None, progress=None):
    cal = json.loads(open(calibration).read()) if isinstance(calibration, str) else calibration
    pool = Pool.for_category(cal.get('categorie', 'femmes'), cal.get('longueur_m'))
    pts = np.asarray(cal['points'], float)
    H_key, err = fit_homography(pts[:, :2], pts[:, 2:])
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        raise ValueError(f'Vidéo illisible : {video_path}')
    dur = cap.get(cv2.CAP_PROP_FRAME_COUNT) / (cap.get(cv2.CAP_PROP_FPS) or 25)
    end_s = min(end_s or dur, dur)
    reader = FrameReader(cap)
    key = reader.read_at(cal['image_cle_s'])
    if key is None:  # ValueError : une partie multi-fichiers devient « non mesurée » avec sa raison (P1-107)
        cap.release()
        raise ValueError(f"Image de calibration illisible à {_fr(float(cal['image_cle_s']), '.1f')} s de la vidéo.")
    cam = CameraMotion(key, H_key)
    # Tête au-dessus de l'eau (P0-10 e) : correction seulement si la calibration la demande et que la caméra
    # est retrouvable de façon vraisemblable ; sinon la raison est écrite dans la qualité.
    head_h = float(cal.get('hauteur_tete_m') or 0.0)
    camera, head_note = None, None
    if head_h > 0:
        camera, why = head_height.camera_from_homography(H_key, (key.shape[1], key.shape[0]),
                                                         (pool.length / 2.0, pool.width / 2.0),
                                                         pixel_aspect=_pixel_aspect(video_path))
        head_note = head_height.describe(camera, why, head_h)

    raw, colours, lost = [], [], 0
    t = start_s
    while t < end_s:
        f = reader.read_at(t)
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
            if camera is not None and len(xy):
                xy = head_height.correct_points(xy, camera, head_h)
            row = []
            for d, (X, Y) in zip(heads, xy):
                if pool.inside(X, Y):
                    c = cap_colour(f, d['x'], d['y'], r=cap_patch_radius(d, w, h))
                    colours.append(c)
                    row.append(dict(x=float(X), y=float(Y), colour=c))
            raw.append(dict(t=t, players=row, camera=q))
        if progress:
            progress(t, end_s)
        t += step_s
    cap.release()

    usable = sum(1 for c in colours if c is not None)
    if usable < 4:   # P2-694 : raison et marche à suivre au lieu de « Pas assez de têtes… » seul
        seen = len(raw)
        lost_note = f", caméra non suivie sur {lost} image(s)" if lost else ""
        raise ValueError(
            f"Pas assez de joueuses repérées dans le bassin pour séparer les deux équipes : {usable} tête(s) "
            f"exploitable(s) sur {seen} image(s) analysée(s) de {_fr(float(start_s), '.0f')} à "
            f"{_fr(float(end_s), '.0f')} s{lost_note} (il en faut au moins 4). Choisissez une plage de jeu en plan "
            "large où des joueuses sont dans l'eau (pas un temps mort, une coupure ou un plan serré), ou vérifiez "
            "que la vidéo montre bien le match.")
    model = fit_team_colours(colours)
    frames = []
    for r in raw:
        ps = []
        for p in r['players']:
            team, conf = assign(p['colour'], model)
            if team is not None:
                gk = is_goalkeeper_position(pool, p['x'], p['y'])
                ps.append(dict(team='AB'[team], x=p['x'], y=p['y'], gk=gk, conf=conf))
        frames.append(dict(t=r['t'], players=ps))
    tracks = link_tracks(frames, step_s=step_s)
    frames, tracks, static = drop_static_tracks(frames, tracks)
    quality = dict(erreur_calibration_m=err, images=len(raw) + lost, images_perdues=lost, objets_fixes_retires=static,
                   separation_couleurs=model['separation'], tailles_clusters=model['sizes'],
                   moy_joueuses_par_image=float(np.mean([len(f['players']) for f in frames])) if frames else 0)
    if head_note:
        quality['correction_hauteur_tete'] = head_note
    return dict(pool=pool, frames=frames, tracks=tracks, quality=quality, attack=cal.get('attaque', {'A': 'droite', 'B': 'gauche'}))


GK_DEPTH_M = 1.5          # gardienne : à moins de 1,5 m de sa ligne de but…
GK_LATERAL_M = 3.0        # … et devant son but (± 1,5 m de poteau + 1,5 m de marge autour de l'axe)


def is_goalkeeper_position(pool, x, y):
    """Position compatible avec une gardienne : près d'une ligne de but ET devant le but (P1-108). Une joueuse de champ
    dans un coin (près de la ligne de but mais sur l'aile) n'est plus prise pour une gardienne et reste dans le bloc."""
    near_line = min(pool.depth_from_goal(x, 'gauche'), pool.depth_from_goal(x, 'droite')) < GK_DEPTH_M
    return bool(near_line and abs(y - pool.width / 2) <= GK_LATERAL_M)


def drop_static_tracks(frames, tracks, min_duration_s=5.0, max_speed_ms=0.1):
    """Retire les pistes quasi immobiles (plot, bouée, panneau au bord de l'eau pris pour un bonnet) : vitesse
    moyenne lissée < 0,1 m/s pendant au moins 5 s — une joueuse dans l'eau, gardienne comprise, se déplace
    davantage. Renvoie (images, pistes, nb retirées)."""
    from analytics.spatial import _smooth
    static = set()
    for tid, tr in tracks.items():
        pts = sorted(tr['points'])
        duration = pts[-1][0] - pts[0][0] if pts else 0.0
        if len(pts) >= 5 and duration >= min_duration_s:
            a = np.asarray(pts, float)
            xs, ys = _smooth(a[:, 1], 5), _smooth(a[:, 2], 5)
            if float(np.hypot(np.diff(xs), np.diff(ys)).sum()) / duration < max_speed_ms:
                static.add(tid)
    if not static:
        return frames, tracks, 0
    gone = {(round(t, 6), round(x, 6), round(y, 6)) for tid in static for t, x, y in tracks[tid]['points']}
    frames = [dict(f, players=[p for p in f['players'] if (round(f['t'], 6), round(p['x'], 6), round(p['y'], 6)) not in gone])
              for f in frames]
    return frames, {k: v for k, v in tracks.items() if k not in static}, len(static)


def _frame_step(frames):
    """Pas d'échantillonnage (s) : plus petit écart entre images successives — les images sont prises sur une grille
    régulière et les absences ne font qu'allonger certains écarts (None si moins de 2 images)."""
    ts = sorted(f['t'] for f in frames)
    diffs = [b - a for a, b in zip(ts, ts[1:]) if b - a > 1e-9]
    return float(min(diffs)) if diffs else None


PREDICT_BASE_S = 1.0     # vitesse de la piste estimée sur ~1 s (un écart de 1 pas multiplierait le bruit de position)
PREDICT_DAMP = 0.7       # prédiction amortie : une joueuse ralentit ou tourne, le bruit de vitesse est atténué
PREDICT_VMAX = 2.0       # m/s : au-delà, la vitesse estimée est du bruit ou un saut et elle est plafonnée


def _predicted(points, t):
    """Position attendue à l'instant ``t`` d'après la dernière position et la vitesse moyenne sur ~1 s (P1-706)."""
    from math import hypot
    t0, x, y = points[-1]
    ref = None
    for q in reversed(points[:-1]):
        if t0 - q[0] >= PREDICT_BASE_S - 1e-6:
            ref = q
            break
    if ref is None and len(points) >= 2:
        ref = points[0]
    if ref is None or t0 - ref[0] <= 1e-6:
        return x, y
    vx, vy = (x - ref[1]) / (t0 - ref[0]), (y - ref[2]) / (t0 - ref[0])
    v = hypot(vx, vy)
    if v > PREDICT_VMAX:
        vx, vy = vx * PREDICT_VMAX / v, vy * PREDICT_VMAX / v
    k = PREDICT_DAMP * (t - t0)
    return x + k * vx, y + k * vy


def link_tracks(frames, gate_m=1.2, max_gap_s=None, max_speed=3.0, step_s=None):
    """Pistes anonymes par équipe, en mètres. Une piste survit à de courtes absences (≤ ``max_gap_s``, bonnet masqué
    une image ou équipe ambiguë) avec une porte élargie de la distance nageable pendant l'absence. Les pistes ne sont
    PAS des identités de joueuses.

    ``max_gap_s`` par défaut = max(0,6 s ; 2 pas d'échantillonnage) : au pas de 0,5 s utilisé par la page Suivi,
    une absence fixe de 0,6 s ne tolérait AUCUNE image manquée (écart 1,0 s) et coupait les pistes (P1-106).

    P1-706 : la porte reste mesurée depuis la dernière position, mais le coût d'appariement est l'écart à la position
    PRÉDITE (direction de nage sur ~1 s, amortie) et l'appariement est optimal (somme des écarts minimale) au lieu du
    glouton « paire la plus proche d'abord ». Deux joueuses qui se croisent à ~0,6 m n'échangent plus leurs pistes
    aussi souvent (banc de croisements bruités : échanges ÷ 2 à 3), ce qui gonflait la vitesse max."""
    from math import hypot
    import numpy as np
    from scipy.optimize import linear_sum_assignment
    if max_gap_s is None:
        step = step_s or _frame_step(frames) or 0.2
        max_gap_s = max(0.6, 2 * step)
    tracks, active, nid = {}, {}, 1          # active : id -> (t, x, y, team)
    for f in frames:
        t = f['t']
        active = {i: a for i, a in active.items() if 0 < t - a[0] <= max_gap_s + 1e-6}
        pred = {i: _predicted(tracks[i]['points'], t) for i in active}
        pairs = []
        for j, p in enumerate(f['players']):
            for i, (t0, x, y, team) in active.items():
                if team != p['team']:
                    continue
                d = hypot(p['x'] - x, p['y'] - y)
                if d <= gate_m + max_speed * max(0.0, t - t0 - 0.2):
                    px, py = pred[i]
                    pairs.append((hypot(p['x'] - px, p['y'] - py), j, i))
        assign = {}
        if pairs:
            js = sorted({j for _, j, _ in pairs})
            ids = sorted({i for _, _, i in pairs})
            jx, ix = {j: k for k, j in enumerate(js)}, {i: k for k, i in enumerate(ids)}
            big = 1e6
            cost = np.full((len(js), len(ids)), big)
            for d, j, i in pairs:
                cost[jx[j], ix[i]] = d
            for a, b in zip(*linear_sum_assignment(cost)):
                if cost[a, b] < big:
                    assign[js[a]] = ids[b]
        for j, p in enumerate(f['players']):
            i = assign.get(j)
            if i is None:
                i = nid; nid += 1; tracks[i] = dict(team=p['team'], points=[])
            tracks[i]['points'].append((t, p['x'], p['y']))
            active[i] = (t, p['x'], p['y'], p['team'])
    return tracks
