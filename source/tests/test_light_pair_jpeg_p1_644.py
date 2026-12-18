"""P1-644 (partiel) : liseré « clair » autour des visages retiré du masque des bonnets clairs.

Sous compression JPEG / H.264, la chrominance sous-échantillonnée désature le bord des visages : ces pixels entraient
dans le masque « bonnet clair » et reliaient deux bonnets blancs l'un derrière l'autre (et leurs visages) en une forme
rejetée par les filtres → 0 ou 1 bonnet au lieu de 2. Les pixels voisins de la peau ET un peu saturés (S ≥ 25) sont
retirés du masque clair ; un vrai bonnet blanc (S ≈ 0) reste entier.
"""
import cv2
import numpy as np

from services.local_object_tracking import detect
from tests.test_marked_pair_p1_642 import WATER, H, W, _player

LIGHT = (240, 240, 240)


def _heads_jpeg(img, q):
    ok, enc = cv2.imencode('.jpg', img, [cv2.IMWRITE_JPEG_QUALITY, q])
    return [d for d in detect(cv2.imdecode(enc, 1)) if d['kind'] == 'head']


def test_light_pair_under_jpeg_is_mostly_seen():
    found, never = 0, []
    cases = [(r, k, q) for r in (8, 10) for k in (1.3, 1.6, 1.9, 2.3) for q in (70, 85)]
    for r, k, q in cases:
        img = np.zeros((H, W, 3), np.uint8)
        img[:] = WATER
        _player(img, 640, 400, r, LIGHT)
        _player(img, 640, 400 + int(round(k * r)), r, LIGHT)
        n = len(_heads_jpeg(img, q))
        assert n <= 2, (r, k, q, n)
        found += n
        if n == 0:
            never.append((r, k, q))
    assert not never, never                 # avant : 5 cas sur 16 sans AUCUN bonnet
    assert found >= 0.8 * 2 * len(cases)    # mesuré 26 / 32 (11 / 32 avant)


def test_single_light_cap_under_jpeg_is_still_one_cap():
    for r in (6, 8, 10, 14):
        for q in (70, 85, 95):
            img = np.zeros((H, W, 3), np.uint8)
            img[:] = WATER
            _player(img, 640, 400, r, LIGHT)
            heads = _heads_jpeg(img, q)
            assert len(heads) == 1 and heads[0]['colour'] == 'cap_light', (r, q, heads)
            assert abs(heads[0]['y'] * H - 400) <= 2


def test_compressed_bench_recall_up_and_false_heads_down(tmp_path):
    """Banc P2-307 (vidéo H.264 synthétique, petits bonnets lointains) : rappel 0,978 → 0,993, fausses têtes 1,38 →
    0,82 par image (le liseré clair sous les visages ne forme plus de faux bonnets)."""
    from tests.test_small_caps_p2_307 import _recall_and_false_positives, players, sv

    fps, duration = 2.0, 30.0
    gt = players.trajectories(duration, fps)
    video = tmp_path / "match.mp4"
    sv.render(video, duration_s=duration, fps=fps, players=gt)
    recall, fp_per_frame, _radii, visible = _recall_and_false_positives(video, gt, fps, duration)
    assert visible >= 600
    assert recall >= 0.985
    assert fp_per_frame <= 1.0
