"""P1-193 : boîtes du réseau (YOLO) soumises aux mêmes garde-fous géométriques que la détection couleur.

Avant : une boîte au-dessus de l'horizon du plan des bonnets (caméra mobile basse) était rétroprojetée
DERRIÈRE la caméra et ajoutée comme joueuse ; une personne hors du bassin (public, banc) aussi."""
import numpy as np
import pytest

cv2 = pytest.importorskip("cv2")

from tracking3d.camera import Camera
from tracking3d.config import Config
from tracking3d.detect import Detector, _in_front

K = np.array([[1000.0, 0, 640], [0, 1000.0, 360], [0, 0, 1]])
C = np.array([12.5, -9.0, 4.5])
BLUE_HSV = (110, 200, 200)        # bonnet équipe B (Bleus) de la configuration par défaut


def _camera(pitch=0.25):
    base = np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0.0]])          # regarde vers +Y (le bassin)
    cp, sp = np.cos(pitch), np.sin(pitch)
    rx = np.array([[1, 0, 0], [0, cp, -sp], [0, sp, cp]])
    R = rx @ base
    return Camera(K=K, R=R, t=-R @ C, image_size=(1280, 720))


def _box_at(hsv, u, v, half=14):
    """Boîte « personne » dont le tiers haut (le bonnet) est peint en bleu et centré en (u, v)."""
    hh = 2 * half
    x1, y1 = int(u - half), int(v - hh // 2)
    x2, y2 = x1 + 2 * half, y1 + 3 * hh
    hsv[max(0, y1):max(0, y1 + hh), max(0, x1):x2] = BLUE_HSV
    return [x1, y1, x2, y2]


def _setup():
    cfg = Config()
    cam = _camera()
    det = Detector(cam, cfg)
    hsv = np.zeros((720, 1280, 3), np.uint8)
    return cfg, cam, det, hsv


def test_box_on_the_pool_is_kept_with_correct_position():
    cfg, cam, det, hsv = _setup()
    target = np.array([15.0, 8.0, cfg.cap_height_m])
    u, v = cam.project(target).ravel()[:2]
    out = det._yolo_boxes_to_detections(np.array([_box_at(hsv, u, v)], float), hsv)
    assert len(out) == 1 and out[0].cls == "B"
    assert np.hypot(*(out[0].X[:2] - target[:2])) < 0.6


def test_box_above_horizon_is_dropped():
    cfg, cam, det, hsv = _setup()
    v = 40.0
    X = cam.backproject_to_height([640.0, v + 0], cfg.cap_height_m)
    assert not _in_front(cam, X)          # bien au-dessus de l'horizon : le point « trouvé » est derrière
    out = det._yolo_boxes_to_detections(np.array([_box_at(hsv, 640.0, v)], float), hsv)
    assert out == []


def test_box_outside_pool_is_dropped():
    cfg, cam, det, hsv = _setup()
    u, v = cam.project(np.array([15.0, cfg.pool.width + 3.0, cfg.cap_height_m])).ravel()[:2]   # public, côté opposé
    out = det._yolo_boxes_to_detections(np.array([_box_at(hsv, u, v)], float), hsv)
    assert out == []


def test_box_partly_outside_image_is_clipped_not_wrapped():
    cfg, cam, det, hsv = _setup()
    out = det._yolo_boxes_to_detections(np.array([[-30.0, -50.0, -5.0, -10.0],
                                                  [1300.0, 700.0, 1400.0, 800.0]]), hsv)
    assert out == []
