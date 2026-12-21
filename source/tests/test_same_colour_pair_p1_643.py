"""P1-643 : deux coéquipières l'une derrière l'autre (bonnets de MÊME couleur qui se touchent) ne font plus qu'un bonnet.

Mesuré sur `synthetic_pool_video` rendu dans l'ordre de profondeur avec une paire de même équipe nageant côte à côte à
0,6 m l'une derrière l'autre pendant 8 s : les deux bonnets formaient une seule composante connexe → un seul bonnet au
milieu, 5 joueuses sur 6 par image, distance de l'équipe -20 %. La composante en forme de deux disques est coupée en
deux bonnets ; une forme ronde, une ellipse, un bonnet et le liseré de son visage restent un seul bonnet.
"""
import cv2
import numpy as np

from services.local_object_tracking import detect
from tests.test_marked_pair_p1_642 import WATER, H, W, _player

DARK = (35, 20, 10)
LIGHT = (240, 240, 240)
SKIN = (120, 160, 220)


def _heads(img, jpeg=None):
    if jpeg:
        ok, enc = cv2.imencode('.jpg', img, [cv2.IMWRITE_JPEG_QUALITY, jpeg])
        img = cv2.imdecode(enc, 1)
    return [d for d in detect(img) if d['kind'] == 'head']


def test_touching_caps_of_same_colour_are_two_players():
    # Bonnets clairs + JPEG : voir P1-644 (paire de bonnets clairs perdue sous compression, avant comme après).
    for cap, jpegs in ((DARK, (None, 85)), (LIGHT, (None,))):
        for r in (6, 8, 10):
            for k in (1.3, 1.6, 1.9):
                for jpeg in jpegs:
                    img = np.zeros((H, W, 3), np.uint8)
                    img[:] = WATER
                    dy = int(round(k * r))
                    _player(img, 640, 400, r, cap)          # derrière (plus haut à l'image), dessinée d'abord
                    _player(img, 640, 400 + dy, r, cap)     # devant
                    heads = _heads(img, jpeg)
                    assert len(heads) == 2, (cap, r, k, jpeg, heads)
                    ys = sorted(h['y'] * H for h in heads)
                    assert abs(ys[0] - 400) <= 2 and abs(ys[1] - (400 + dy)) <= 2, (cap, r, k, ys)


def test_single_caps_and_ellipses_are_not_split():
    for cap in (DARK, LIGHT):
        for r in (6, 9, 12):
            for asp in (1.0, 1.3, 1.6, 2.0):
                for horizontal in (True, False):
                    img = np.zeros((H, W, 3), np.uint8)
                    img[:] = WATER
                    ax = (int(r * asp), r) if horizontal else (r, int(r * asp))
                    cv2.ellipse(img, (640, int(400 + ax[1] * 1.1)), (int(r * 1.3), r), 0, 0, 360, SKIN, -1)
                    cv2.ellipse(img, (640, 400), ax, 0, 0, 360, cap, -1)
                    assert len(_heads(img, 70)) <= 1, (cap, r, asp, horizontal)


def test_tracking_counts_both_teammates_of_a_stacked_pair(tmp_path):
    """Bout en bout (vidéo synthétique, sans simulation) : paire de bonnets foncés à 0,6 m dans la profondeur."""
    from analytics import spatial
    from analytics.pipeline import run
    from tests import synthetic_pool_video as sv

    fps, dur = 10, 8.0
    gt = sv.trajectories(dur, fps)
    n = int(dur * fps)
    gt[('A', 0)] = [(i / fps, 8 + 8 * i / (n - 1), 10.0) for i in range(n)]
    gt[('A', 1)] = [(i / fps, 8 + 8 * i / (n - 1), 10.6) for i in range(n)]
    rng = np.random.default_rng(3)
    base = sv._background(rng)
    Hm = sv.homography_pool_to_image()
    path = tmp_path / 'paire.avi'
    vw = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*'MJPG'), fps, (W, H))
    for i in range(n):
        f = base.copy()
        items = []
        for (team, _k), pts in gt.items():
            u, v = cv2.perspectiveTransform(np.float32([[[pts[i][1], pts[i][2]]]]), Hm)[0, 0]
            items.append((v, u, team))
        for v, u, team in sorted(items):          # profondeur : la plus lointaine d'abord
            r = int(round(6 + 5 * (v - 250) / 440))
            _player(f, int(u), int(v), r, DARK if team == 'A' else LIGHT)
        vw.write(f)
    vw.release()
    tr = run(str(path), sv.calibration(), step_s=0.5)
    per_frame = [sum(p['team'] == 'A' for p in fr['players']) for fr in tr['frames']]
    assert np.mean(per_frame) >= 5.9, per_frame
    truth = sum(sv.ground_truth_distance(v) for (t, _k), v in gt.items() if t == 'A')
    ph = spatial.track_physics({i: t for i, t in tr['tracks'].items() if t['team'] == 'A'})
    assert sum(v['distance_m'] for v in ph.values()) > 0.85 * truth
