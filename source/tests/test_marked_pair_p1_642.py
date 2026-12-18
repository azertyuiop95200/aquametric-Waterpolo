"""P1-642 : la défenseuse collée à l'attaquante (bonnets de couleurs différentes à ~0,6 m) n'est plus effacée.

Mesuré sur `synthetic_pool_video` rendu dans l'ordre de profondeur (la plus lointaine dessinée d'abord) avec une
paire A/B nageant côte à côte à 0,6 m l'une derrière l'autre pendant 12 s : la joueuse de derrière n'était JAMAIS
détectée (suppression des doublons à 17 px toutes couleurs confondues) → 5 joueuses au lieu de 6 par image et distance
de son équipe -23 %. Un numéro foncé dans un bonnet clair reste, lui, un seul bonnet.
"""
import cv2
import numpy as np

from services.local_object_tracking import detect

W, H = 1280, 720
WATER = (200, 130, 30)
SKIN = (120, 160, 220)


def _player(img, u, v, r, cap):
    cv2.ellipse(img, (u, int(v + r * 1.1)), (int(r * 1.3), r), 0, 0, 360, SKIN, -1)
    cv2.circle(img, (u, v), r, cap, -1)


def _heads(img):
    return [d for d in detect(img) if d['kind'] == 'head']


def test_opponent_right_behind_is_kept():
    img = np.zeros((H, W, 3), np.uint8)
    img[:] = WATER
    _player(img, 622, 414, 8, (240, 240, 240))   # défenseuse (bonnet clair), plus loin : dessinée d'abord
    _player(img, 622, 427, 8, (35, 20, 10))      # attaquante (bonnet foncé), devant, masque le bas du bonnet clair
    heads = _heads(img)
    colours = sorted(h['colour'] for h in heads)
    assert colours == ['cap_dark', 'cap_light'], heads
    light = next(h for h in heads if h['colour'] == 'cap_light')
    assert abs(light['y'] * H - 412) < 4


def test_dark_number_inside_light_cap_stays_one_cap():
    img = np.zeros((H, W, 3), np.uint8)
    img[:] = WATER
    _player(img, 640, 400, 14, (240, 240, 240))
    cv2.putText(img, '7', (634, 407), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (30, 20, 10), 2)
    heads = _heads(img)
    assert len(heads) == 1 and heads[0]['colour'] == 'cap_light', heads


def test_tracking_counts_both_players_of_a_marked_pair(tmp_path):
    """Bout en bout (vidéo synthétique, sans simulation) : 6 + 6 joueuses vues à chaque image, distances justes."""
    from analytics import spatial
    from analytics.pipeline import run
    from tests import synthetic_pool_video as sv

    fps, dur = 10, 8.0
    gt = sv.trajectories(dur, fps)
    n = int(dur * fps)
    gt[('A', 0)] = [(i / fps, 8 + 8 * i / (n - 1), 10.0) for i in range(n)]
    gt[('B', 0)] = [(i / fps, 8 + 8 * i / (n - 1), 10.6) for i in range(n)]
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
            _player(f, int(u), int(v), r, (35, 20, 10) if team == 'A' else (240, 240, 240))
        vw.write(f)
    vw.release()
    tr = run(str(path), sv.calibration(), step_s=0.5)
    for team in 'AB':
        per_frame = [sum(p['team'] == team for p in fr['players']) for fr in tr['frames']]
        assert np.mean(per_frame) >= 5.9, (team, per_frame)
        truth = sum(sv.ground_truth_distance(v) for (t, _k), v in gt.items() if t == team)
        ph = spatial.track_physics({i: t for i, t in tr['tracks'].items() if t['team'] == team})
        assert sum(v['distance_m'] for v in ph.values()) > 0.85 * truth
