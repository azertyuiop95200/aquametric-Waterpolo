"""P1-701 (passage 385) : au pas 1 s (« plus rapide », page Suivi), la vitesse max « tenue ≥ 1 s » était UN seul pas
non lissé, dominé par le bruit de détection (banc, vérité 0,73 m/s, bruit 10 cm : 1,21 m/s au pas 1 s contre
0,94–0,97 aux pas 0,2 / 0,5 s). La tenue couvre désormais au moins 2 pas."""
import numpy as np
import pytest

from analytics import spatial
from tests import synthetic_pool_video as sv


def test_hold_duration_by_step():
    assert spatial.sustained_s(0.2) == 1.0
    assert spatial.sustained_s(0.5) == 1.0
    assert spatial.sustained_s(1.0) == 2.0
    assert spatial.sustained_s(0) == 1.0 and spatial.sustained_s(None) == 1.0
    assert spatial.sustained_s(2.0) == 1.0          # images régulièrement espacées de 2 s : comportement inchangé


def _vmax(step, sigma):
    fps = 10
    gt = sv.trajectories(300, fps)
    rng = np.random.default_rng(1)
    k = int(round(step * fps))
    tracks = {i: {"team": "A", "points": [(t, x + rng.normal(0, sigma), y + rng.normal(0, sigma)) for t, x, y in v[::k]]}
              for i, v in enumerate(gt.values())}
    return max(p["vitesse_max"] for p in spatial.track_physics(tracks).values())


def test_noisy_max_speed_at_1s_step_matches_finer_steps():
    v1 = _vmax(1.0, 0.1)
    assert v1 < 1.05                                        # 1,21 m/s avant (vérité 0,73)
    assert v1 == pytest.approx(_vmax(0.5, 0.1), abs=0.1)    # cohérent avec le pas 0,5 s
    assert _vmax(1.0, 0.0) == pytest.approx(0.73, abs=0.02) # positions exactes : vérité inchangée


def test_real_two_second_sprint_still_measured_at_1s_step():
    pts = [(float(i), 5.0 + 2.0 * min(max(i - 8, 0), 2), 8.0) for i in range(20)]
    tr = spatial.track_physics({1: {"team": "A", "points": pts}})[1]
    assert tr["vitesse_max"] == pytest.approx(2.0, abs=0.01)


def test_track_shorter_than_hold_falls_back_to_best_valid_step():
    pts = [(0.0, 1.0, 1.0), (1.0, 2.0, 1.0), (5.0, 9.0, 1.0), (6.0, 9.5, 1.0), (7.0, 10.0, 1.0)]
    tr = spatial.track_physics({1: {"team": "A", "points": pts}})[1]
    assert tr["vitesse_max"] is not None and tr["vitesse_max"] <= 1.0 + 1e-9
