"""P1-292 : un saut impossible (changement d'identité de piste) ne doit plus être lissé en déplacement « plausible »."""
import random

import pytest

from analytics import spatial


def _phys(pts):
    return spatial.track_physics({1: dict(team="A", points=pts)})[1]


@pytest.mark.parametrize("step", [0.5, 1.0])
def test_identity_jump_is_rejected_not_counted(step):
    # immobile à x=10 puis téléportée à x=16 (6 m en un pas : 6 à 12 m/s, impossible)
    pts = [(i * step, 10.0, 5.0) for i in range(10)] + [(i * step, 16.0, 5.0) for i in range(10, 20)]
    r = _phys(pts)
    assert r["distance_m"] == pytest.approx(0.0, abs=1e-9)
    assert r["sprints"] == 0
    assert r["rejets"] >= 1
    assert r["vitesse_max"] == pytest.approx(0.0, abs=1e-9)


def test_sprint_does_not_cross_a_cut():
    # 0,8 s de sprint, saut, 0,8 s de sprint : aucun des deux n'atteint 1 s
    a = [(i * 0.2, 5 + 2.0 * i * 0.2, 10.0) for i in range(5)]
    b = [(1.0 + i * 0.2, 15 + 2.0 * i * 0.2, 10.0) for i in range(5)]
    r = _phys(a + b)
    assert r["sprints"] == 0
    assert r["distance_m"] < 4.0


def test_detection_noise_is_not_cut():
    rnd = random.Random(3)
    pts = [(i * 0.2, 5 + 1.0 * i * 0.2 + rnd.gauss(0, 0.25), 10 + rnd.gauss(0, 0.25)) for i in range(100)]
    r = _phys(pts)
    assert r["rejets"] == 0
    assert r["distance_m"] == pytest.approx(19.8, rel=0.25)


def test_regular_swim_unchanged():
    pts = [(i * 0.2, 5 + 2.0 * i * 0.2, 10) for i in range(30)]
    r = _phys(pts)
    assert r["vitesse_max"] == pytest.approx(2.0, abs=.05) and r["sprints"] == 1 and r["rejets"] == 0
