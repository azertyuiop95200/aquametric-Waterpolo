"""Lissage de la possession du Tracking 3D exprimé en durée, pas en images (lacune notée passage 40)."""
import numpy as np
import pytest

pytest.importorskip("cv2")
from tracking3d.ball3d import _fill_short_gaps, _remove_short_runs, possession_smoothing


def test_smoothing_unchanged_at_usual_rates_and_scaled_at_sixty():
    assert possession_smoothing(25) == (2, 3)
    assert possession_smoothing(30) == (2, 3)
    assert possession_smoothing(60) == (4, 6)
    assert possession_smoothing(0) == (2, 3)


def test_same_short_gap_in_seconds_is_filled_at_sixty_images_per_second():
    # Trou de 0,067 s dans une possession : 2 images à 30 i/s, 4 images à 60 i/s -> comblé dans les deux cas.
    for fps, gap in ((30, 2), (60, 4)):
        h = np.array([7] * fps + [-1] * gap + [7] * fps)
        g, m = possession_smoothing(fps)
        out = _remove_short_runs(_fill_short_gaps(h, g), m)
        assert (out == 7).all(), fps
