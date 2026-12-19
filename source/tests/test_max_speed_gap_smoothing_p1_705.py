"""P1-705 (passage 388) : au pas 0,5 s, le changement d'identité de piste survenu pendant une image manquée était
étalé par le lissage (fenêtre de 3 positions) sur les pas voisins du trou, qui comptaient dans la vitesse max
(sonde 300 s sans simulation : 0,96 / 1,05 m/s affichés pour 0,73 m/s vrais). Ces pas restent dans la distance."""
import numpy as np

from analytics import spatial


def _track(points):
    return {"p": {"team": "A", "points": points}}


def _swap_during_missing_frame(step=0.5, speed=0.7, offset=1.0):
    pts = [(k * step, speed * k * step, 5.0) for k in range(0, 40)]
    t_gap = 40 * step                                        # image à 20,0 s manquée
    pts += [(t_gap + step + k * step, speed * (t_gap + step + k * step), 5.0 + offset) for k in range(0, 40)]
    return pts


def test_swap_in_missing_frame_does_not_inflate_max_speed():
    ph = spatial.track_physics(_track(_swap_during_missing_frame()))["p"]
    assert ph["vitesse_max"] < 0.75, ph["vitesse_max"]       # avant : ~0,93 m/s (pas voisins du trou, lissés)
    assert ph["sprints"] == 0


def test_steps_near_gap_still_count_in_distance():
    pts = _swap_during_missing_frame()
    ph = spatial.track_physics(_track(pts))["p"]
    raw = float(np.hypot(np.diff([p[1] for p in pts]), np.diff([p[2] for p in pts])).sum())
    assert abs(ph["distance_m"] - raw) < 0.06 * raw, (ph["distance_m"], raw)


def test_real_sustained_sprint_at_half_second_step_still_measured():
    pts, x = [], 0.0
    for k in range(0, 80):
        x += 0.5 * (2.0 if 30 <= k < 40 else 0.5)            # sprint de 5 s à 2 m/s, sans trou
        pts.append((k * 0.5, x, 5.0))
    del pts[60]                                              # une image manquée ailleurs
    ph = spatial.track_physics(_track(pts))["p"]
    assert abs(ph["vitesse_max"] - 2.0) < 0.05, ph["vitesse_max"]
    assert ph["sprints"] >= 1


def test_away_from_gaps_marks_smoothing_neighbours_only():
    nominal = np.array([True] * 5 + [False] + [True] * 5)
    out = spatial._away_from_gaps(nominal, 1)
    assert list(np.flatnonzero(~out)) == [4, 5, 6]
    assert list(spatial._away_from_gaps(nominal, 0)) == list(nominal)
