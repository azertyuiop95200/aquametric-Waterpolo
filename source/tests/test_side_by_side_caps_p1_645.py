"""P1-645 : deux bonnets de couleurs différentes CÔTE À CÔTE (même profondeur, ~0,5 m d'écart latéral) restent deux.

Côté lointain du bassin (~30 px/m en 720p), une défenseuse à ~0,5 m sur le côté de l'attaquante donne deux bonnets
de 6 px de rayon dont les centres sont à 13-17 px : la règle « candidat SOUS le bonnet retenu = bord du visage »
(P1-642) les fusionnait dès que le second était au même niveau ou 1-2 px plus bas → une joueuse effacée du suivi.
Les bords de visage (≥ 1 rayon sous le bonnet) restent fusionnés (banc P2-307, P1-639 inchangés).
"""
import cv2
import numpy as np
import pytest

from services.local_object_tracking import detect

W, H = 1280, 720
WATER = (200, 130, 30)
SKIN = (120, 160, 220)
DARK, LIGHT = (35, 20, 10), (240, 240, 240)


def _player(img, u, v, r, cap):
    cv2.ellipse(img, (u, int(v + r * 1.1)), (int(r * 1.3), r), 0, 0, 360, SKIN, -1)
    cv2.circle(img, (u, v), r, cap, -1)


@pytest.mark.parametrize("left,right", [(LIGHT, DARK), (DARK, LIGHT)])
@pytest.mark.parametrize("r,dx,dy", [(6, 13, 0), (6, 15, 2), (6, 16, -2), (6, 17, 0), (8, 17, 0)])
def test_side_by_side_opponents_are_two_caps(left, right, r, dx, dy):
    img = np.zeros((H, W, 3), np.uint8)
    img[:] = WATER
    _player(img, 622, 414, r, left)
    _player(img, 622 + dx, 414 + dy, r, right)
    heads = [d for d in detect(img) if d['kind'] == 'head']
    assert sorted(h['colour'] for h in heads) == ['cap_dark', 'cap_light'], heads


def test_tracking_counts_both_players_swimming_side_by_side(tmp_path):
    """Bout en bout (vidéo synthétique, sans simulation, rendu dans l'ordre de profondeur) : paire A/B nageant côte à
    côte à 0,5 m au fond du bassin pendant 8 s. Avant : 5 joueuses B par image, distance de l'équipe B -33 %."""
    from analytics import spatial
    from analytics.pipeline import run
    from tests import synthetic_pool_video as sv

    fps, dur = 10, 8.0
    gt = sv.trajectories(dur, fps)
    n = int(dur * fps)
    gt[('A', 5)] = [(i / fps, 8 + 8 * i / (n - 1), 17.5) for i in range(n)]
    gt[('B', 5)] = [(i / fps, 8.5 + 8 * i / (n - 1), 17.5) for i in range(n)]
    base = sv._background(np.random.default_rng(3))
    Hm = sv.homography_pool_to_image()
    path = tmp_path / 'cote_a_cote.avi'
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
    for team in 'AB':
        per_frame = [sum(p['team'] == team for p in fr['players']) for fr in tr['frames']]
        assert np.mean(per_frame) >= 5.9, (team, per_frame)
        truth = sum(sv.ground_truth_distance(v) for (t, _k), v in gt.items() if t == team)
        ph = spatial.track_physics({i: t for i, t in tr['tracks'].items() if t['team'] == team})
        assert sum(v['distance_m'] for v in ph.values()) > 0.85 * truth
