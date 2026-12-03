"""R27 : accélération du suivi local sans changer les résultats."""
import csv
import json
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from tracking3d.camera import calibrate_from_points
from tracking3d.config import Config
from tracking3d.detect import Detector
from tracking3d.pipeline import run
from tracking3d.synthetic import generate


@pytest.fixture(scope="module")
def clip60(tmp_path_factory):
    out = tmp_path_factory.mktemp("r27") / "synth"
    generate(SimpleNamespace(out=str(out), seconds=4, fps=60, width=960, height=540, focal=615,
                             cam=[12.5, -13.0, 9.0], target=[12.5, 9.5, 0.0], seed=3))
    pts = json.loads((out / "calib_points.json").read_text())
    cam = calibrate_from_points(pts["image_points"], pts["pool_points"], tuple(pts["image_size"]))
    return out, cam


def _frame(out, k=30):
    cap = cv2.VideoCapture(str(out / "video.mp4"))
    cap.set(cv2.CAP_PROP_POS_FRAMES, k)
    ok, fr = cap.read()
    cap.release()
    assert ok
    return fr


def test_roi_crop_gives_exactly_the_same_detections(clip60):
    out, cam = clip60
    fr = _frame(out)
    det = Detector(cam, Config())
    with_roi = det.detect_raw(fr)
    full = Detector(cam, Config())
    full._roi = None
    without = full.detect_raw(fr)
    key = lambda d: (d.cls, round(d.u, 3), round(d.v, 3), round(d.r_px, 3))
    assert [key(d) for d in with_roi[0]] == [key(d) for d in without[0]]
    assert [key(d) for d in with_roi[1]] == [key(d) for d in without[1]]


def test_masks_rebuilt_only_when_camera_moves(clip60, monkeypatch):
    out, cam = clip60
    det = Detector(cam, Config())
    calls = []
    real = det.set_camera
    monkeypatch.setattr(det, "set_camera", lambda c: (calls.append(1), real(c)))
    import copy
    same = copy.deepcopy(cam)
    det.set_camera_if_moved(same)
    assert calls == [] and det.cam is same
    moved = copy.deepcopy(cam)
    moved.t = moved.t + np.array([[0.5], [0.0], [0.0]]).reshape(moved.t.shape)
    det.set_camera_if_moved(moved)
    assert calls == [1]


def test_60fps_video_analysed_at_30fps_keeps_source_frame_numbers(clip60, tmp_path):
    out, cam = clip60
    cfg = Config()
    res = run(out / "video.mp4", cam, tmp_path / "res", cfg, overlay=False, ocr=False, log=lambda *a: None)
    assert res["fps"] == pytest.approx(30.0) and res["n"] == 120
    summary = json.loads((tmp_path / "res" / "resume.json").read_text())
    assert summary["fps"] == pytest.approx(60.0) and summary["fps_analyse"] == pytest.approx(30.0)
    assert summary["duree_s"] == pytest.approx(4.0, abs=0.05)
    rows = list(csv.DictReader(open(tmp_path / "res" / "ballon.csv", encoding="utf-8")))
    frames = [int(r["frame"]) for r in rows]
    assert frames[:3] == [0, 2, 4] and frames[-1] == 238
    assert float(rows[10]["t_s"]) == pytest.approx(20 / 60, abs=1e-3)


def test_full_rate_and_half_rate_track_the_same_players(clip60, tmp_path):
    out, cam = clip60
    full = Config(); full.analysis_fps = 0
    a = run(out / "video.mp4", cam, tmp_path / "a", full, overlay=False, ocr=False, log=lambda *x: None)
    b = run(out / "video.mp4", cam, tmp_path / "b", Config(), overlay=False, ocr=False, log=lambda *x: None)
    assert a["fps"] == pytest.approx(60.0) and a["n"] == 240
    truth = json.loads((out / "verite.json").read_text())
    n_true = sum(1 for p in truth["players"].values() if any(p["present"]))
    # à 30 i/s, pas plus de fragments qu'à 60 i/s (souvent moins) et proche de la vérité
    assert abs(len(b["players"]) - n_true) <= abs(len(a["players"]) - n_true) and abs(len(b["players"]) - n_true) <= 3


def test_parallel_calibration_windows_keep_order_and_progress(monkeypatch):
    import tracking3d.autocalib as ac
    seen = []

    def fake(video, a0, b0, length, width, progress=None, log=None, **kw):
        progress(100, "ok")
        if a0 > 200:
            raise ac.AutoCalibError("raté")
        return ac.CameraTrack(np.array([a0, b0]), np.zeros((2, 3)), np.array([1000.0, 1000.0]),
                              np.array([12.5, -13.0, 9.0]), (960, 540), {})

    class Cap:
        def __init__(self, *_): pass
        def get(self, prop): return 60.0 if prop == cv2.CAP_PROP_FPS else 60.0 * 360
        def release(self): pass

    monkeypatch.setattr(ac, "auto_calibrate", fake)
    monkeypatch.setattr(ac.cv2, "VideoCapture", Cap)
    monkeypatch.setenv("AQUAMETRIC_CALIB_WORKERS", "3")
    tr = ac.auto_calibrate_long("v.mp4", 0, 360, progress=lambda p, m: seen.append(p))
    assert isinstance(tr, ac.PiecewiseTrack) and len(tr.pieces) == 2
    assert [p.times[0] for p in tr.pieces] == [0.0, 112.0]
    assert seen[-1] == 100 and max(seen[:-1]) <= 95


def test_goal_mask_survives_camera_zoomed_away_from_a_goal(clip60):
    """Q1 réel : caméra zoomée sur un côté, le but proche se projette très loin hors de l'image
    (trait trop épais pour OpenCV) ; le masque doit ignorer ce but au lieu d'arrêter l'analyse."""
    from scipy.spatial.transform import Rotation as Rot
    from tracking3d.camera import Camera
    from tracking3d.detect import goal_mask
    _, cam = clip60
    C = np.array([12.2, -2.1, 3.6])                      # caméra du Q1, au ras du bassin
    for yaw in (-70, -55, 55, 70):                       # regard vers un coin, très zoomé
        R = Rot.from_euler("y", yaw, degrees=True).as_matrix() @ cam.R
        K = cam.K.copy(); K[0, 0] = K[1, 1] = 4000.0
        m = goal_mask(Camera(K, R, -R @ C, cam.image_size, 0.0), Config())
        assert m.shape == (cam.image_size[1], cam.image_size[0])
