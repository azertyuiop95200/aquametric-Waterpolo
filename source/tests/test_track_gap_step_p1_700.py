"""P1-700 : au pas d'analyse 1 s (« plus rapide », page Suivi), UNE image manquée (trou de 2 s) coupait la piste et
faisait perdre ce pas : une piste de 11 s tombait sous 10 s et disparaissait de la « distance suivie » du rapport
(sonde passage 384 sans simulation : 36 m affichés pour 42 m réellement suivis)."""
import pytest

from analytics import spatial


def _phys(pts):
    return spatial.track_physics({1: dict(team="A", points=pts)})[1]


def test_one_missed_frame_at_1s_step_keeps_the_track_whole():
    # nage régulière à 0,6 m/s le long de x, image de t = 5 s manquée
    pts = [(float(t), 5.0 + 0.6 * t, 8.0) for t in range(12) if t != 5]
    r = _phys(pts)
    assert r["duree_s"] == pytest.approx(11.0)
    assert r["distance_m"] == pytest.approx(0.6 * 11, rel=0.02)
    assert r["rejets"] == 0


def test_longer_hole_still_cuts_the_track():
    pts = [(float(t), 5.0 + 0.6 * t, 8.0) for t in range(12) if t not in (5, 6)]   # trou de 3 s au pas 1 s
    r = _phys(pts)
    assert r["duree_s"] == pytest.approx(8.0) and r["rejets"] >= 1


def test_finer_steps_unchanged_two_second_hole_cut():
    """Au pas 0,5 s, un trou de 2 s (3 images manquées) reste coupé comme avant (tolérance 1 s)."""
    pts = [(t * 0.5, 5.0 + 0.3 * t, 8.0) for t in range(24) if t not in (10, 11, 12)]
    r = _phys(pts)
    assert r["duree_s"] == pytest.approx(11.5 - 2.0) and r["rejets"] >= 1
    assert spatial.max_gap_s(0.5) == pytest.approx(1.0, abs=1e-5)
    assert spatial.max_gap_s(0.2) == pytest.approx(1.0, abs=1e-5)
    assert spatial.max_gap_s(1.0) == pytest.approx(2.0, abs=1e-5)
    assert spatial.max_gap_s(2.0) == pytest.approx(1.0, abs=1e-5)   # images espacées de 2 s : pas une image manquée


def test_impossible_jump_across_the_tolerated_hole_still_rejected():
    pts = [(float(t), 5.0, 8.0) for t in range(5)] + [(float(t), 15.0, 8.0) for t in range(6, 12)]  # 10 m en 2 s
    r = _phys(pts)
    assert r["distance_m"] == pytest.approx(0.0, abs=1e-9) and r["rejets"] >= 1
