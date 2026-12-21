"""P1-703 (passage 387) : au pas 1 s, une image manquée est tolérée (P1-700) ; le pas de 2 s qui l'enjambe compte dans
la distance suivie mais plus dans la vitesse max ni les sprints (changement d'identité de piste anonyme pendant le trou :
1,25 m/s affichés pour 0,73 m/s vrais sur la sonde 2 × 150 s)."""
import numpy as np

from analytics import spatial


def _track(points):
    return {"p": {"team": "A", "points": points}}


def test_gap_step_counts_in_distance_not_in_max_speed():
    pts = [(float(t), 0.7 * t, 5.0) for t in range(0, 20)]          # 0,7 m/s régulier
    x_jump = pts[-1][1] + 2.6                                       # image 20 manquée, 2,6 m en 2 s (1,3 m/s)
    pts += [(21.0 + k, x_jump + 0.7 * k, 5.0) for k in range(0, 20)]
    ph = spatial.track_physics(_track(pts))["p"]
    assert abs(ph["vitesse_max"] - 0.7) < 0.02, ph["vitesse_max"]
    truth = 0.7 * 19 * 2 + 2.6
    assert abs(ph["distance_m"] - truth) < 0.05, (ph["distance_m"], truth)
    assert ph["rejets"] == 0


def test_gap_step_does_not_make_a_sprint():
    pts = [(float(t), 0.5 * t, 5.0) for t in range(0, 10)]
    pts += [(11.0 + k, pts[-1][1] + 5.0 + 0.5 * k, 5.0) for k in range(0, 10)]   # 5 m « en 2 s » au trou
    ph = spatial.track_physics(_track(pts))["p"]
    assert ph["sprints"] == 0
    assert ph["vitesse_max"] < 0.6


def test_real_sprint_on_nominal_steps_still_measured():
    pts, x = [], 0.0
    for t in range(0, 30):
        x += 2.0 if 10 <= t < 14 else 0.5                           # sprint de 4 s à 2 m/s, sans trou
        pts.append((float(t), x, 5.0))
    del pts[20]                                                     # une image manquée ailleurs
    ph = spatial.track_physics(_track(pts))["p"]
    assert abs(ph["vitesse_max"] - 2.0) < 0.05, ph["vitesse_max"]
    assert ph["sprints"] >= 1

