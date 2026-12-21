"""Garde-fou du suivi vidéo (P0-10 e) : homographies incompatibles avec une caméra qui pivote rejetées."""
import numpy as np

from analytics.camera_motion import plausible

SHAPE = (720, 1280, 3)


def _pan(deg, f=1000.0, zoom=1.0):
    K = np.array([[f, 0, 640], [0, f, 360], [0, 0, 1.0]])
    K2 = np.array([[f * zoom, 0, 640], [0, f * zoom, 360], [0, 0, 1.0]])
    a = np.radians(deg)
    R = np.array([[np.cos(a), 0, np.sin(a)], [0, 1, 0], [-np.sin(a), 0, np.cos(a)]])
    return K2 @ R @ np.linalg.inv(K)


def test_rotation_and_zoom_of_a_fixed_camera_are_accepted():
    assert plausible(np.eye(3), SHAPE) and plausible(-2.5 * _pan(15), SHAPE)  # défini au signe et à l'échelle près
    assert plausible(_pan(20), SHAPE) and plausible(_pan(-25, zoom=2.0), SHAPE)
    assert plausible(_pan(50), SHAPE) and plausible(_pan(-50), SHAPE)  # large panoramique depuis l'image clé


def test_mirror_extreme_zoom_and_horizon_crossing_are_rejected():
    assert not plausible(np.diag([-1.0, 1.0, 1.0]), SHAPE)          # miroir
    assert not plausible(np.diag([20.0, 20.0, 1.0]), SHAPE)         # zoom × 20
    assert not plausible(_pan(70), SHAPE)                           # coin de l'image au-delà de l'horizon
    assert not plausible(np.full((3, 3), np.nan), SHAPE) and not plausible(None, SHAPE)
