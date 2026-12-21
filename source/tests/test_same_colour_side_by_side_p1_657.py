"""P1-657 : deux coéquipières CÔTE À CÔTE (bonnets de MÊME couleur, même profondeur, séparés à < 17 px) restent deux.

Côté lointain du bassin (~30 px/m en 720p), deux joueuses de la même équipe à ~0,5 m l'une de l'autre donnent deux
bonnets de 5-7 px de rayon, deux composantes distinctes, dont les centres sont à 11-16 px : la règle « même couleur à
moins de 17 px = même objet » de `_same_object` les fusionnait (sonde : 202 cas sur 360 → 1 bonnet) → une joueuse
effacée du suivi. Les candidats plus bas (bord de visage), plus petits ou presque superposés restent fusionnés.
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


def _heads(img, quality=None):
    if quality:
        img = cv2.imdecode(cv2.imencode('.jpg', img, [cv2.IMWRITE_JPEG_QUALITY, quality])[1], 1)
    return [d for d in detect(img) if d['kind'] == 'head']


@pytest.mark.parametrize("cap", [DARK, LIGHT])
@pytest.mark.parametrize("quality", [None, 85])
@pytest.mark.parametrize("r,dx,dy", [(5, 12, 0), (6, 13, 0), (6, 15, 2), (6, 16, -2), (7, 15, 0)])
def test_same_colour_side_by_side_are_two_caps(cap, quality, r, dx, dy):
    img = np.zeros((H, W, 3), np.uint8)
    img[:] = WATER
    for u, v in sorted([(622, 414), (622 + dx, 414 + dy)], key=lambda p: p[1]):   # profondeur
        _player(img, u, v, r, cap)
    heads = _heads(img, quality)
    assert len(heads) == 2, heads
    assert abs(abs(heads[0]['x'] - heads[1]['x']) * W - dx) <= 2


@pytest.mark.parametrize("cap", [DARK, LIGHT])
def test_lower_or_smaller_same_colour_blob_stays_merged(cap):
    """Une tache de même couleur plus BASSE (bord du visage) ou bien plus PETITE (protection d'oreille) près d'un bonnet
    n'est pas une 2e joueuse : un seul bonnet, comme avant."""
    for extra in [((628, 424), 4), ((635, 414), 3), ((634, 418), 3)]:
        img = np.zeros((H, W, 3), np.uint8)
        img[:] = WATER
        _player(img, 622, 414, 6, cap)
        (u, v), r = extra
        cv2.circle(img, (u, v), r, cap, -1)
        heads = _heads(img)
        assert len(heads) == 1, (extra, heads)


def test_tracking_counts_both_teammates_swimming_side_by_side(tmp_path):
    """Bout en bout (vidéo synthétique, sans simulation, rendu dans l'ordre de profondeur) : deux joueuses A nageant
    côte à côte à 0,5 m au fond du bassin pendant 8 s. Avant : 5 joueuses A par image, distance de l'équipe sous-estimée."""
    from analytics import spatial
    from analytics.pipeline import run
    from tests import synthetic_pool_video as sv

    fps, dur = 10, 8.0
    gt = sv.trajectories(dur, fps)
    n = int(dur * fps)
    gt[('A', 5)] = [(i / fps, 8 + 8 * i / (n - 1), 17.5) for i in range(n)]
    gt[('A', 6)] = [(i / fps, 8.5 + 8 * i / (n - 1), 17.5) for i in range(n)]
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
    n_a = sum(1 for (t, _k) in gt if t == 'A')
    per_frame = [sum(p['team'] == 'A' for p in fr['players']) for fr in tr['frames']]
    assert np.mean(per_frame) >= n_a - 0.1, (n_a, per_frame)
    truth = sum(sv.ground_truth_distance(v) for (t, _k), v in gt.items() if t == 'A')
    ph = spatial.track_physics({i: t for i, t in tr['tracks'].items() if t['team'] == 'A'})
    assert sum(v['distance_m'] for v in ph.values()) > 0.85 * truth


@pytest.mark.parametrize("cap", [DARK, LIGHT])
@pytest.mark.parametrize("r,dx,dy", [(5, 10, -5), (6, 12, -6), (6, 14, -6), (7, 14, -4)])
def test_same_colour_diagonal_pair_are_two_caps(cap, r, dx, dy):
    """Coéquipière un peu DERRIÈRE et sur le côté (en diagonale, ~0,5-0,8 m) : deux bonnets, plus une seule joueuse."""
    img = np.zeros((H, W, 3), np.uint8)
    img[:] = WATER
    for u, v in sorted([(622, 414), (622 + dx, 414 + dy)], key=lambda p: p[1]):
        _player(img, u, v, r, cap)
    assert len(_heads(img)) == 2
