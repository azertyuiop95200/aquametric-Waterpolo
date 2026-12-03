"""R27 : une caméra zoomée sur un côté ne doit plus arrêter l'analyse vidéo 3D (but hors champ)."""
import numpy as np
from scipy.spatial.transform import Rotation as Rot

from tracking3d.camera import Camera
from tracking3d.config import Config
from tracking3d.detect import goal_mask


def test_goal_mask_survives_camera_zoomed_away_from_a_goal():
    C = np.array([12.2, -2.1, 3.6])
    base = Rot.from_euler("x", -100, degrees=True).as_matrix()   # regard vers le bassin, légèrement plongeant
    for yaw in (-70, -55, 0, 55, 70):
        R = base @ Rot.from_euler("z", yaw, degrees=True).as_matrix()
        K = np.array([[4000.0, 0, 640], [0, 4000.0, 360], [0, 0, 1]])
        m = goal_mask(Camera(K, R, -R @ C, (1280, 720), 0.0), Config())
        assert m.shape == (720, 1280)
