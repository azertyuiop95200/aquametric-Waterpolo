"""P1-189 : masques du bassin quand la caméra mobile pivote et qu'une partie du bassin est derrière elle.

Avant : les coins derrière la caméra étaient projetés tels quels (en miroir) puis bornés coordonnée par
coordonnée -> masque d'eau faux sur 40 à 70 % de l'image dès ~45° de panoramique (cas réel : caméra au
bord qui suit le jeu vers un but). Vérité terrain : chaque pixel rétroprojeté sur le plan d'eau."""
import numpy as np
import pytest

pytest.importorskip("cv2")

from tracking3d.camera import Camera
from tracking3d.config import Config
from tracking3d.detect import field_masks, goal_mask

K = np.array([[1000.0, 0, 640], [0, 1000.0, 360], [0, 0, 1]])
C = np.array([12.5, -9.0, 4.5])


def _camera(yaw, pitch):
    c, s = np.cos(yaw), np.sin(yaw)
    base = np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0.0]])          # regarde vers +Y (le bassin)
    ry = np.array([[c, 0, -s], [0, 1, 0], [s, 0, c]])
    cp, sp = np.cos(pitch), np.sin(pitch)
    rx = np.array([[1, 0, 0], [0, cp, -sp], [0, sp, cp]])
    R = rx @ ry @ base
    return Camera(K=K, R=R, t=-R @ C, image_size=(1280, 720))


def _rays(cam):
    w, h = cam.image_size
    u, v = np.meshgrid(np.arange(w) + 0.5, np.arange(h) + 0.5)
    return np.stack([u, v, np.ones_like(u)], -1) @ np.linalg.inv(K).T @ cam.R


def _water_truth(cam, cfg, margin=1.0):
    d = _rays(cam)
    with np.errstate(divide="ignore", invalid="ignore"):
        s = -C[2] / d[..., 2]
    X, Y = C[0] + s * d[..., 0], C[1] + s * d[..., 1]
    L, W = cfg.pool.length, cfg.pool.width
    return (s > 0) & (X >= -margin) & (X <= L + margin) & (Y >= -margin) & (Y <= W + margin)


@pytest.mark.parametrize("yaw", [-1.6, -1.2, -0.8, -0.4, 0.0, 0.4, 0.8, 1.2, 1.6])
@pytest.mark.parametrize("pitch", [0.25, 0.45])
def test_water_mask_matches_ground_truth_when_pool_partly_behind_camera(yaw, pitch):
    cfg = Config()
    cam = _camera(yaw, pitch)
    water, vol = field_masks(cam, cfg)
    truth = _water_truth(cam, cfg)
    assert np.mean((water > 0) != truth) < 0.005          # seuls les pixels de bord diffèrent
    # le volume (bassin + 5 m de haut) contient toujours le plan d'eau visible
    assert np.mean((water > 0) & (vol == 0)) < 0.002


@pytest.mark.parametrize("yaw", [-0.9, -0.6, -0.3, 0.0, 0.3, 0.6, 0.9])
def test_visible_goal_frame_is_masked(yaw):
    cfg = Config()
    cam = _camera(yaw, 0.25)
    m = goal_mask(cam, cfg)
    L, W, gw, gh = cfg.pool.length, cfg.pool.width, cfg.pool.goal_width, cfg.pool.goal_height
    w, h = cam.image_size
    for gx in (0.0, L):
        corners = [[gx, W / 2 - gw / 2, 0], [gx, W / 2 - gw / 2, gh], [gx, W / 2 + gw / 2, gh], [gx, W / 2 + gw / 2, 0]]
        for a, b in zip(corners[:-1], corners[1:]):
            for t in np.linspace(0, 1, 15):
                X = np.array(a) + t * (np.array(b) - np.array(a))
                if (cam.R @ X + cam.t)[2] < 0.1:
                    continue
                u, v = cam.project(X)
                if 0 <= u < w and 0 <= v < h:
                    assert m[int(v), int(u)] > 0, (gx, t)


def test_goal_behind_camera_masks_nothing():
    cfg = Config()
    back = _camera(3.1, 0.2)                       # caméra tournée dos au bassin
    assert not goal_mask(back, cfg).any()
    water, vol = field_masks(back, cfg)
    assert not water.any() and not vol.any()


@pytest.mark.parametrize("yaw", [-1.2, -0.8, -0.4, 0.0, 0.4, 0.8, 1.2])
def test_calibration_check_iou_is_right_when_pool_partly_behind_camera(yaw):
    """P1-190 : contrôle de calibration (`calib_check.iou`) avec une caméra JUSTE : recouvrement ≈ 1 même quand
    une partie du bassin est derrière la caméra (avant : bassin projeté en miroir ou IoU forcé à 0 -> instant
    juste compté « douteux », correction tentée, fiabilité sous-estimée)."""
    pytest.importorskip("scipy")
    from types import SimpleNamespace
    from tracking3d.calib_check import iou
    cfg = Config()
    cam = _camera(yaw, 0.3)
    truth = _water_truth(cam, cfg, margin=0.0)
    fr = SimpleNamespace(mask=(truth * 255).astype(np.uint8))
    assert iou(cam, fr, cfg.pool.length, cfg.pool.width, 1.0) > 0.98


def test_virtual_camera_reprojection_drops_directions_behind_reference():
    """P1-191 : ballon vu alors que la caméra a pivoté de plus de 90° depuis la caméra de référence : avant, le
    pixel était renvoyé en miroir (faux ballon) ; il est maintenant écarté."""
    from tracking3d.detect import Detection
    from tracking3d.pipeline import _reproject, _to_virtual
    ref = _camera(0.0, 0.3)
    same = _reproject(ref, ref, [700.0, 400.0])
    assert np.allclose(same, [700.0, 400.0])
    turned = _camera(2.0, 0.3)                      # 115° plus loin : le centre de l'image est derrière ref
    assert _reproject(turned, ref, [640.0, 360.0]) is None
    d = Detection("ball", 640.0, 360.0, 5.0, 1.0, np.zeros(3))
    assert _to_virtual(d, turned, ref) is None
    near = _camera(0.3, 0.3)
    v = _to_virtual(d, near, ref)
    assert v is not None and np.isfinite(v.u) and np.isfinite(v.v)


def test_pixel_above_horizon_never_gives_a_position():
    """P1-191 : un pixel au-dessus de l'horizon du plan des bonnets rétroprojette un point DERRIÈRE la caméra ;
    la détection ne doit jamais le garder comme position."""
    from tracking3d.detect import _in_front
    cam = _camera(0.0, 0.3)
    water_px = cam.project(np.array([12.5, 10.0, 0.12]))
    assert _in_front(cam, cam.backproject_to_height(water_px, 0.12))
    sky = cam.backproject_to_height([640.0, 5.0], 0.12)          # haut de l'image : au-dessus de l'horizon
    assert np.all(np.isfinite(sky)) and not _in_front(cam, sky)


@pytest.mark.parametrize("cam_height", [2.0, 2.5, 3.0])
def test_flight_seen_above_plane_horizon_is_fitted(cam_height):
    """P1-192 : caméra basse (tribune), fin de lob vue au-dessus de l'horizon du plan d'initialisation : avant,
    l'initialisation partait d'un point DERRIÈRE la caméra et le vol ajusté était à 50-80 m du vrai (rms 12-15 px)."""
    pytest.importorskip("scipy")
    from tracking3d.ball3d import fit_flight, simulate
    Cc = np.array([12.5, -6.0, cam_height])
    base = np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0.0]])
    cp, sp = np.cos(0.15), np.sin(0.15)
    R = np.array([[1, 0, 0], [0, cp, -sp], [0, sp, cp]]) @ base
    cam = Camera(K=K, R=R, t=-R @ Cc, image_size=(1280, 720))
    fps = 25
    p0, v0 = np.array([8.0, 12.0, 3.6]), np.array([3.0, 1.0, -1.0])
    ts = np.arange(20) / fps
    uv = cam.project(simulate(p0, v0, ts))
    X = cam.backproject_to_height(uv[0], 0.5)
    assert (cam.R @ X + cam.t)[2] < 0                      # le cas visé : intersection derrière la caméra
    pe, ve, rms = fit_flight(cam, np.arange(20), uv, fps)
    assert rms < 1.0 and np.linalg.norm(pe - p0) < 0.3
