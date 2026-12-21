"""P1-194 : vidéo annotée avec caméra mobile — joueuse de la trajectoire comblée derrière la caméra.

Avant : projetée telle quelle -> étiquette en miroir sur l'image (fausse joueuse) ; près du plan de la caméra,
coordonnées énormes -> OpenCV lève une erreur et la vidéo annotée entière échoue."""
import numpy as np
import pytest

pytest.importorskip("cv2")

from tracking3d.camera import Camera
from tracking3d.config import Config
from tracking3d.render import draw_overlay, _project_visible

K = np.array([[1000.0, 0, 640], [0, 1000.0, 360], [0, 0, 1]])
C = np.array([12.5, -9.0, 4.5])


def _camera(yaw=0.0, pitch=0.25):
    c, s = np.cos(yaw), np.sin(yaw)
    base = np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0.0]])
    ry = np.array([[c, 0, -s], [0, 1, 0], [s, 0, c]])
    cp, sp = np.cos(pitch), np.sin(pitch)
    rx = np.array([[1, 0, 0], [0, cp, -sp], [0, sp, cp]])
    R = rx @ ry @ base
    return Camera(K=K, R=R, t=-R @ C, image_size=(1280, 720))


def _players(xy, n=1):
    return {7: {"pix": np.full((n, 3), np.nan), "traj_filled": np.array([xy] * n, float),
                "cls": "A", "label": "A7"}}


def _draw(cam, xy):
    frame = np.zeros((720, 1280, 3), np.uint8)
    out = draw_overlay(frame, 0, _players(xy), np.full((1, 3), np.nan), np.full((1, 3), np.nan),
                       np.array(["inconnu"], dtype=object), cam, Config(), 25.0)
    return out


def _drawn_pixels(img):
    body = img[:-40]                      # hors bandeau d'état en bas
    return int((body.max(axis=2) > 0).sum())


def test_visible_player_is_drawn():
    cam = _camera()
    assert _project_visible(cam, [12.5, 10.0, 0.2], (720, 1280)) is not None
    assert _drawn_pixels(_draw(cam, (12.5, 10.0))) > 50


def test_player_behind_camera_is_not_drawn_in_mirror():
    cam = _camera(yaw=2.0, pitch=0.1)                     # panoramique fort vers un but
    X = np.array([0.0, 10.0, 0.2])                        # joueuse à l'autre bout : derrière la caméra
    assert (X @ cam.R.T + cam.t)[2] < 0
    with np.errstate(all="ignore"):
        u, v = cam.project(X)
    assert 0 <= u <= 1480 and 0 <= v <= 720               # la projection brute tombe près de l'image (miroir)
    assert _project_visible(cam, X, (720, 1280)) is None
    assert _drawn_pixels(_draw(cam, X[:2])) == 0


def _point_in_camera_plane(cam, lateral=10.0, depth=1e-7, z=0.2):
    """Point du monde à hauteur z, à `depth` m devant le plan de la caméra (projection gigantesque)."""
    Rt = cam.R.T
    C0 = cam.center
    # monde = C0 + Rt @ (lateral, b, depth) ; on choisit b pour que la composante Z vaille z
    b = (z - C0[2] - Rt[2, 0] * lateral - Rt[2, 2] * depth) / Rt[2, 1]
    return C0 + Rt @ np.array([lateral, b, depth])


def test_player_near_camera_plane_does_not_crash():
    cam = _camera(yaw=np.pi / 2)
    X = _point_in_camera_plane(cam)
    with np.errstate(all="ignore"):
        assert abs(cam.project(X)[0]) > 2 ** 31            # au-delà de ce qu'OpenCV accepte
    _draw(cam, X[:2])                                     # ne lève pas (avant : erreur OpenCV)
    assert _project_visible(cam, X, (720, 1280)) is None
