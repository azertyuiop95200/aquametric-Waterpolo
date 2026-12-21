"""P1-707 (passage 390) : une position aberrante isolée (tête mal projetée, reflet, détection voisine) entrait pour 1/3
dans la moyenne glissante de 3 positions et créait un faux pic de vitesse « tenu ~1 s ». Médiane sur 3 positions avant
la moyenne : sonde de bout en bout 0,84 / 0,92 -> 0,82 / 0,82 m/s (vérité 0,73), distances inchangées."""
import numpy as np
import pytest

from analytics import spatial
from tests import synthetic_pool_video as sv


def test_median3_keeps_monotone_runs_and_removes_isolated_outlier():
    ramp = np.array([0.0, 1.0, 2.0, 3.0, 5.0, 7.0])
    assert np.allclose(spatial._median3(ramp), ramp)               # sprint en ligne droite : intact
    assert np.allclose(spatial._median3([1.0, 1.0, 4.0, 1.0, 1.0]), [1.0] * 5)
    assert np.allclose(spatial._median3([2.0, 3.0]), [2.0, 3.0])   # trop court : inchangé


def test_isolated_outliers_no_longer_make_a_speed_peak():
    rng = np.random.default_rng(4)
    pts = []
    for i in range(240):                                           # 120 s au pas 0,5 s, 0,5 m/s en ligne droite
        x, y = 2.0 + 0.25 * i % 20.0, 10.0
        if i % 40 == 20:
            y += 0.9                                                # une image aberrante toutes les 20 s
        pts.append((0.5 * i, x + rng.normal(0, 0.02), y + rng.normal(0, 0.02)))
    tr = spatial.track_physics({1: {"team": "A", "points": pts}})[1]
    assert tr["vitesse_max"] == pytest.approx(0.5, abs=0.08)       # ~0,8 m/s avant


def _bench(step, outliers):
    fps = 10
    gt = sv.trajectories(300, fps)
    rng = np.random.default_rng(1)
    k = int(round(step * fps))
    tracks = {}
    for i, v in enumerate(gt.values()):
        pts = []
        for t, x, y in v[::k]:
            e = rng.normal(0, 0.1, 2)
            if rng.random() < outliers:
                e += rng.normal(0, 0.35, 2)
            pts.append((t, x + e[0], y + e[1]))
        tracks[i] = {"team": "A", "points": pts}
    ph = spatial.track_physics(tracks)
    return max(p["vitesse_max"] for p in ph.values()), sum(p["distance_m"] for p in ph.values())


@pytest.mark.parametrize("step", [0.2, 0.5, 1.0])
def test_bench_with_heavy_tailed_detection_noise(step):
    vmax, dist = _bench(step, 0.05)                 # 5 % de détections aberrantes en plus du bruit de 10 cm
    assert vmax < 1.2                               # 1,14 / 1,28 / 1,38 m/s avant (vérité 0,73)
    truth = sum(sv.ground_truth_distance(v[::int(round(step * 10))]) for v in sv.trajectories(300, 10).values())
    assert dist == pytest.approx(truth, rel=0.03)   # +4,2 / +1,9 / +4,2 % avant (par rapport aux positions exactes)


def test_exact_positions_unchanged():
    fps = 10
    gt = sv.trajectories(300, fps)
    tracks = {i: {"team": "A", "points": v[::5]} for i, v in enumerate(gt.values())}
    assert max(p["vitesse_max"] for p in spatial.track_physics(tracks).values()) == pytest.approx(0.73, abs=0.02)
