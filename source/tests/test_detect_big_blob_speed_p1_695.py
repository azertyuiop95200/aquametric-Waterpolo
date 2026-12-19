"""P1-695 : suivi vidéo 25 fois trop lent sur une vraie image de bassin (constaté passage 383, sonde de bout en bout
« import vidéo -> /suivi/lancer » SANS simulation : 165 s pour 30 s de vidéo 720p, 96 % du temps dans
``_split_touching_caps`` sur 3 grandes formes par image (plage, mur, bande de flotteurs) dont les milliers de crêtes
étaient comparées deux à deux). Un match entier (~5 000 images au pas de 0,5 s) aurait demandé ~3,5 h."""
import numpy as np
import pytest

cv2 = pytest.importorskip("cv2")

import services.local_object_tracking as lot


def _labels(mask):
    n, labels, stats, centres = cv2.connectedComponentsWithStats(mask, connectivity=8)
    i = int(np.argmax(stats[1:, cv2.CC_STAT_AREA])) + 1
    return labels, i, (*map(int, stats[i]), *map(float, centres[i]))


def test_big_elongated_shape_is_never_split_nor_scanned(monkeypatch):
    """Deux « disques » de 55 px de rayon (110 px de côté : aucun bonnet n'y tient) reliés : jamais coupés, et la
    carte de distance n'est même pas calculée (c'est elle qui coûtait ~0,7 s par forme)."""
    mask = np.zeros((720, 1280), np.uint8)
    cv2.circle(mask, (300, 300), 55, 255, -1)
    cv2.circle(mask, (395, 300), 55, 255, -1)
    labels, i, blob = _labels(mask)
    calls = []
    real = cv2.distanceTransform
    monkeypatch.setattr(lot.cv2, "distanceTransform", lambda *a, **k: calls.append(1) or real(*a, **k))
    assert lot._split_touching_caps(labels, i, blob, 1.0) == [blob]
    assert calls == []


def test_two_touching_caps_still_split():
    """Garde-fou sans effet sur une vraie paire de bonnets (P1-643) : deux disques de 9 px qui se touchent."""
    mask = np.zeros((720, 1280), np.uint8)
    cv2.circle(mask, (300, 300), 9, 255, -1)
    cv2.circle(mask, (316, 300), 9, 255, -1)
    labels, i, blob = _labels(mask)
    parts = lot._split_touching_caps(labels, i, blob, 1.0)
    assert len(parts) == 2


def test_pool_frame_with_big_shapes_runs_fast_and_finds_players(tmp_path):
    """Image du banc de calibration automatique (décor, plages, ligne d'eau, 12 joueuses) : ≤ 1 appel coûteux par
    grande forme supprimé ; les joueuses restent toutes trouvées. Budget large (CI lente) : 2,6 s par image avant."""
    import time

    from tests import synthetic_autocalib_video as av
    from tests import synthetic_pool_video as pv

    video = tmp_path / "bassin.mp4"
    av.render(video, duration_s=1.0, fps=2.0, players=pv.trajectories(1.0, 2.0))
    ok, frame = cv2.VideoCapture(str(video)).read()
    assert ok
    t0 = time.perf_counter()
    heads = [p for p in lot.detect(frame) if p["kind"] == "head"]
    assert time.perf_counter() - t0 < 1.0
    assert len(heads) >= 11
